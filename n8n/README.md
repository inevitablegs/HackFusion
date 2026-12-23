# Optional: n8n as the mock department

By default the API sends department webhooks to its own built-in receiver
(`/api/mock-departments/webhook/{id}`), and nothing else needs to run. This folder is for showing the
same flow in n8n's visual editor instead. It runs locally in Docker, so it costs nothing, but the
image is about 1 GB.

`department-workflow.json` is one workflow that serves all 16 departments:

```
Department webhook ─▶ Open department ticket ─▶ Reply to HackFusion ─▶ Work orders only ─▶ Field work (2 min) ─▶ Report work done
 POST /webhook/        (ticket ID, and what      (the API stores the    (escalations and      (Wait node)            (disabled by default)
 hackfusion-departments  the department will do)   reply on the order)    notices end here)
```

The API sends three kinds of payload, and the workflow handles each one:

| `kind` | Sent when | What the workflow does |
|---|---|---|
| `WORK_ORDER` | a case is routed or transferred (by the Action agent or an officer) | opens a ticket; optionally reports the work done after 2 minutes |
| `ESCALATION` | a CRITICAL case is routed, the SLA agent predicts a breach, or a citizen disputes a fix | opens a ticket for the department supervisor |
| `RESOLUTION_NOTICE` | an officer resolves or closes a case, or the citizen confirms the fix | closes the department ticket |

Payloads never carry citizen details. `webhook_id` (`MOCK-WEBHOOK-Dxxx`) says which department the
payload is for.

## Run it

1. Start n8n: `docker compose --profile n8n up -d n8n`. The editor is at http://127.0.0.1:5678; the
   first visit asks you to create a local owner account.
2. Import the workflow, either from the editor (**Workflows → Import from file**, then choose
   `n8n/department-workflow.json`) or with the CLI:
   `docker exec hackfusion-n8n n8n import:workflow --input=/import/department-workflow.json`
3. Open the workflow and **activate** (publish) it. Production webhooks only listen while the
   workflow is active.
4. Point the API at it. In `.env`, set the line below, then restart the API:
   ```
   WEBHOOK_BASE_URL=http://127.0.0.1:5678/webhook/hackfusion-departments?dept={webhook_id}
   ```
   `{webhook_id}` is filled in with each department's ID. The workflow reads the ID from the payload,
   so one webhook serves every department.
5. Route a case in the officer console. In n8n, **Executions** shows the run. In the case's
   *Work orders* list, the order shows as *sent*.

If n8n is down when a case is routed, the work order shows *send failed*. Press **Retry**, or wait
for the next SLA scan, which retries each failed send once.

## Optional: let n8n report the work done

The last node, **Report work done**, calls `POST /api/work-orders/{id}/complete` back on the API. For
a routine case this moves it to *Resolved* and asks the citizen to confirm. Human-only (sensitive)
cases stay with an officer, because the API refuses that step for them.

The node is **disabled** in the file, so cases don't resolve during a demo unless you choose it. To
turn it on:

1. Pick a long random value and put it in `.env` as `DEPARTMENT_CALLBACK_KEY=...`. Both the API and
   docker compose read this file. Restart the API, and recreate n8n:
   `docker compose --profile n8n up -d --force-recreate n8n`.
2. In n8n, enable the **Report work done** node and save.
3. The node calls the API at `HACKFUSION_API_URL` (default `http://host.docker.internal:8010`).
   By default the API listens on `127.0.0.1` only, which a container cannot reach. For this step, start
   uvicorn with `--host 0.0.0.0`. That exposes the API to your local network, so stop it after the
   demo.

This file was written by hand from n8n's documented node formats. It has not been run against a
live n8n instance here. If an import shows a node error, open that node, re-select the field the
error names, and save. The test `backend/tests/test_workflow.py::test_n8n_workflow_file_is_consistent`
checks the file's structure: the webhook path, the reply node, the node links, and that the
callback is disabled.
