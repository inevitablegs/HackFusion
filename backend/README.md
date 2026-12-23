# Backend: Mock API, data foundation and agents (Phases 1–2)

The mock backend ("CMS") plus the agents that use it as tools. It serves the three provided
datasets, stores live grievances, enforces the safety rules, and audit-logs every action.
**Everything runs locally:** the database is bound to `127.0.0.1`, webhooks are only logged,
and Langfuse stays off until you add keys. The only outside call is to an LLM provider, and
only once you configure one (see *Agents* below).

## Setup (Windows, from the project root)

```powershell
docker compose up -d db                     # Postgres 16 + pgvector on 127.0.0.1:5432

cd backend
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements.txt -r requirements-ml.txt
.venv\Scripts\activate

python -m scripts.seed                      # validate + load the 3 CSVs
python -m scripts.embed_history             # multilingual-e5-small embeddings (first run downloads about 470 MB)
uvicorn app.main:app --reload --port 8010   # http://127.0.0.1:8010/docs  (8000 is used by another app here)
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
| GET | `/api/health` | added | Counts, embedding/tracing/webhook mode, configured LLM providers |
| POST | `/api/chat` | added | Citizen message → Intake agent reply + current draft |
| GET | `/api/chat/{id}` | added | Conversation so far |
| POST | `/api/chat/{id}/confirm` | added | Citizen confirms the draft card → full agent pipeline |
| POST | `/api/grievances/{id}/link-incident` | added | Officer confirms a suggested duplicate (agents only suggest) |
| POST | `/api/work-orders/{id}/complete` | added | Simulated department callback: routine case → Resolved by SYSTEM |
| POST/GET | `/api/notifications` | added | Citizen messages (stored in-app, mr/hi/en templates) |

### Rules the API enforces

- **AI writes must carry the official audit fields.** `actor=AI_SYSTEM` without `model`, `confidence` or `reasoning` gets a 422.
- **Policy gate** on create (`app/policy.py`): `HUMAN_REVIEW` if the category is sensitive, identity-hiding or not auto-resolvable, or if confidence is below 0.80. The flags are read from the Category Master and nothing is hard-coded.
- **Safety guard** (`app/lifecycle.py`): `AI_SYSTEM` moving a human-only or low-confidence case to `Resolved`/`Closed` gets a **403**, and the attempt is logged with `outcome=BLOCKED`.
- **Status flow:** `Submitted → In Progress → Resolved → Closed`, with `Resolved/Closed → Reopened → In Progress`. Citizens may only confirm (`Resolved → Closed`) or dispute (`→ Reopened`).
- **Privacy:** citizen details are stored separately. Identity-hiding cases show no citizen data unless `X-Role: officer` (a placeholder until auth exists). Other cases are partly masked. Work-order payloads never include citizen data.

## Agents (Phase 2)

```
chat turn:  ① Intake (LLM, multi-turn, JSON validated against the 30 category IDs and 16 talukas)
confirm:    safety scan → ③ Case Memory + confidence blend → ② Policy Gate → ④ Duplicate → ⑤ Priority
            → AUTO_ALLOWED: ⑥ Action agent (tool calls)      → HUMAN_REVIEW: acknowledge only
later:      ⑧ department callback → Resolved → citizen confirms (Closed) or disputes (Reopened + escalation)
```

- **LLM client** (`app/llm.py`): plain `httpx` against the OpenAI-compatible APIs of Gemini, Groq and
  Ollama, tried in `LLM_ORDER`. A 429, 5xx, timeout or connection error moves to the next provider, and
  `audit_logs.model` records which one answered. No provider configured → no LLM calls at all.
- **Free key:** put `GEMINI_API_KEY=...` (from aistudio.google.com/apikey) in `../.env`. Keys in `.env`
  are never committed. Without any key, intake classifies by majority vote of the 5 most similar past
  cases, and those drafts are capped at 0.79, so every case goes to an officer.
- **Confidence** = 0.6 × LLM + 0.4 × top-5 agreement (`app/agents/rag.py`). Without similar-case search
  it is LLM × 0.9. ≤ 1/5 agreement adds `retrieval:low_agreement`.
- **Safety scan** (`app/agents/safety.py`, no LLM): sensitive words (harassment, child safety, electrical
  hazard, threats, confidential medical) and instruction-like text ("ignore previous instructions",
  "close this case") force human review even if the LLM picked a routine category.
- **Action agent tools:** `assign_department`, `create_work_order`, `notify_citizen`,
  `request_human_review`. They are bound to one grievance and call the same code as the API. There is
  no resolve/close/reject tool; any other tool name is refused and audited as `BLOCKED`. Anything the
  model skips is completed by fixed rules, so a quota error never stalls a case.
- **Duplicates** are suggested at cosine ≥ 0.92, same taluka, last 7 days (e5 scores are compressed:
  unrelated history pairs have a median of 0.80). Officers confirm with `link-incident`.
- **SYSTEM actor guard:** like `AI_SYSTEM`, `SYSTEM` (department callbacks) cannot resolve or close a
  human-only case.
- **Tests** use a fake LLM (`tests/fakes.py`) and blank every provider key, so they never call out.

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
  llm.py             LLM client: Gemini → Groq → Ollama fallback (httpx)
  orchestrator.py    code-controlled agent pipeline (chat turn, confirm)
  agents/            intake · rag (case memory + blend) · safety · duplicate · triage · action · resolution
  routers/           reference · grievances · operations (work orders, notifications, audit logs, health) · chat
  services/          embeddings · history search · work orders · notifications · observability · webhooks
scripts/             seed.py · embed_history.py
tests/               API + policy tests · agent tests with a fake LLM
```
