# Pedagogical evaluation set (spec §13.3)

Built by hand and versioned here. Phase 0 exit requires this file to exist; the content is filled in by a human.

## Documents (5)

| id | file | language | pages |
|---|---|---|---|
| D1 | | fr | |
| D2 | | fr | |
| D3 | | en | |
| D4 | | ar | |
| D5 | | | |

## Questions (150 in-scope + 30 off-topic)

Format, one row per question:

| id | doc | question | expected answer | expected pages | off_topic |
|---|---|---|---|---|---|
| Q001 | D1 | | | | no |
| X001 | — | | no source | — | yes |

## MVP thresholds

| Metric | Threshold |
|---|---|
| Correct source in top 5 chunks | ≥ 85 % |
| Cited pages correct | ≥ 95 % |
| Off-topic correctly refused | ≥ 90 % |
| Exercises passing structure validation | 100 % |
| MCQ with one verified correct answer (30 per level) | ≥ 90 % |
| Calculations verified by the deterministic engine | 100 % |

## Running the retrieval check

Put the files and a `set.yaml` (format in `apps/api/scripts/eval_rag.py`) under `docs/eval/`, then from `apps/api`:

```powershell
.venv\Scripts\python.exe scripts\eval_rag.py ..\..\docs\eval\set.yaml
```

It measures *source in top 5* and *off-topic refused* with lexical search on a throw-away database (nothing is sent to a provider). *Cited pages correct* needs a real model and is not automated yet.
