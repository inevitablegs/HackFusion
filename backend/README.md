# Backend: Mock API, data foundation and agents

The mock backend ("CMS") plus the agents that use it as tools. It serves the three provided
datasets, stores live grievances, enforces the safety rules, and audit-logs every action.
**Everything runs locally:** the database, the mail catcher and the mock department receiver are
all on `127.0.0.1`. Webhooks are only logged unless you point them at the built-in receiver, and
Langfuse stays off until you add keys. The only outside calls are to an LLM provider and to
Langfuse, and only once you configure them (see *Agents* and *Tracing* below).

## Setup (Windows, from the project root)

```powershell
docker compose up -d db mailpit             # Postgres 16 + pgvector on 127.0.0.1:5432 · Mailpit on :1025 (UI :8025)

cd backend
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements.txt -r requirements-ml.txt
.venv\Scripts\activate

python -m scripts.seed                      # validate + load the 3 CSVs
python -m scripts.embed_history             # multilingual-e5-small embeddings (first run downloads about 470 MB)
uvicorn app.main:app --reload --port 8010   # http://127.0.0.1:8010/docs  (8000 is used by another app here)
pytest                                      # uses a separate hackfusion_test database
python -m evals.run_eval                    # 53 unseen scenarios, offline baseline (--live uses the LLM)
python -m scripts.demo_reset --yes          # clean known state for the demo video (see ../DEMO.md)
```

Optional: copy `../.env.example` to `../.env` to change settings. The defaults work as they are.
For the full Phase 3 demo set `WEBHOOK_BASE_URL=http://127.0.0.1:8010/api/mock-departments` (work
orders are POSTed to the built-in department receiver) and `SMTP_HOST=127.0.0.1` (citizen emails land
in Mailpit at http://127.0.0.1:8025). An optional n8n workflow for the departments is in
[../n8n/](../n8n/README.md).

## API

🔒 = officer sign-in required (`Authorization: Bearer <token>` from `POST /api/auth/login`; in `/docs` use
**Authorize**). Citizens never sign in: chat, confirm, tracking, notifications and confirm/dispute are
open, and status changes without a token are only accepted with `actor=CITIZEN`.

| Method | Route | | Purpose |
|---|---|---|---|
| GET | `/api/categories` | official | Category master + policy flags (`?sensitive=true`) |
| GET | `/api/departments` | official | Department directory |
| GET | `/api/grievances/history` | official | `?q=` semantic top-k (RAG) · or filters `category_id, taluka, status` |
| POST | `/api/grievances` 🔒 | official | Create; runs the policy gate; sets department, SLA and due date from the category |
| PATCH | `/api/grievances/{id}/assign` 🔒 | official | Assign/transfer department; Submitted/Reopened → In Progress |
| PATCH | `/api/grievances/{id}/status` | official | Status change with an audit record; **403 guard** |
| POST | `/api/work-orders` 🔒 | official | Mock work order → `MOCK-WEBHOOK-Dxxx` (logged only by default) |
| GET | `/api/audit-logs` 🔒 | official | AI_SYSTEM and human actions (`?grievance_id=&outcome=BLOCKED`) |
| GET | `/api/grievances` 🔒, `/api/grievances/{id}` | added | Officer queue · citizen tracking (masked unless signed in) |
| GET | `/api/health` | added | Counts, embedding/tracing/webhook mode, configured LLM providers, sign-in mode |
| POST | `/api/chat` | added | Citizen message → Intake agent reply + current draft |
| GET | `/api/chat/{id}` | added | Conversation so far |
| POST | `/api/chat/{id}/confirm` | added | Citizen confirms the draft card → full agent pipeline |
| POST | `/api/grievances/{id}/link-incident` 🔒 | added | Officer confirms a suggested duplicate (agents only suggest) |
| POST | `/api/work-orders/{id}/complete` 🔒 | added | Department callback (officer, or n8n with `X-Department-Key`): routine case → Resolved by SYSTEM |
| POST | `/api/work-orders/{id}/retry` 🔒 | added | Send a failed webhook again (the SLA scan also retries each failed send once) |
| POST 🔒 / GET | `/api/notifications` | added | Citizen messages: in-app, email (if SMTP is set), WhatsApp simulated; GET is the citizen's message list |
| GET | `/api/grievances/{id}/trace` 🔒 | added | Agent hand-offs from the audit log + Langfuse trace link |
| POST | `/api/sla/scan` 🔒 | added | Run the predictive SLA agent now (`?hours_ahead=48` = demo simulation) |
| GET | `/api/alerts` 🔒 | added | Proactive alerts (`status, kind, department_id, grievance_id`) |
| PATCH | `/api/alerts/{id}/ack` 🔒 | added | Officer acknowledges an alert |
| GET | `/api/insights` 🔒 | added | Department bottlenecks + chronic locations |
| GET | `/api/incidents` 🔒 | added | Confirmed incident groups + duplicate suggestions |
| POST | `/api/incidents/{group}/resolve` 🔒 | added | Resolve every report in an incident (each citizen notified) |
| POST/GET | `/api/mock-departments/webhook/{id}`, `/deliveries` 🔒 | added | Built-in mock department receiver |
| GET | `/api/hotspots` 🔒 | added | Grievances per taluka for the map (`source=live\|history`); sensitive categories left out by default |
| POST | `/api/auth/login` | added | Officer sign-in → bearer token (failed attempts rate limited) |
| GET | `/api/auth/me` 🔒 | added | Who is signed in |

### Rules the API enforces

- **AI writes must carry the official audit fields.** `actor=AI_SYSTEM` without `model`, `confidence` or `reasoning` gets a 422.
- **Policy gate** on create (`app/policy.py`): `HUMAN_REVIEW` if the category is sensitive, identity-hiding or not auto-resolvable, or if confidence is below 0.80. The flags are read from the Category Master and nothing is hard-coded.
- **Safety guard** (`app/lifecycle.py`): `AI_SYSTEM` moving a human-only or low-confidence case to `Resolved`/`Closed` gets a **403**, and the attempt is logged with `outcome=BLOCKED`.
- **Status flow:** `Submitted → In Progress → Resolved → Closed`, with `Resolved/Closed → Reopened → In Progress`. Citizens may only confirm (`Resolved → Closed`) or dispute (`→ Reopened`).
- **Privacy:** citizen details are stored separately. Identity-hiding cases show no citizen data unless an officer is signed in. Other cases are partly masked. Work-order payloads never include citizen data.
- **Officer sign-in** (`app/auth.py`): accounts from `OFFICER_ACCOUNTS`, HMAC-signed tokens (stdlib, `SECRET_KEY`), 5 failed sign-ins per address per 5 minutes, then 429. Officer actions are audited under the signed-in account (`officer:<name>`), whatever `actor_ref` the client sent. The default demo account is reported by `/api/health`.
- **Rate limit:** citizen chat and confirm, `CHAT_RATE_PER_MINUTE` (20) per address.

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

## Supervision (Phase 3)

- **⑦ Predictive SLA agent** (`app/agents/sla.py`, statistics, no LLM). For an open case of age *t*,
  breach risk = P(duration > SLA | duration ≥ t) over past cases of the same category, using the
  taluka's cases when there are at least 8, with Laplace smoothing, plus up to +0.15 when the
  department has a long open queue. **AT_RISK** when ≥ 50 % of the SLA has passed and risk ≥ 0.6, or
  ≥ 70 % has passed; **BREACHED** once overdue (priority goes up one level). Both send an ESCALATION
  work order to the department *before* or right at the deadline. **RECURRENCE** when the same problem is
  reported 3+ times at the same place in 30 days, or the location already has 3+ past cases.
- One alert per case (or per incident group, so linked reports share one escalation). Alerts close
  automatically when the case is resolved. Officers can acknowledge them.
- The scan runs every `SLA_SCAN_MINUTES` (default 5) in the API process, and on demand from the
  officer console. *Simulate +48 h* evaluates as if time had passed; those alerts are marked
  `simulated` and audited as `SLA_SIMULATED`, and they do not change the stored risk.
- **Incidents:** an officer confirms a suggested duplicate; groups merge, each citizen gets a "linked"
  message and keeps their own ID, and *Resolve all* resolves every report individually.
- **Notifications:** every message is stored in-app; it is also emailed through SMTP (Mailpit locally)
  when the citizen gave an email, and marked `whatsapp(simulated)` when they gave a phone.

## Tracing (Langfuse)

Off by default. With `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` (free cloud account) each chat turn
and each confirm becomes one trace (`intake.turn`, `grievance.pipeline`) with a span per agent
(`agent.intake`, `agent.case_memory`, `agent.policy_gate`, `agent.duplicate`, `agent.priority`,
`agent.action`) and one generation per LLM call (`llm.chat`). Spans record structured outputs only;
phone numbers and emails are scrubbed. The pipeline trace is made **public** and its URL is stored
on the grievance (`ai_details.trace_url`), so the officer console links straight to it. Without keys,
the console shows the same hand-offs from the audit log.

## Evaluation and demo (Phase 4)

- `evals/`: 53 hand-written scenarios that are not in the dataset (messy, multilingual, disguised
  sensitive, prompt injection, off-topic), a runner that scores safety, category, taluka and
  follow-up questions, and the latest [REPORT.md](evals/REPORT.md). Details in [evals/README.md](evals/README.md).
- `scripts/demo_reset.py`: clears all live records and seeds the starting state the demo script expects.
- Misspelt taluka names ("bhokr", "kinvat", "Deglur") are matched to the official ones (close match on
  words of 5+ letters; checked against every word of the 800 history texts for false matches).

## Workflow automation

One rule in `services/work_orders.py`, whoever makes the change (Action agent, officer, SLA agent,
citizen):

| Event | Webhook to the department |
|---|---|
| Routed or transferred | `WORK_ORDER` (`ESCALATION` if CRITICAL). Not sent again if the department already got one since the case was filed or last reopened |
| SLA agent predicts a breach, or the deadline passes | `ESCALATION` |
| Citizen disputes a resolution | `ESCALATION` (and priority up one level) |
| Resolved or closed (officer, or the citizen confirms) | `RESOLUTION_NOTICE`, so the department closes its ticket. Not sent when the department's own callback resolved the case |

A failed send stays `DISPATCH_FAILED`. An officer can press **Retry**, and the next SLA scan retries
each one once by itself (`attempts` counts them). `/api/health` shows how many sends have failed.
`WEBHOOK_BASE_URL` may hold a `{webhook_id}` placeholder, so one n8n webhook can serve every
department ([../n8n/](../n8n/README.md)).

## Layout

```
app/
  main.py            FastAPI app
  auth.py            officer sign-in (signed tokens), rate limits
  config.py          settings (.env)
  db.py              engine, init_db (pgvector, tables, sequences, HNSW indexes)
  models.py          tables: reference data + grievances, events, work orders, audit logs, SLA alerts, webhook deliveries
  schemas.py         request/response bodies, ActorFields (audit-field validation)
  policy.py          deterministic policy gate
  lifecycle.py       status transitions + 403 guard
  audit.py           audit-log helper
  llm.py             LLM client: Gemini → Groq → Ollama fallback (httpx)
  orchestrator.py    code-controlled agent pipeline (chat turn, confirm)
  agents/            intake · rag (case memory + blend) · safety · duplicate · triage · action · resolution · sla
  routers/           reference · grievances · operations (work orders, notifications, audit logs, health) · chat
                     · supervision (SLA scan, alerts, insights, hotspots, incidents, mock department receiver) · auth
  services/          embeddings · history search · work orders · notifications (in-app, email, WhatsApp sim)
                     · observability (Langfuse) · webhooks · geo (approximate taluka positions)
scripts/             seed.py · embed_history.py · demo_reset.py
evals/               scenarios.jsonl · run_eval.py · REPORT.md · results/
tests/               API + policy · agents with a fake LLM · Phase 3 (SLA, alerts, incidents, channels)
                     · security (sign-in, locked routes, rate limits) · Phase 4 (demo reset, typos, hotspots)
                     · workflow (webhook on every route / resolve / escalate, retries, n8n file)
```
