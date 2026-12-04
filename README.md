# DOCUAI

Turns personal and course documents into structured, verifiable knowledge: RAG chat with citations, generated courses, validated exercises, FSRS flashcards and a deterministic revision planner. BYOK multi-provider AI. Interface in French, Arabic and English.

## Layout

- `apps/api` — FastAPI backend (Python)
- `apps/web` — Next.js frontend, `[locale]` routes (fr, ar, en)
- `docs/` — evaluation set and design docs
- `design/docuai-ui.html` — UI direction mock-up

## Run (profile A)

```
cp .env.example .env   # fill in POSTGRES_PASSWORD and MASTER_KEY
make up                # db (pgvector), api :8000, web :3000
make test
```

Status: Phase 0 (skeleton, CI, evaluation set template).
