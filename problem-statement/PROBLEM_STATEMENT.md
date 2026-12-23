# HackFusion 4.0 — Official Problem Statement

> Source: https://hackfusion.in/problem-statement (captured 2026-12-23)
> Track: **AGENTIC AI TRACK** · ID: `agentic-grievance-redressal`

## Agentic AI for Intelligent Grievance Redressal

**Tagline:** Turn a traditional submit-and-wait grievance portal into an autonomous, proactive, multi-agent redressal system.

---

## Executive Overview

You have to build an Agentic AI System that transforms a traditional submit-and-wait grievance portal (college or district) into an intelligent redressal ecosystem. The system should behave like an expert grievance officer: understand voice/text complaints in multiple languages, consult similar past cases, detect duplicates, enforce sensitivity and policy rules, predict delays, and autonomously execute backend tasks such as routing, status updates and notifications, with human review wherever risk or uncertainty is high.

### Paradigm shift

| Traditional Portals | HackFusion Agentic Redressal |
|---|---|
| Rigid submit-and-wait forms | Voice-enabled messy human complaint structuring |
| Language barriers & lost colloquial nuances | Conversational intake in Marathi, Hindi & English |
| Duplicate complaints choke queues silently | Vector RAG memory referencing past precedents |
| Reactive triage only after deadlines breach | Proactive SLA breach alerts before delays occur |
| Siloed departments with manual dispatch delays | Autonomous tool execution with policy gates |

---

## The 6 Agentic Capabilities

Your system will be judged on its ability to autonomously orchestrate these six capabilities:

### 1. Conversational Intake — *Multimodal & Multilingual Interface* `VOICE + TEXT`
A natural interface (text-based and voice-based) that accepts messy, human-like complaints in Marathi, Hindi or English and converts them into a structured draft (category, description, location, urgency, missing details) for the citizen to confirm before submission.
- Voice & text intake handling informal, colloquial complaints
- Fluent support for Marathi, Hindi, and English
- Extracts structured payload: Category, Description, Location, Urgency, & Missing Details
- Citizen confirmation gate before final ticket submission

### 2. Safety & Policy Enforcement — *Grievance Category Master Gatekeeper* `SOURCE OF TRUTH`
The system must use the provided Grievance Category Master Sheet as its "Source of Truth." It must autonomously decide whether a case can be auto-resolved or must stay under human review, based on the "Sensitive" and "Identity-Hiding" flags and a confidence threshold. Sensitive cases must never be auto-closed.
- Grievance Category Master Sheet strictly enforced as ground truth
- Autonomous evaluation of "Sensitive" & "Identity-Hiding" policy flags
- Confidence threshold gating for automatic decisions
- **CRITICAL RULE: Sensitive cases must NEVER be auto-closed under any circumstances**

### 3. Case Memory (RAG) — *Vector Store Semantic Retrieval* `EVIDENCE-BASED`
Embed grievances in a vector store and retrieve the top-k similar cases from the Mock Grievance History. Retrieved cases are supporting evidence, not the final decision.
- Dense semantic vector embeddings of inbound complaints
- Top-k similarity retrieval from the Mock Grievance History dataset
- Synthesizes past resolutions and precedents as supporting context
- Explainable evidence rationale supplied to both agents and reviewers

### 4. Duplicate Detection & Grouping — *Semantic, Temporal & Geo Clustering* `NO SILENT DROPS`
Use semantic similarity, location and time windows to group related complaints into one incident. Every grievance keeps its own reference number and updates; never silently merge or discard a complaint.
- Multi-factor clustering: semantic embeddings + geographic location + time windows
- Consolidates related reports into single root incidents
- Preserves unique tracking reference numbers for every citizen
- Zero silent drops: every grievance receives individual updates & status notifications

### 5. Predictive Intelligence — *Proactive SLA Breach Escalation* `PROACTIVE AI`
The system must be "Proactive." Based on the Mock Grievance History and configured SLAs, it should identify cases likely to breach their deadline or recur, and raise an escalation alert before the delay occurs.
- Analyzes historical resolution durations against configured department SLAs
- Identifies tickets at high risk of deadline breach or chronic recurrence
- Dispatches pre-emptive escalation alerts before breaches materialize
- Surfaces bottleneck insights directly to department supervisors

### 6. Real-world Action (Tool Use) — *Autonomous Backend Execution* `AGENTIC TOOLS`
The system shouldn't just "talk." It must execute actions such as updating your mock database, assigning the responsible department, triggering webhooks (mock webhooks or n8n/Zapier), or sending status updates via channels like email, WhatsApp.
- Executes state changes directly in the mock database/backend
- Autonomous assignment to designated department assignees
- Dispatches webhooks to trigger external workflows (mock/n8n/Zapier)
- Delivers real-time status updates via simulated channels (email, WhatsApp)

---

## Data Assets & Mock Backend (DATA & ENVIRONMENT // MOCK TEST PACK)

> **IMPORTANT NOTICE: SYNTHETIC MOCK DATA ONLY.** All records across these CSV files (categories, grievance complaints, departments, SLAs, talukas, and contact channels) are purely synthetic data provided exclusively for local development, schema alignment, and prototyping. **This dataset will NOT be used during the actual hackathon evaluation or live judging rounds.** During final judging, agents will be evaluated on fresh, unseen evaluation scenarios.
>
> All email addresses, phone channels, and webhook IDs within the directory are non-operational mock placeholders. Do not attempt to contact or trigger real notifications to them.

### A. Three core mock datasets (saved locally in `data/`)

| # | Dataset | File | Size | Records |
|---|---|---|---|---|
| 1 | Grievance Category Master | [data/grievance_category_master.csv](data/grievance_category_master.csv) | 7.7 KB | 30 category definitions |
| 2 | Mock Grievance History | [data/mock_grievance_history.csv](data/mock_grievance_history.csv) | 243 KB | 800 past synthetic cases |
| 3 | Department Directory | [data/department_directory.csv](data/department_directory.csv) | 8.5 KB | 20 department profiles |
| – | Dataset Schema & Integration Notes | [data/README_dataset_notes.txt](data/README_dataset_notes.txt) | 2.4 KB | – |
| – | Dataset & Architecture Guide (PDF) | [dataset_Guide.pdf](dataset_Guide.pdf) (text: [dataset_Guide.txt](dataset_Guide.txt)) | 318 KB | 3 pages |

**1. Grievance Category Master:** the single source of truth for categories and subcategories, responsible department mappings, default assignees, configured SLA days, and policy security flags.
- Badges: Source of Truth · SLA Config · Sensitive Flags · Auto-Resolution Eligibility
- Enforces ground truth for classification and routing
- Configures SLA deadlines used by Predictive Intelligence
- Sensitive & Identity-Hiding flags determine auto-resolution vs human review
- Columns: `category_id, category, subcategory, responsible_department_id, responsible_department, default_assignee, sla_days, sensitive, identity_hiding, default_priority, auto_resolution_allowed, policy_note`

**2. Mock Grievance History:** anonymised historical grievances containing complaint text, categories, broad talukas/localities, submission and resolution dates, resolution text, and feedback.
- Badges: RAG Vector Store · Historical Durations · Resolution Precedents · 800 Case Records
- Corpus for vector database semantic retrieval (top-k RAG context)
- Historical durations inform predictive delay and escalation models
- Demonstrates `AI_SYSTEM_DEMO` vs `HUMAN_OFFICER` resolution actor tagging
- Columns: `grievance_id, complaint_text, category_id, category, subcategory, department_id, broad_location_taluka, broad_location_locality, submission_date, resolution_date, status, resolution_text, citizen_feedback, priority, sla_days, sensitive, identity_hiding, resolution_actor, ai_auto_closed, data_origin`

**3. Department Directory:** directory of departments, service scopes, jurisdiction taluka mappings, and sample contact channels / mock webhook endpoints for routing and notifications.
- Badges: Jurisdiction Map · Routing Channels · Mock Webhooks · 16 Talukas
- Maps sample talukas across the illustrative district geography (Nanded district)
- Provides mock webhook IDs and email channels for action execution
- Target entity for routing, escalations, and inter-department transfers
- Columns: `department_id, department_name, service_scope, jurisdiction_type, jurisdiction_mapping, contact_email_demo, contact_channel, mock_webhook_id, is_real_contact, notes`

**Join keys**
- `mock_grievance_history.category_id` → `grievance_category_master.category_id`
- `mock_grievance_history.department_id` → `department_directory.department_id`
- `grievance_category_master.responsible_department_id` → `department_directory.department_id`

### B. Mock Backend & Audit Actor Requirements
- **No CMS Provided:** You must build a mock API / Backend service to host and serve the provided data assets.
- **Full Agent Interaction:** Agents must interact with this backend to read categories, check history, write new grievances, and update status and assignment.
- **Mandatory AI_SYSTEM Actor Logging:** Every AI action must be logged under a reserved `AI_SYSTEM` actor (model, confidence, timestamp, reasoning) so reviewers can tell whether a human or the AI handled the case.

Audit actor format specification:
```js
{ actor: "AI_SYSTEM", model: "gpt-4o / gemini", confidence: 0.94, timestamp: "...", reasoning: "..." }
```

Suggested REST endpoints (from the guide PDF; not mandatory):
```
GET   /api/categories              read the category master and policy flags
GET   /api/departments             read the department directory
GET   /api/grievances/history      search or retrieve historical cases
POST  /api/grievances              create a new grievance
PATCH /api/grievances/{id}/assign  update department/assignee
PATCH /api/grievances/{id}/status  update status with an audit record
POST  /api/work-orders             create a mock department work-order
GET   /api/audit-logs              view AI_SYSTEM and human actions
```

### C. Observability & Chain of Thought (MANDATORY) `NON-NEGOTIABLE`
> "Since this is an agentic system, traceability is non-negotiable."
- Must integrate an observability platform (e.g., **Langfuse, LangSmith**).
- The judges must be able to see the Chain of Thought (CoT): how the Intake Agent talked to the Policy Agent, which cases were retrieved, and why auto-resolution was approved or rejected.
- A live Trace Log link is required with every submission.
- (Guide PDF:) Show agent hand-offs, tool calls, retrieved case IDs, structured outputs, confidence values, policy-gate outcomes, timestamps and action results. Give concise decision explanations and policy reasons; do not expose private model reasoning or personal data.

---

## UI & Workflows
| Requirement | Description | Tag |
|---|---|---|
| Citizen Chat Interface | Chat-based interface to submit and track complaints. Voice and Marathi / Hindi support are high-value priorities. | CITIZEN FACING |
| Officer / Admin View | Queue showing AI summary, sentiment, confidence, policy-gate reason, duplicate groups, and any "SLA Breach / Escalation" alerts generated. | ADMIN VIEW |
| Workflow Automation | When a grievance is routed, resolved or escalated, agents must trigger a department work-order or escalation request via mock Webhook or API. | WEBHOOK / API |
| Citizen Dispute Mechanism | Citizens must be able to confirm or dispute a resolution; a dispute reopens the case automatically. | DISPUTE LOOP |
| Optional Bonuses | Automate confirmation emails / WhatsApp messages, a GIS hotspot map, or image-based before/after verification. | BONUS CREDITS |

---

## Responsible AI
| Rule | Description | Severity |
|---|---|---|
| No Automated Rejections or Liability | AI must not automatically reject a grievance, determine legal liability, or close a sensitive case. | CRITICAL |
| Holistic Priority Scoring | Priority should reflect severity, urgency and affected population, not just the raw number of submissions. | POLICY |
| Full Explainability | Every decision must be explainable: show confidence, retrieved past cases, and the exact policy rule applied. | AUDIT |
| No Fabricated Truths | Do not present AI summaries, risk scores or image assessments as verified facts. | ETHICS |

Additional safety rules from the guide PDF:
- Never auto-close a sensitive grievance.
- Use both Sensitive and Identity-Hiding flags from the Category Master; do not hard-code a separate category list.
- Do not automatically reject a grievance or determine legal liability.
- Keep human review for sensitive, uncertain or low-confidence cases.
- Do not silently merge duplicate complaints. Preserve each grievance reference number.
- Treat AI summaries, risk scores, retrieved cases and image assessments as recommendations, not verified facts.
- Do not expose personal identifiers or precise complainant locations in public dashboards.

---

## Recommended Implementation Workflow (from guide PDF)
1. **Ingest data:** Read all three CSV files and validate required columns, data types and unique IDs.
2. **Understand the complaint:** Accept a Marathi, Hindi or English text/voice complaint. Convert it into a structured draft (description, category suggestion, location, urgency, missing details). Ask the citizen to confirm before submission.
3. **Apply policy checks:** Look up the category in `grievance_category_master`. Treat `sensitive` and `identity_hiding` as mandatory policy inputs. Sensitive cases stay in human review and are never auto-closed.
4. **Retrieve similar cases:** Embed `complaint_text` from `mock_grievance_history` and retrieve the top-k similar records. Use them as supporting evidence only; a retrieved case must not override the category policy.
5. **Detect duplicates:** Compare semantic similarity together with broad location and time window. Suggest possible incident groups for human confirmation. Keep every grievance's own ID and status history.
6. **Route the case:** Use `responsible_department_id` to look up the department in `department_directory`. Create a mock assignment/work-order action rather than contacting a real department.
7. **Monitor SLA and escalation:** Use `sla_days` and `submission_date` to calculate a due date. Flag cases approaching or exceeding the deadline. Explain that these are demo SLA values.
8. **Log actions:** Record actor, timestamp, model or agent name, confidence, tool/action, affected record, policy rule and a concise decision summary for every AI action.

---

## Evaluation Rubric
| Criterion | Weight |
|---|---|
| Real-world problem understanding | 20% |
| Technical quality & working agentic implementation | 20% |
| Innovation and appropriate AI use | 15% |
| Feasibility and integration potential | 15% |
| Security, privacy and responsible AI | 10% |
| Accessibility and inclusion (language, voice) | 10% |
| Observability, traceability and demo quality | 10% |

---

## Submission Checklist
- [ ] **GitHub Repository:** clean code repository with a full README for your Mock APIs and architecture.
- [ ] **Observability Public Link:** publicly accessible dashboard link to view your live agentic trace logs (e.g. Langfuse / LangSmith).
- [ ] **Demo Walkthrough Video (2 to 5 minutes):** demonstrate 1 auto-resolved routine case, 1 sensitive case kept in human review, and 1 duplicate or escalation scenario.

Before submission, also confirm (guide PDF):
- [ ] Working chat-based grievance submission and tracking interface
- [ ] Officer/admin view with queue, AI summary, sentiment, confidence and policy-gate reason
- [ ] Duplicate groups and SLA/escalation alerts visible in the admin view

---

## Data limitations (guide PDF)
The generated history contains 800 synthetic examples with broad sample locations in Nanded district and illustrative complaint text, statuses, dates, resolutions and feedback. The category master contains 30 sample category/subcategory entries; the department directory contains 20 illustrative routing entries. The dataset lets teams build and test a prototype, not train or validate a production government decision system. If an authorised official dataset is supplied later, follow the provider's access, privacy and usage conditions instead.
