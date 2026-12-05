# Security review checklist

Spec §13.2 and phase 8 ask for an external audit or an independent review before the public launch.
This file lists what is already verified automatically, and what the reviewer must still check by hand.

## Verified by the test suite (`make test`)

| Requirement | Where |
|---|---|
| Every private route rejects anonymous calls (401) | `tests/test_access.py::test_private_routes_need_session` |
| Every route is listed: a new route without an access test fails CI | `test_every_private_route_is_covered` (reads the OpenAPI schema) |
| User A gets 404 on every route naming one of B's objects (14 object kinds) | `test_cannot_touch_other_users_objects` |
| B's ids in request bodies and query strings are refused | `test_other_users_ids_in_bodies_and_queries` |
| Lists only show the caller's data | `test_lists_are_own_only`, `test_revision_lists_are_own_only` |
| Admins see account metadata, never documents | `test_admin_cannot_read_user_documents` |
| Signed download links bound to the owner, 5 minutes | `test_download_link_bound_to_owner` |
| API keys encrypted (AES-256-GCM), never returned or logged | `tests/test_ai.py` |
| Prompt-injection: document text and student answers stay data | `tests/test_rag.py`, `tests/test_exercises.py` |
| Upload limits: size, pages, zip bombs, type sniffing | `tests/test_documents.py` |
| Session cookie HttpOnly / Secure / SameSite, rotation, lockout | `tests/test_auth.py` |
| Export has no secrets; deletion grace; purge removes files | `tests/test_account.py` |
| Production refuses an unsafe configuration; SMTP only after STARTTLS | `tests/test_account.py` |
| Static analysis | `bandit -r app` in CI |

## To check by hand (independent reviewer)

- [ ] Deployed headers on `https://DOMAIN` (HSTS, CSP on the API, `X-Frame-Options`, no `Server`).
- [ ] Only ports 80/443 (and SSH by key) reachable; PostgreSQL not exposed.
- [ ] Rate limiting on `/auth/*` behind Caddy uses the real client IP.
- [ ] `MASTER_KEY` and the backup passphrase are stored off the server; `.env` is `chmod 600`.
- [ ] Restore drill (`deploy/restore-test.sh`) run on the server, result recorded below.
- [ ] Dependency audit: `pip-audit` (API) and `npm audit --omit=dev` (web).
- [ ] Try the OWASP API Top 10 on a staging copy (object-level authorisation, mass assignment, SSRF via
      the provider base URL, resource consumption on uploads and generation).
- [ ] Legal pages have no remaining `[PLACEHOLDER]`.

## Record

| Date | Reviewer | Scope | Result |
|---|---|---|---|
| | | | |
