# Deployment Guide

## Local development
```bash
cp .env.example .env
make setup
make backend      # :8000, migrations + seed run automatically on startup
make frontend     # :3000
```
Reset all local state with `make reset` (deletes `backend/storage`: both SQLite databases, uploads, PDFs).

Manual migration commands (from `backend/`):
```bash
.venv/bin/alembic upgrade head
.venv/bin/alembic revision --autogenerate -m "describe change"
```
Regenerate the sample RFP PDFs after editing `data/rfps/*/rfp_source.txt`: they are re-rendered automatically on
startup when the source is newer than the PDF.

## Docker Compose
```bash
docker compose up --build
```
Backend data persists in the `volterra-storage` volume. `NEXT_PUBLIC_API_URL` is baked into the frontend at build
time and must be reachable from the user's browser. (The compose files were written but not built in the development
environment, which had no Docker.)

## Moving toward production
| POC choice | Production replacement |
|---|---|
| SQLite (app + checkpoints) | Postgres; `langgraph-checkpoint-postgres` |
| In-process thread pool runner | Durable worker queue (e.g. Celery/RQ/Temporal) with the same resume semantics |
| SSE polling the events table | Postgres LISTEN/NOTIFY or Redis pub/sub |
| Self-declared approver role | SSO/OIDC with role claims; approvals bound to authenticated identity |
| Local file storage | Object storage with signed URLs |
| Synthetic catalog / rules JSON | CPQ / ERP product master and governed rule repository (e.g. Salesforce CPQ, SAP) via integration adapters |
| Mock / OpenAI-compatible LLM | Approved enterprise LLM gateway with logging, PII redaction and evals in CI |

## Operational notes
- Health: `GET /health`; OpenAPI: `/docs`.
- Logs never include API keys or raw document text; LLM failures are logged by exception type only.
- Upload limits: 15 MB, PDF/DOCX/TXT; scanned PDFs without a text layer are rejected with 422.
