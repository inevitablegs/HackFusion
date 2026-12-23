# Frontend: citizen chat and officer console

React 19 + Vite + TypeScript, plain CSS. It talks only to the local API; the Vite dev server proxies
`/api` to `http://127.0.0.1:8010`.

```powershell
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173   (start the API on :8010 first)
npm run build        # type-check + production build into dist/
```

## Views

- **Citizen** (`#/`): chat with the Intake agent in Marathi, Hindi or English. When the draft is
  complete, a confirmation card shows the category, department and expected time; the citizen can
  correct the taluka/locality and optionally add a name, phone and email. After submitting, the page shows
  the grievance ID, the reply in the citizen's language, and what the agents did. *Track*
  (`#/track/GRV-…`) shows status, messages and history; a resolved case can be confirmed or disputed.
- **Officer** (`#/officer`, `#/officer/GRV-…`): queue sorted by priority and SLA, filters for policy
  decision and status. The detail panel shows the agent summary (always labelled as an AI suggestion
  with its confidence), every policy rule that fired, the safety-scan matches, similar past cases,
  a suggested duplicate, citizen details (unmasked for officers), work orders, messages and the full
  audit log (blocked attempts in red). Actions: approve & route, transfer, create a work order,
  simulate the department's completion callback, resolve and close as an officer. Queue cards and
  the detail panel also show the predicted breach risk, the citizen's sentiment, open alerts, the
  incident group, and an *Agent trace* (Langfuse link when tracing is on, otherwise the hand-offs
  from the audit log).
- **Alerts** (`#/officer/alerts`): proactive alerts from the SLA agent (at risk, breached,
  recurring problem) with the escalation sent; acknowledge, filter by status and kind.
  *Run now* runs the scan; *Simulate +48 h* is a demo that evaluates as if two days had passed.
- **Incidents** (`#/officer/incidents`): confirmed groups of reports about the same problem with
  *Resolve all*, and the Duplicate agent's suggestions with *Confirm same incident*.
- **Insights** (`#/officer/insights`): per-department open, overdue and at-risk counts against the
  department's past breach rate and median time, and chronic locations.

**Voice input:** the mic button in the citizen chat uses the browser's Web Speech API (Marathi,
Hindi or English). The browser does the recognition, not this app. Chrome and Edge send the audio to
their own online speech service, with no download. Firefox runs it on the device after a one-time
download of about 785 MB, which Firefox itself offers; its language coverage may be narrower, so check
Marathi there first. The text can be edited before sending, and our server only ever receives text.

The officer view sends `X-Role: officer`. That is a placeholder until authentication is added.
