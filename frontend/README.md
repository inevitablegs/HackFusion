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
  correct the taluka/locality and optionally add a name and phone. After submitting, the page shows
  the grievance ID, the reply in the citizen's language, and what the agents did. *Track*
  (`#/track/GRV-…`) shows status, messages and history; a resolved case can be confirmed or disputed.
- **Officer** (`#/officer`, `#/officer/GRV-…`): queue sorted by priority and SLA, filters for policy
  decision and status. The detail panel shows the agent summary (always labelled as an AI suggestion
  with its confidence), every policy rule that fired, the safety-scan matches, similar past cases,
  a suggested duplicate, citizen details (unmasked for officers), work orders, messages and the full
  audit log (blocked attempts in red). Actions: approve & route, transfer, create a work order,
  simulate the department's completion callback, resolve and close as an officer.

The officer view sends `X-Role: officer`. That is a placeholder until authentication is added.
