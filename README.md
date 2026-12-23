# Agentic AI for Intelligent Grievance Redressal

HackFusion 4.0 · Nanded district (synthetic data) · runs locally at ₹0

Citizens describe a problem in Marathi, Hindi or English, by text or voice. A chain of agents turns
it into a structured grievance, checks it against the official Category Master, looks up similar
past cases, spots duplicates, scores priority, and either acts on its own (routine cases) or hands
it to an officer (sensitive or uncertain cases). A predictive agent watches every open case and
escalates **before** its deadline. Every AI step is logged with its model, confidence and reasoning,
and traced in Langfuse.

| | |
|---|---|
| Architecture and decisions | [ARCHITECTURE.md](ARCHITECTURE.md) · overview page [architecture/index.html](architecture/index.html) |
| Mock API and agents | [backend/README.md](backend/README.md) (routes, rules, agents) · live docs at `/docs` |
| Web app | [frontend/README.md](frontend/README.md) |
| Evaluation on 53 unseen scenarios | [backend/evals/REPORT.md](backend/evals/REPORT.md) · method in [backend/evals/README.md](backend/evals/README.md) |
| Demo video script | [DEMO.md](DEMO.md) |
| Public trace link | *added once Langfuse keys are configured* |

## The six capabilities

| # | Capability | Where it is |
|---|---|---|
| 1 | Conversational intake, voice + text, mr/hi/en | Intake agent (multi-turn, JSON validated against the 30 categories and 16 talukas, asks for what is missing, never guesses the taluka) · browser voice input · confirmation card before anything is filed · page in Marathi, Hindi or English, replies read aloud |
| 2 | Safety and policy gate | Deterministic gate on the Category Master's `sensitive`, `identity_hiding`, `auto_resolution_allowed` flags + confidence ≥ 0.80 · a word/injection scan that can only make it stricter · **AI and SYSTEM get a 403 (and a BLOCKED audit row) if they try to resolve or close a human-only case** |
| 3 | Case memory (RAG) | `multilingual-e5-small` embeddings of all 800 past cases in pgvector · top-5 similar cases shown with their resolutions · agreement of those cases blended into the confidence |
| 4 | Duplicate detection and grouping | cosine ≥ 0.92 + same taluka + 7 days → *suggestion* · an officer confirms · incident groups where every report keeps its own ID, status and messages · resolve-all resolves each one individually |
| 5 | Predictive SLA escalation | breach risk = P(duration > SLA \| still open at this age) from past cases · AT_RISK / BREACHED alerts with an escalation work order sent before the deadline · recurrence and chronic-location alerts · department bottlenecks and a taluka hotspot map |
| 6 | Real-world action (tools) | Action agent with 4 tools bound to one grievance (assign, work order, notify, request review) · no resolve/close tool, unknown tools refused and audited · work orders POSTed to a mock department webhook (or n8n) · messages in-app, by e-mail (Mailpit locally) and WhatsApp (simulated) |

Workflow automation: every event reaches the department by webhook, whoever caused it.
Routing or a transfer sends a **work order** (an **escalation** if CRITICAL). The SLA agent and
citizen disputes send **escalations**. Resolving or closing a case sends a **resolution notice**.
A failed send can be retried by an officer, and the SLA scan retries it once by itself. The
department's "work done" callback resolves routine cases. The built-in receiver works with
nothing else running, and [n8n/](n8n/README.md) has an importable n8n workflow for the same flow.

Admin view: queue with AI summary, sentiment, confidence, policy-gate reason, similar cases,
duplicate groups, SLA/escalation alerts, the full audit log and the agent trace. Dispute loop: the
citizen confirms or disputes a resolution; a dispute reopens the case, raises its priority and sends
an escalation.

## Responsible AI, enforced in code

- Sensitive cases are never auto-closed, by any actor but a human officer (tested).
- No automated rejection exists: there is no reject tool or status.
- Category, confidence, retrieved cases and risk scores are always labelled as AI suggestions or predictions.
- Prompt injection cannot route around the policy gate (tested with a model "tricked" into full confidence).
- Identity-hiding cases show no citizen details outside the signed-in officer console; other public views are masked.
- The hotspot map is taluka-level only and leaves sensitive categories out by default.
- Officer actions are recorded under the signed-in officer's name. Failed sign-ins and citizen chat are rate limited.
- Every AI action is in the audit log with `{actor, model, confidence, timestamp, reasoning}`.

## Run it

Needs Docker Desktop, Python 3.12 with [uv](https://docs.astral.sh/uv/), and Node 22 (or 20.19+).

```powershell
# one time
docker compose up -d db mailpit
cd backend
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements.txt -r requirements-ml.txt
.venv\Scripts\python.exe -m scripts.seed            # load and validate the 3 CSVs
.venv\Scripts\python.exe -m scripts.embed_history   # embeddings (downloads the model once, ~470 MB)
cd ..\frontend; npm install; cd ..

# every time
.\start-dev.ps1              # or .\start-dev.ps1 -Offline for no LLM calls at all
```

Then open http://127.0.0.1:5173 (citizen) and http://127.0.0.1:5173/#/officer (officer; demo sign-in
`officer` / `officer-demo`, change it with `OFFICER_ACCOUNTS`).

Optional, all free: a Gemini or Groq key (or local Ollama) in `.env` turns on the LLM agents;
without one, intake falls back to similar past cases and every case goes to an officer. Langfuse
keys turn on tracing. See [.env.example](.env.example).

Tests: `cd backend; .venv\Scripts\python.exe -m pytest` (separate test database, fake LLM, no network).

## Layout

```
backend/            FastAPI mock API + agents, scripts (seed, embeddings, demo reset), tests, evals
frontend/           React app: citizen chat and tracking, officer console
architecture/       one-page overview (also on GitHub Pages)
problem-statement/  the brief and the three provided datasets
docker-compose.yml  Postgres 16 + pgvector, Mailpit, optional n8n
n8n/                importable n8n workflow: the mock department (optional)
start-dev.ps1       start everything locally
```

All data is synthetic. Departments, webhooks and contacts are placeholders; nothing reaches a real office.
