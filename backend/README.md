# Backend: Mock API + data foundation (Phase 1)

The mock backend ("CMS") that the agents will use as tools. It serves the three provided
datasets, stores live grievances, enforces the safety rules, and audit-logs every action.
**Everything runs locally:** the database is bound to `127.0.0.1`, webhooks are only logged,
and Langfuse stays off until you add keys.

## Setup (Windows, from the project root)

```powershell
docker compose up -d db                     # Postgres 16 + pgvector on 127.0.0.1:5432

cd backend
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements.txt -r requirements-ml.txt
.venv\Scripts\activate

python -m scripts.seed                      # validate + load the 3 CSVs
python -m scripts.embed_history             # multilingual-e5-small embeddings (first run downloads about 470 MB)
uvicorn app.main:app --reload               # http://127.0.0.1:8000/docs
pytest                                      # uses a separate hackfusion_test database
```

Optional: copy `../.env.example` to `../.env` to change settings. The defaults work as they are.

## API

| Method | Route | | Purpose |
|---|---|---|---|
| GET | `/api/categories` | official | Category master + policy flags (`?sensitive=true`) |
| GET | `/api/departments` | official | Department directory |
| GET | `/api/grievances/history` | official | `?q=` semantic top-k (RAG) · or filters `category_id, taluka, status` |
| POST | `/api/grievances` | official | Create; runs the policy gate; sets department, SLA and due date from the category |
| PATCH | `/api/grievances/{id}/assign` | official | Assign/transfer department; Submitted/Reopened → In Progress |
| PATCH | `/api/grievances/{id}/status` | official | Status change with an audit record; **403 guard** |
| POST | `/api/work-orders` | official | Mock work order → `MOCK-WEBHOOK-Dxxx` (logged only by default) |
| GET | `/api/audit-logs` | official | AI_SYSTEM and human actions (`?grievance_id=&outcome=BLOCKED`) |
| GET | `/api/grievances`, `/api/grievances/{id}` | added | Officer queue · citizen tracking |
| GET | `/api/health` | added | Counts, embedding/tracing/webhook mode |

### Rules the API enforces

- **AI writes must carry the official audit fields.** `actor=AI_SYSTEM` without `model`, `confidence` or `reasoning` gets a 422.
- **Policy gate** on create (`app/policy.py`): `HUMAN_REVIEW` if the category is sensitive, identity-hiding or not auto-resolvable, or if confidence is below 0.80. The flags are read from the Category Master and nothing is hard-coded.
- **Safety guard** (`app/lifecycle.py`): `AI_SYSTEM` moving a human-only or low-confidence case to `Resolved`/`Closed` gets a **403**, and the attempt is logged with `outcome=BLOCKED`.
- **Status flow:** `Submitted → In Progress → Resolved → Closed`, with `Resolved/Closed → Reopened → In Progress`. Citizens may only confirm (`Resolved → Closed`) or dispute (`→ Reopened`).
- **Privacy:** citizen details are stored separately. Identity-hiding cases show no citizen data unless `X-Role: officer` (a placeholder until auth exists). Other cases are partly masked. Work-order payloads never include citizen data.

## Layout

```
app/
  main.py            FastAPI app
  config.py          settings (.env)
  db.py              engine, init_db (pgvector, tables, sequences, HNSW indexes)
  models.py          tables: reference data + grievances, events, work orders, audit logs
  schemas.py         request/response bodies, ActorFields (audit-field validation)
  policy.py          deterministic policy gate
  lifecycle.py       status transitions + 403 guard
  audit.py           audit-log helper
  routers/           reference · grievances · operations (work orders, audit logs, health)
  services/          embeddings (multilingual-e5-small; bge-m3 via .env) · observability (Langfuse, off by default) · webhooks
scripts/             seed.py · embed_history.py
tests/               API + policy tests
```
