"""AI Gateway (spec §4.10, §6, §11.2). Providers are mocked at the HTTP layer."""
import json
import logging

import httpx
import pytest
from sqlalchemy import select

from app.ai import gateway
from app.ai.providers import base
from app.ai.providers.base import Message, ProviderError
from app.db import SessionLocal
from app.models import AIProvider, AIUsageLog, User
from app.security.crypto import decrypt_secret

KEY = "sk-test-SECRET-abcd1234"
CALLS: list[httpx.Request] = []
FAIL: set[str] = set()  # hosts that answer 500


def handler(req: httpx.Request) -> httpx.Response:
    CALLS.append(req)
    host, path = req.url.host, req.url.path
    if host in FAIL:
        return httpx.Response(500, json={"error": "boom"})
    auth = req.headers.get("authorization", "") + req.headers.get("x-api-key", "") \
        + req.headers.get("x-goog-api-key", "")
    if KEY not in auth:
        return httpx.Response(401, json={"error": f"bad key {auth}"})  # echoes the key: must not leak
    if path.endswith("/models"):
        return httpx.Response(200, json={"data": [{"id": "gpt-4o-mini"}], "models": [{"name": "models/g"}]})
    if path.endswith("/chat/completions"):
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}],
                                         "usage": {"prompt_tokens": 1000, "completion_tokens": 500}})
    if path.endswith("/messages"):
        return httpx.Response(200, json={"content": [{"type": "text", "text": "claude"}],
                                         "usage": {"input_tokens": 3, "output_tokens": 4}})
    return httpx.Response(404)


@pytest.fixture(autouse=True)
def mock_http(monkeypatch):
    CALLS.clear()
    FAIL.clear()
    monkeypatch.setattr(gateway, "TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(base, "BACKOFF", 0)


def add(client, provider="openai", key=KEY):
    return client.post("/api/v1/ai/providers", json={"provider": provider, "api_key": key})


def uid(email="alice@example.com"):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email))


def test_key_is_encrypted_masked_and_never_returned(alice, caplog):
    caplog.set_level(logging.DEBUG)
    r = add(alice)
    assert r.status_code == 201, r.text
    assert r.json()["key_hint"] == "••••1234"
    listing = alice.get("/api/v1/ai/providers")
    assert KEY not in r.text + listing.text
    assert {"openai", "anthropic"} <= {a["name"] for a in listing.json()["available"]}
    with SessionLocal() as db:
        p = db.scalar(select(AIProvider))
        assert KEY not in p.encrypted_api_key and p.key_version == 1
        assert decrypt_secret(p.encrypted_api_key, p.key_nonce, gateway.aad(p)) == KEY
        with pytest.raises(Exception):  # ciphertext is bound to its owner and provider
            decrypt_secret(p.encrypted_api_key, p.key_nonce, f"{p.user_id}:anthropic")
    assert KEY not in caplog.text


def test_invalid_key_is_rejected_and_not_stored(alice):
    r = add(alice, key="sk-wrong-key-0000")
    assert r.status_code == 422 and r.json()["title"] == "INVALID_KEY"
    assert "sk-wrong" not in r.text  # provider body echoed the key; we never forward it
    assert alice.get("/api/v1/ai/providers").json()["configured"] == []


def test_duplicate_provider_and_ollama_disabled(alice):
    assert add(alice).status_code == 201
    assert add(alice).status_code == 409
    r = alice.post("/api/v1/ai/providers", json={"provider": "ollama"})
    assert r.status_code == 422 and r.json()["title"] == "UNAVAILABLE"


def test_connection_test_and_models(alice):
    pid = add(alice).json()["id"]
    assert alice.post(f"/api/v1/ai/providers/{pid}/test").json() == {
        "ok": True, "error": None, "models": ["gpt-4o-mini"]}
    assert alice.get("/api/v1/ai/models", params={"provider_id": pid}).json() == {"models": ["gpt-4o-mini"]}


def test_routes_check_capabilities(alice):
    anth = add(alice, "anthropic").json()["id"]
    r = alice.put("/api/v1/ai/routes/embedding", json={"provider_id": anth, "model": "x"})
    assert r.status_code == 422 and r.json()["title"] == "NO_EMBEDDINGS"
    assert alice.put("/api/v1/ai/routes/rag_answer", json={"provider_id": anth, "model": "c"}).status_code == 200
    assert alice.put("/api/v1/ai/routes/nope", json={"provider_id": anth, "model": "c"}).status_code == 422
    routes = {r["task_type"]: r for r in alice.get("/api/v1/ai/routes").json()}
    assert len(routes) == 7 and routes["rag_answer"]["model"] == "c" and routes["embedding"]["model"] is None
    alice.delete(f"/api/v1/ai/providers/{anth}")
    assert all(r["provider_id"] is None for r in alice.get("/api/v1/ai/routes").json())


def test_consent_required_before_document_content_leaves(alice):
    pid = add(alice).json()["id"]
    alice.put("/api/v1/ai/routes/rag_answer", json={"provider_id": pid, "model": "gpt-4o-mini"})
    CALLS.clear()
    msgs = [Message("user", "page text")]
    with SessionLocal() as db:
        with pytest.raises(gateway.ConsentRequired):
            gateway.generate(db, uid(), "rag_answer", msgs)
        assert CALLS == []  # nothing was sent
    assert alice.patch(f"/api/v1/ai/providers/{pid}", json={"consent": True}).json()["consented"]
    with SessionLocal() as db:
        assert gateway.generate(db, uid(), "rag_answer", msgs).text == "hi"
    usage = alice.get("/api/v1/ai/usage").json()
    assert usage["indicative"] and usage["items"] == [{
        "provider": "openai", "model": "gpt-4o-mini", "task_type": "rag_answer", "calls": 1,
        "input_tokens": 1000, "output_tokens": 500, "errors": 0, "estimated_cost": 0.00045}]


def test_no_route_and_inactive_provider(alice):
    with SessionLocal() as db, pytest.raises(gateway.NoRoute):
        gateway.generate(db, uid(), "verification", [Message("user", "x")], contains_document=False)
    pid = add(alice).json()["id"]
    alice.put("/api/v1/ai/routes/verification", json={"provider_id": pid, "model": "m"})
    alice.patch(f"/api/v1/ai/providers/{pid}", json={"is_active": False})
    with SessionLocal() as db, pytest.raises(gateway.NoRoute):
        gateway.generate(db, uid(), "verification", [Message("user", "x")], contains_document=False)


def test_failure_never_falls_back(alice):
    oa = add(alice).json()["id"]
    add(alice, "anthropic")
    alice.put("/api/v1/ai/routes/verification", json={"provider_id": oa, "model": "unpriced"})
    FAIL.add("api.openai.com")
    CALLS.clear()
    with SessionLocal() as db, pytest.raises(ProviderError) as e:
        gateway.generate(db, uid(), "verification", [Message("user", "x")], contains_document=False)
    assert e.value.code == "PROVIDER_ERROR"
    assert len(CALLS) == base.RETRIES and {c.url.host for c in CALLS} == {"api.openai.com"}
    with SessionLocal() as db:
        assert db.scalar(select(AIUsageLog.status)) == "PROVIDER_ERROR"
    item = alice.get("/api/v1/ai/usage").json()["items"][0]
    assert item["errors"] == 1 and item["estimated_cost"] is None  # unknown price -> no estimate


def test_anthropic_message_shape(alice):
    pid = add(alice, "anthropic").json()["id"]
    alice.put("/api/v1/ai/routes/course_generation", json={"provider_id": pid, "model": "m"})
    CALLS.clear()
    with SessionLocal() as db:
        r = gateway.generate(db, uid(), "course_generation",
                             [Message("system", "rules"), Message("user", "q")], contains_document=False)
    body = json.loads(CALLS[0].content)
    assert r.text == "claude" and body["system"] == "rules" and body["messages"] == [{"role": "user", "content": "q"}]


def test_replace_key_validates(alice):
    pid = add(alice).json()["id"]
    r = alice.patch(f"/api/v1/ai/providers/{pid}", json={"api_key": "sk-bad-key-9999"})
    assert r.status_code == 422
    assert alice.get("/api/v1/ai/providers").json()["configured"][0]["key_hint"] == "••••1234"
