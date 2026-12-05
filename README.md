# DOCUAI

Turns personal and course documents into structured, verifiable knowledge: RAG chat with citations, generated courses, validated exercises, FSRS flashcards and a deterministic revision planner. BYOK multi-provider AI. Interface in French, Arabic and English.

## Layout

- `apps/api` — FastAPI backend (Python)
- `apps/web` — Next.js frontend, `[locale]` routes (fr, ar, en)
- `deploy/` — production stack (Docker Compose, Caddy, encrypted backups)
- `docs/` — evaluation set, [deployment guide](docs/deployment.md), [security review](docs/security-review.md)
- `design/docuai-ui.html` — UI direction mock-up

## Run (profile A)

```
cp .env.example .env   # fill in POSTGRES_PASSWORD and MASTER_KEY
make up                # db (pgvector), api :8000, web :3000
make test
```

Without Docker: `cd apps/api && python -m uvicorn app.main:app` (SQLite) and `cd apps/web && npm run dev`.

## Production

See [docs/deployment.md](docs/deployment.md): single VPS, `deploy/docker-compose.prod.yml`,
automatic HTTPS, separate document worker, daily encrypted backups and a quarterly restore drill.

Status: phases 0–8 implemented. Before a public launch: fill the `[PLACEHOLDERS]` of the legal
pages, configure SMTP, and have the security review in `docs/security-review.md` done by someone
independent.
