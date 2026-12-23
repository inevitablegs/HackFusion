# Demo walkthrough (2–5 minute video)

The submission asks for **1 auto-resolved routine case, 1 sensitive case kept in human review, and
1 duplicate or escalation scenario**. This script shows all three in about 4 minutes, plus voice,
Marathi, the trace and the safety guard.

## Before recording

1. LLM on: `GEMINI_API_KEY` (or `GROQ_API_KEY`) in `.env`. Without one, every case goes to an officer,
   so scene 1 cannot auto-resolve.
2. Langfuse on: `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` in `.env`, for the public trace link.
3. Start everything: `.\start-dev.ps1` (or the steps in README.md).
4. Reset the data: `cd backend; python -m scripts.demo_reset --yes`. This leaves:
   - GRV-2026-00001 and -00002: missed garbage collection in Gokunda, Kinwat (In Progress)
   - GRV-2026-00003: irregular water supply in Ardhapur, 75% of its SLA used
   - GRV-2026-00004: streetlight case in Bhokar, Resolved, waiting for the citizen
5. Open two tabs: citizen `http://127.0.0.1:5173/?lang=mr#/` and officer `http://127.0.0.1:5173/#/officer`
   (sign in). Use Chrome or Edge for voice.

## Scenes

**0:00 – 0:20 · The problem.** One sentence on the problem, then `architecture/index.html` (agent pipeline).

**0:20 – 1:30 · Scene 1: routine case, resolved automatically (Marathi, voice).**
- Citizen tab, page in Marathi. Press 🎤 बोला and say (or type):
  > आमच्या गल्लीत पाण्याची पाईपलाईन फुटली आहे, तीन दिवसांपासून पाणी वाया जात आहे.
- The agent asks for the taluka. Answer: **लोहा**. Optionally press 🔊 to hear the reply read aloud.
- The confirmation card shows category, department and expected time. Submit.
- Shown: grievance ID, *AI suggestion · confidence*, the steps (assigned, work order sent, citizen notified).
- Officer tab → Queue → open the case: agent summary, confidence, the similar past cases, the exact
  policy rule (`C003.auto_resolution_allowed=True; confidence 0.9x >= 0.80`), work order dispatched to
  `MOCK-WEBHOOK-D002`, Marathi message to the citizen, *Agent trace* → Langfuse.
- Press **Simulate dept. completion**: the case becomes Resolved by SYSTEM. In the citizen tab
  (Track) press **हो, बंद करा**: Closed.

**1:30 – 2:30 · Scene 2: sensitive case kept for human review.**
- Citizen tab, type in English (or Marathi):
  > Some men follow the girls and pass comments near the college bus stop every evening. Nanded.
- The card says an officer will handle it personally and the identity stays confidential.
- Officer tab: decision **Human review**, rule
  `C017.sensitive=True | C017.identity_hiding=True | C017.auto_resolution_allowed=False` (plus the
  safety-scan signal), no work order, no action agent. In the citizen view the details are masked.
- Press **Approve & route**. The officer's routing sends the department's work order by itself (an
  *Escalation* when the priority is CRITICAL), and *Work orders* shows it as *sent*. Resolving it
  later as an officer sends a *Resolution notice*, so the department closes its ticket too.
- Optional, 20 s: in `http://127.0.0.1:8010/docs`, get a token from `POST /api/auth/login`, press
  **Authorize**, then `PATCH /api/grievances/{id}/status` as `AI_SYSTEM` with `Resolved`: **403**,
  and the case's audit log shows the BLOCKED attempt in red.

**2:30 – 3:40 · Scene 3: duplicate and escalation.**
- Citizen tab, a third report from the same place:
  > Garbage has not been collected for a week in Gokunda, Kinwat. The whole lane stinks.
- Officer tab → **Incidents**: the duplicate agent suggests it matches GRV-2026-00001. Press
  **Confirm same incident**: one incident, three reports, each with its own ID; each citizen gets a
  "linked" message.
- Header → **Run now** (predictive SLA): **Alerts (n)** shows *SLA at risk* for GRV-2026-00003
  (e.g. "85% of comparable past cases, still open at this age, breached") with an escalation
  already sent to the department. If the new report was classified as missed collection in
  Gokunda, a recurrence alert (3 reports, same place) appears too.
- **Insights**: department bottlenecks and the hotspot map (taluka level only).

**3:40 – 4:15 · Close.**
- `backend/evals/REPORT.md`: 53 unseen scenarios, sensitive cases kept for review 100%.
- The public Langfuse trace link from scene 1.

## If something goes wrong

- *The LLM is rate-limited*: the agents fall back to Groq or Ollama if configured; otherwise intake
  uses similar past cases and the case goes to an officer. Wait a minute and run the scene again.
- *No duplicate suggestion*: type the scene-3 sentence exactly, within 7 days of the reset.
- *Start over*: `python -m scripts.demo_reset --yes` (clears every live record).
