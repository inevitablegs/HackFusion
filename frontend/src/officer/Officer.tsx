import { useCallback, useEffect, useState } from "react";
import {
  api, ApiError, fmtTime, pct, session, type Alert, type AuditLog, type Department, type Grievance, type Notification,
  type TraceStep, type WorkOrder,
} from "../api";
import {
  AiTag, AlertBadge, DecisionBadge, ErrorNote, Notifications, PriorityBadge, RiskBadge, Section, SentimentBadge,
  SlaLine, StatusBadge, Timeline,
} from "../components";
import { AlertsView, IncidentsView, InsightsView } from "./Supervision";

type Tab = "queue" | "alerts" | "incidents" | "insights";

const PRIO = ["CRITICAL", "HIGH", "MEDIUM", "LOW"];
const byUrgency = (a: Grievance, b: Grievance) =>
  PRIO.indexOf(a.priority) - PRIO.indexOf(b.priority) ||
  (b.priority_score ?? 0) - (a.priority_score ?? 0) ||
  a.sla.hours_remaining - b.sla.hours_remaining;

const TABS: Tab[] = ["queue", "alerts", "incidents", "insights"];
// Deep links: #/officer/alerts, #/officer/incidents, #/officer/insights open a tab;
// #/officer/GRV-2026-00001 opens a case in the queue.
const hashPart = () => location.hash.split("/")[2] || "";
const tabFromHash = (): Tab => (TABS.includes(hashPart() as Tab) ? (hashPart() as Tab) : "queue");

/** The officer console needs a signed-in officer; citizens never see this screen's data. */
export default function Officer() {
  const [user, setUser] = useState<string | null>(session.user);
  useEffect(() => {
    const out = () => setUser(null);
    window.addEventListener("hf-signed-out", out);
    return () => window.removeEventListener("hf-signed-out", out);
  }, []);
  if (!user || !session.token()) return <SignIn onSignedIn={setUser} />;
  return <Console user={user} />;
}

function SignIn({ onSignedIn }: { onSignedIn: (user: string) => void }) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState(false);
  useEffect(() => { api.health().then((h) => setDemo((h.officer_sign_in ?? "").startsWith("demo")), () => undefined); }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api.login(name.trim(), password);
      session.set(r.token, r.username);
      onSignedIn(r.username);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card signin">
      <h2>Officer sign-in</h2>
      <p className="muted small">The officer console shows citizen details and AI reasoning, so it needs an officer account.</p>
      <form onSubmit={submit}>
        <label>Name<input value={name} onChange={(e) => setName(e.target.value)} autoComplete="username" required autoFocus /></label>
        <label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required /></label>
        <ErrorNote error={error} />
        <button className="btn" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
      {demo && (
        <p className="muted small">Demo setup: <code>officer</code> / <code>officer-demo</code>. Set <code>OFFICER_ACCOUNTS</code> before sharing this app.</p>
      )}
    </div>
  );
}

function Console({ user }: { user: string }) {
  const [tab, setTabState] = useState<Tab>(tabFromHash);
  const setTab = (t: Tab) => {
    setTabState(t);
    if (t !== "queue" || TABS.includes(hashPart() as Tab)) history.replaceState(null, "", t === "queue" ? "#/officer" : `#/officer/${t}`);
  };
  const [openAlerts, setOpenAlerts] = useState<Alert[]>([]);
  const [queueKey, setQueueKey] = useState(0);
  const [scanInfo, setScanInfo] = useState<string | null>(null);

  const loadAlerts = useCallback(() => { api.alerts({ status: "OPEN" }).then(setOpenAlerts, () => undefined); }, []);
  useEffect(() => { loadAlerts(); }, [loadAlerts, queueKey]);

  const openCase = (gid: string) => {
    history.replaceState(null, "", `#/officer/${gid}`);
    setTabState("queue");
    setQueueKey((k) => k + 1);
  };

  async function scan(hours: number) {
    try {
      const r = await api.scan(hours);
      const retried = r.retried?.length ? ` Retried ${r.retried.length} failed webhook(s).` : "";
      setScanInfo(`${r.simulated ? `Simulated +${hours} h: ` : ""}checked ${r.checked} open cases, ${r.raised.length} new alert(s).${retried}`);
      setQueueKey((k) => k + 1);
    } catch (e) {
      setScanInfo(e instanceof ApiError ? e.message : "Scan failed");
    }
  }

  return (
    <div>
      <div className="subnav">
        {TABS.map((t) => (
          <button key={t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>
            {t === "queue" ? "Queue" : t === "alerts" ? `Alerts${openAlerts.length ? ` (${openAlerts.length})` : ""}` : t === "incidents" ? "Incidents" : "Insights"}
          </button>
        ))}
        <span className="subnav-tools">
          <span className="muted small">Predictive SLA check:</span>
          <button className="btn-ghost" onClick={() => scan(0)} title="Run the SLA / predictive agent now">Run now</button>
          <button className="btn-ghost" onClick={() => scan(48)} title="Demo: evaluate as if 48 hours had passed (alerts are marked simulated)">Simulate +48 h</button>
          <span className="muted small signed-in">{user}</span>
          <button className="btn-ghost" onClick={() => session.clear()}>Sign out</button>
        </span>
      </div>
      {scanInfo && <div className="info">{scanInfo}</div>}
      {tab === "queue" && <Queue key={queueKey} alerts={openAlerts} onChanged={loadAlerts} />}
      {tab === "alerts" && <AlertsView onOpen={openCase} onChanged={loadAlerts} />}
      {tab === "incidents" && <IncidentsView onOpen={openCase} />}
      {tab === "insights" && <InsightsView />}
    </div>
  );
}

function Queue({ alerts, onChanged: onAlertsChanged }: { alerts: Alert[]; onChanged: () => void }) {
  const [items, setItems] = useState<Grievance[]>([]);
  const [decision, setDecision] = useState("");
  const [status, setStatus] = useState("open");
  // Deep link: #/officer/GRV-2026-00001 opens that case.
  const [selected, setSelectedState] = useState<string | null>(() => (TABS.includes(hashPart() as Tab) ? null : hashPart() || null));
  const setSelected = (gid: string) => {
    setSelectedState(gid);
    history.replaceState(null, "", `#/officer/${gid}`);
  };
  const [error, setError] = useState<string | null>(null);
  const [departments, setDepartments] = useState<Department[]>([]);

  const refresh = useCallback(async () => {
    try {
      const params: Record<string, string> = {};
      if (decision) params.policy_decision = decision;
      if (status && status !== "open") params.status = status;
      const res = await api.queue(params);
      const list = status === "open" ? res.items.filter((g) => g.status !== "Closed") : res.items;
      setItems(list.sort(byUrgency));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load the queue.");
    }
  }, [decision, status]);

  useEffect(() => { refresh(); }, [refresh]);
  const changed = () => { refresh(); onAlertsChanged(); };
  const alertsFor = (gid: string) => alerts.filter((a) => a.grievance_id === gid);
  useEffect(() => { api.departments().then(setDepartments, () => undefined); }, []);

  const review = items.filter((g) => g.policy_decision === "HUMAN_REVIEW" && g.status === "Submitted").length;

  return (
    <div className="officer">
      <div className="card queue">
        <div className="card-head">
          <h2>Queue</h2>
          <button className="btn-ghost" onClick={refresh}>Refresh</button>
        </div>
        <div className="row gap filters">
          <label>
            Decision
            <select value={decision} onChange={(e) => setDecision(e.target.value)}>
              <option value="">All</option>
              <option value="HUMAN_REVIEW">Human review</option>
              <option value="AUTO_ALLOWED">Automated</option>
            </select>
          </label>
          <label>
            Status
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="open">Open</option>
              {["Submitted", "In Progress", "Resolved", "Reopened", "Closed"].map((s) => <option key={s}>{s}</option>)}
            </select>
          </label>
          <span className="muted small">{items.length} cases · {review} waiting for review</span>
        </div>
        <ErrorNote error={error} />
        <ul className="queue-list">
          {items.map((g) => (
            <li key={g.id}>
              <button className={`queue-item ${selected === g.id ? "selected" : ""}`} onClick={() => setSelected(g.id)}>
                <div className="row between">
                  <strong>{g.id}</strong>
                  <PriorityBadge priority={g.priority} score={g.priority_score} />
                </div>
                <div className="small">{g.subcategory}</div>
                <div className="row between small">
                  <span className="muted">{g.taluka ?? "–"} · {g.department_id}</span>
                  <SlaLine sla={g.sla} status={g.status} />
                </div>
                <div className="row gap">
                  <StatusBadge status={g.status} />
                  <DecisionBadge decision={g.policy_decision} />
                  {g.sensitive && <span className="badge sensitive">🔒 sensitive</span>}
                  {g.incident_group_id && <span className="badge">{g.incident_group_id}</span>}
                </div>
                <div className="row gap">
                  {!["Resolved", "Closed"].includes(g.status) && <RiskBadge risk={g.breach_risk} />}
                  <SentimentBadge sentiment={g.sentiment} />
                  {alertsFor(g.id).map((a) => <AlertBadge key={a.id} kind={a.kind} />)}
                </div>
              </button>
            </li>
          ))}
          {!items.length && !error && <li className="muted empty">No grievances. File one from the Citizen tab.</li>}
        </ul>
      </div>
      {selected ? (
        <Detail id={selected} departments={departments} onChanged={changed} key={selected} />
      ) : (
        <div className="card placeholder muted">Select a grievance to see the agents' evidence and act on it.</div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- detail

const WO_KIND: Record<string, string> = {
  WORK_ORDER: "Work order", ESCALATION: "Escalation", RESOLUTION_NOTICE: "Resolution notice",
};
const WO_STATUS: Record<string, string> = {
  DISPATCHED: "sent", DISPATCH_FAILED: "send failed", LOGGED_ONLY: "logged (no webhook URL set)", COMPLETED: "done",
};

function Detail({ id, departments, onChanged }: { id: string; departments: Department[]; onChanged: () => void }) {
  const [g, setG] = useState<Grievance | null>(null);
  const [wos, setWos] = useState<WorkOrder[]>([]);
  const [notes, setNotes] = useState<Notification[]>([]);
  const [audit, setAudit] = useState<AuditLog[]>([]);
  const [caseAlerts, setCaseAlerts] = useState<Alert[]>([]);
  const [trace, setTrace] = useState<{ url: string | null; steps: TraceStep[] }>({ url: null, steps: [] });
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dept, setDept] = useState("");
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    const [gr, w, n, a, al, t] = await Promise.all([
      api.grievance(id), api.workOrders(id), api.notifications(id), api.audit(id),
      api.alerts({ grievance_id: id, status: "" }), api.trace(id),
    ]);
    setG(gr);
    setWos(w);
    setNotes(n);
    setAudit(a);
    setCaseAlerts(al);
    setTrace({ url: t.trace_url, steps: t.steps });
    setDept((d) => d || gr.department_id);
  }, [id]);

  useEffect(() => { load().catch((e) => setError(e instanceof ApiError ? e.message : "Could not load.")); }, [load]);

  async function act(label: string, fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const r = await fn();
      if (r && typeof r === "object" && "outcome" in r) setInfo(String((r as { outcome: string }).outcome));
      else setInfo(`${label}: done`);
      await load();
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? `${label}: ${e.message}` : `${label} failed`);
      await load().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  if (!g) return <div className="card"><ErrorNote error={error} />{!error && <p className="muted">Loading…</p>}</div>;
  const d = g.ai_details;
  const open = g.status !== "Closed" && g.status !== "Resolved";
  const needsReview = g.policy_decision === "HUMAN_REVIEW" && (g.status === "Submitted" || g.status === "Reopened");
  // Work the department can report done (resolution notices are not work).
  const activeWo = wos.find((w) => w.kind !== "RESOLUTION_NOTICE" && w.status !== "COMPLETED");
  const hasWork = wos.some((w) => w.kind !== "RESOLUTION_NOTICE");

  return (
    <div className="card detail">
      <div className="detail-head">
        <div>
          <h2>{g.id}</h2>
          <div>{g.category} / {g.subcategory}</div>
          <div className="muted small">
            {[g.locality, g.taluka].filter(Boolean).join(", ")} · filed {fmtTime(g.submitted_at)} · language {g.language}
          </div>
        </div>
        <div className="col-end">
          <div className="row gap">
            <StatusBadge status={g.status} />
            <PriorityBadge priority={g.priority} score={g.priority_score} />
          </div>
          <SlaLine sla={g.sla} status={g.status} />
          <div className="row gap">
            {!["Resolved", "Closed"].includes(g.status) && <RiskBadge risk={g.breach_risk} />}
            <SentimentBadge sentiment={g.sentiment} />
            {g.urgency && <span className="badge">urgency: {g.urgency}</span>}
          </div>
        </div>
      </div>

      <ErrorNote error={error} />
      {caseAlerts.map((a) => (
        <div key={a.id} className={`alert-line alert-${a.kind.toLowerCase()}`}>
          <AlertBadge kind={a.kind} /> {a.message}
          {a.simulated && <span className="muted small"> · simulated time</span>}
          {a.status === "OPEN" ? (
            <button className="btn-ghost small-btn" disabled={busy} onClick={() => act("Acknowledge", () => api.ackAlert(a.id))}>Acknowledge</button>
          ) : (
            <span className="muted small">
              {a.status === "ACKNOWLEDGED" ? ` · acknowledged by ${a.acknowledged_by ?? "officer"}` : " · closed with the case"}
            </span>
          )}
        </div>
      ))}
      {info && <div className="info">{info}</div>}

      {/* ------------------------------------------------ officer actions */}
      <div className="action-bar">
        {needsReview && (
          <button className="btn" disabled={busy}
                  title="Routes the case; the department's work order is sent automatically"
                  onClick={() => act("Approve & route", () =>
                    api.officerAssign(g.id, dept, "Officer reviewed the AI suggestion and approved routing."))}>
            Approve &amp; route to {departments.find((x) => x.department_id === dept)?.department_name ?? dept}
          </button>
        )}
        {open && (
          <span className="row gap">
            <select value={dept} onChange={(e) => setDept(e.target.value)} aria-label="Department">
              {departments.map((x) => <option key={x.department_id} value={x.department_id}>{x.department_id} · {x.department_name}</option>)}
            </select>
            {dept !== g.department_id && (
              <button className="btn-ghost" disabled={busy} onClick={() => act("Transfer", () => api.officerAssign(g.id, dept, "Transferred by officer."))}>
                Transfer
              </button>
            )}
          </span>
        )}
        {g.status === "In Progress" && !hasWork && (
          <button className="btn-ghost" disabled={busy} onClick={() => act("Work order", () => api.officerWorkOrder(g.id, "WORK_ORDER"))}>
            Create work order
          </button>
        )}
        {activeWo && open && (
          <button className="btn-ghost" disabled={busy}
                  onClick={() => act("Department callback", () => api.completeWorkOrder(activeWo.id, note || "Work completed by field team."))}
                  title="Simulates the department's webhook reporting the work done">
            Simulate dept. completion ({activeWo.id})
          </button>
        )}
      </div>
      {(g.status === "In Progress" || g.status === "Resolved") && (
        <div className="row gap action-bar">
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Resolution note (shown to the citizen)" />
          {g.status === "In Progress" && (
            <button className="btn" disabled={busy || !note.trim()} onClick={() => act("Resolve", () => api.officerStatus(g.id, "Resolved", note))}>
              Resolve as officer
            </button>
          )}
          {g.status === "Resolved" && (
            <button className="btn-ghost" disabled={busy} onClick={() => act("Close", () => api.officerStatus(g.id, "Closed", note || "Closed by officer."))}>
              Close
            </button>
          )}
        </div>
      )}

      {/* ------------------------------------------------ evidence */}
      <Section title="Agent summary" aside={<AiTag confidence={g.ai_confidence} />}>
        <p>{g.ai_summary ?? "No agent summary (filed directly through the API)."}</p>
        {g.description_en && <p className="muted"><strong>English summary:</strong> {g.description_en}</p>}
        <blockquote className="original">{g.original_text}</blockquote>
      </Section>

      <Section title="Policy gate" aside={<DecisionBadge decision={g.policy_decision} />}>
        <div className="chips">
          {(g.policy_rule ?? "").split(" | ").filter(Boolean).map((r) => (
            <span key={r} className={`chip ${/sensitive|identity|signal|fallback|low_agreement|request_human|confidence/.test(r) ? "chip-warn" : ""}`}>{r}</span>
          ))}
        </div>
        {d?.review_reason && <p className="muted">Action agent asked for review: {d.review_reason}</p>}
        {d?.confidence && <p className="small muted">Confidence: {d.confidence.method}</p>}
        {d?.safety_scan && Object.keys(d.safety_scan).length > 0 && (
          <p className="small">
            Safety scan found:{" "}
            {Object.entries(d.safety_scan).map(([k, v]) => <span key={k} className="chip chip-warn">{k}: {v.join(", ")}</span>)}
          </p>
        )}
        {d?.intake && <p className="small muted">Intake: {d.intake.model} ({d.intake.source}) · {d.intake.reasoning}</p>}
      </Section>

      {d?.duplicate_candidate && (
        <Section title="Possible duplicate">
          <div className="row gap">
            <span>
              Looks like <strong>{d.duplicate_candidate.grievance_id}</strong>
              {d.duplicate_candidate.similarity != null && <> (similarity {pct(d.duplicate_candidate.similarity)})</>}
              <span className="muted"> · {d.duplicate_candidate.method}</span>
            </span>
            {g.incident_group_id ? (
              <span className="badge">Linked: {g.incident_group_id}</span>
            ) : (
              <button className="btn-ghost" disabled={busy}
                      onClick={() => act("Link incident", () => api.linkIncident(g.id, d.duplicate_candidate!.grievance_id))}>
                Confirm same incident
              </button>
            )}
          </div>
        </Section>
      )}

      {d?.retrieval && (
        <Section title="Similar past cases" aside={<span className="muted small">agreement {pct(d.retrieval.agreement)}</span>}>
          <table className="table">
            <thead><tr><th>Case</th><th>Category</th><th>Similarity</th><th>Took</th><th>Resolution</th></tr></thead>
            <tbody>
              {d.retrieval.cases.map((c) => (
                <tr key={c.grievance_id} className={c.category_id === g.category_id ? "" : "row-dim"}>
                  <td title={c.complaint_text}>{c.grievance_id}</td>
                  <td>{c.category_id} <span className="muted small">{c.subcategory}</span></td>
                  <td>{c.similarity.toFixed(3)}</td>
                  <td>{c.resolution_days != null ? `${c.resolution_days}d / SLA ${c.sla_days}d` : c.status}</td>
                  <td className="small">{c.resolution_text}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}

      <div className="grid-2 tight">
        <Section title="Citizen">
          {g.citizen ? (
            <dl className="kv">
              <dt>Name</dt><dd>{g.citizen.name ?? "–"}</dd>
              <dt>Phone</dt><dd>{g.citizen.phone ?? "–"}</dd>
              {g.identity_hiding && <><dt>Note</dt><dd className="muted">Identity hidden in every non-officer view</dd></>}
            </dl>
          ) : <p className="muted">Anonymous</p>}
        </Section>
        <Section title="Work orders">
          {wos.length ? (
            <ul className="notes">
              {wos.map((w) => (
                <li key={w.id}>
                  <strong>{w.id}</strong> <span className={`badge wo-${w.kind.toLowerCase()}`}>{WO_KIND[w.kind] ?? w.kind}</span>{" "}
                  <span className={`muted small ${w.status === "DISPATCH_FAILED" ? "wo-failed" : ""}`}>
                    {WO_STATUS[w.status] ?? w.status}{w.attempts > 1 ? ` (${w.attempts} attempts)` : ""} · {w.webhook_id}
                    {w.dispatch_response ? ` · ${w.dispatch_response}` : ""}
                  </span>
                  {w.status === "DISPATCH_FAILED" && (
                    <button className="btn-ghost small-btn" disabled={busy}
                            onClick={() => act("Retry webhook", () => api.retryWorkOrder(w.id))}>Retry</button>
                  )}
                  {typeof w.payload.instructions === "string" && <div className="small">{w.payload.instructions}</div>}
                </li>
              ))}
            </ul>
          ) : <p className="muted">None</p>}
        </Section>
      </div>

      <div className="grid-2 tight">
        <Section title="Status history"><Timeline events={g.events} /></Section>
        <Section title="Messages to citizen"><Notifications items={notes} /></Section>
      </div>

      <Section title="Agent trace" aside={trace.url
        ? <a href={trace.url} target="_blank" rel="noreferrer">Open Langfuse trace ↗</a>
        : <span className="muted small">Langfuse off: local trace from the audit log</span>}>
        <ol className="trace">
          {trace.steps.map((s, i) => (
            <li key={i} className={s.outcome === "BLOCKED" ? "trace-blocked" : ""}>
              <span className="trace-agent">{s.agent ?? s.actor.toLowerCase()}</span>
              <span className="trace-action">{s.action}</span>
              {s.confidence != null && <span className="muted small"> · conf {s.confidence.toFixed(2)}</span>}
              {s.model && <span className="muted small"> · {s.model}</span>}
              {s.policy_rule && <div className="chip-line"><span className="chip chip-warn">{s.policy_rule}</span></div>}
              {s.summary && <div className="small">{s.summary}</div>}
            </li>
          ))}
        </ol>
      </Section>

      <Section title={`Audit log (${audit.length})`}>
        <table className="table audit">
          <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Model</th><th>Conf.</th><th>Reasoning</th></tr></thead>
          <tbody>
            {[...audit].reverse().map((a) => (
              <tr key={a.id} className={a.outcome === "BLOCKED" ? "row-blocked" : ""}>
                <td className="small">{fmtTime(a.timestamp)}</td>
                <td><span className={`actor actor-${a.actor.toLowerCase()}`}>{a.actor}</span>{a.agent_name && <div className="muted small">{a.agent_name}</div>}</td>
                <td>{a.action}{a.outcome === "BLOCKED" && <div className="blocked">BLOCKED · {a.policy_rule}</div>}</td>
                <td className="small">{a.model ?? "–"}</td>
                <td>{a.confidence != null ? a.confidence.toFixed(2) : "–"}</td>
                <td className="small">{a.reasoning}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>
    </div>
  );
}
