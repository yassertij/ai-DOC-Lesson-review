"""AI Gateway (spec §4.10, §6): the only place that decrypts keys and calls providers.

Rules: no silent fallback to another provider; document content needs the user's consent per provider;
every call is logged in ai_usage_logs without any content. Callers are sync (API threadpool, worker),
so each provider call runs in its own short event loop.
"""
import asyncio
import uuid
from functools import lru_cache
from pathlib import Path

import httpx
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.providers import REGISTRY
from app.ai.providers.base import (Adapter, EmbeddingResult, GenerationOptions, GenerationResult,
                                   Message, ProviderError)
from app.core.config import settings
from app.models import AIProvider, AITaskRoute, AIUsageLog
from app.security.crypto import decrypt_secret

TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests swap in httpx.MockTransport
PRICING = Path(__file__).resolve().parents[2] / "pricing" / "prices.yaml"


class NoRoute(Exception):
    pass


class ConsentRequired(Exception):
    def __init__(self, provider_id: uuid.UUID):
        self.provider_id = provider_id


def aad(p: AIProvider) -> str:
    return f"{p.user_id}:{p.provider}"


def available(name: str) -> bool:
    return name in REGISTRY and (name != "ollama" or bool(settings.ollama_url))


async def _call(name: str, key: str | None, fn):
    async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds, transport=TRANSPORT) as client:
        return await fn(REGISTRY[name](key, client))


def call(row: AIProvider, fn):
    """Decrypt the key just for this call; it never leaves this function's frame."""
    if not available(row.provider):
        raise ProviderError("UNAVAILABLE")
    key = decrypt_secret(row.encrypted_api_key, row.key_nonce, aad(row)) if row.encrypted_api_key else None
    try:
        return asyncio.run(_call(row.provider, key, fn))
    finally:
        del key


def call_with_key(name: str, key: str | None, fn):
    """For validating a key before it is stored."""
    if not available(name):
        raise ProviderError("UNAVAILABLE")
    return asyncio.run(_call(name, key, fn))


@lru_cache
def prices() -> dict:
    return yaml.safe_load(PRICING.read_text(encoding="utf-8"))


def estimate(provider: str, model: str, tin: int, tout: int) -> float | None:
    if provider == "ollama":
        return 0.0
    p = (prices().get(provider) or {}).get(model)
    return None if p is None else round((tin * p["input"] + tout * p["output"]) / 1e6, 6)


def _route(db: Session, user_id: uuid.UUID, task: str,
           contains_document: bool) -> tuple[AIProvider, str]:
    route = db.scalar(select(AITaskRoute).where(AITaskRoute.user_id == user_id,
                                                AITaskRoute.task_type == task))
    row = route and db.get(AIProvider, route.provider_id)
    if not row or not row.is_active:
        raise NoRoute(task)
    if contains_document and not row.consented_at:
        raise ConsentRequired(row.id)
    return row, route.model


def check_route(db: Session, user_id: uuid.UUID, task: str, contains_document: bool = True) -> None:
    """Raises NoRoute / ConsentRequired without calling anything."""
    _route(db, user_id, task, contains_document)


def _log(db: Session, row: AIProvider, model: str, task: str, tin: int, tout: int, status: str):
    db.add(AIUsageLog(user_id=row.user_id, provider=row.provider, model=model, task_type=task,
                      input_tokens=tin, output_tokens=tout, status=status,
                      estimated_cost=estimate(row.provider, model, tin, tout)))
    db.commit()


def generate(db: Session, user_id: uuid.UUID, task: str, messages: list[Message],
             options: GenerationOptions | None = None, contains_document: bool = True) -> GenerationResult:
    row, model = _route(db, user_id, task, contains_document)
    try:
        r = call(row, lambda a: a.generate(messages, model, options or GenerationOptions()))
    except ProviderError as e:
        _log(db, row, model, task, 0, 0, e.code)
        raise  # no fallback (spec §4.10)
    _log(db, row, model, task, r.input_tokens, r.output_tokens, "ok")
    return r


def embedding_route(db: Session, user_id: uuid.UUID) -> tuple[str, str] | None:
    """(provider, model) of the user's active embedding route, or None. No consent check."""
    route = db.scalar(select(AITaskRoute).where(AITaskRoute.user_id == user_id,
                                                AITaskRoute.task_type == "embedding"))
    row = route and db.get(AIProvider, route.provider_id)
    return (row.provider, route.model) if row and row.is_active else None


def embed(db: Session, user_id: uuid.UUID, texts: list[str],
          contains_document: bool = True) -> EmbeddingResult:
    row, model = _route(db, user_id, "embedding", contains_document)
    try:
        r = call(row, lambda a: a.embed(texts, model))
    except ProviderError as e:
        _log(db, row, model, "embedding", 0, 0, e.code)
        raise
    _log(db, row, model, "embedding", r.input_tokens, 0, "ok")
    return r


def capabilities(name: str):
    return REGISTRY[name].capabilities


def needs_key(name: str) -> bool:
    return REGISTRY[name].needs_key


__all__ = ["Adapter", "ConsentRequired", "Message", "NoRoute", "ProviderError", "call",
           "call_with_key", "embed", "generate"]
