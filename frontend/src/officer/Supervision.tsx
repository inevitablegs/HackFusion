import { useCallback, useEffect, useState } from "react";
import { api, ApiError, fmtTime, pct, type Alert, type IncidentMember, type Incidents, type Insights } from "../api";
import { AlertBadge, ErrorNote, PriorityBadge, StatusBadge } from "../components";
import { HotspotMap } from "./HotspotMap";

type OpenCase = (gid: string) => void;

const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

// ---------------------------------------------------------------- alerts (⑦ predictive SLA)

export function AlertsView({ onOpen, onChanged }: { onOpen: OpenCase; onChanged: () => void }) {
  const [items, setItems] = useState<Alert[]>([]);
  const [status, setStatus] = useState("OPEN");
  const [kind, setKind] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const params: Record<string, string> = { status };
    if (kind) params.kind = kind;
    api.alerts(params).then(setItems, (e) => setError(errText(e, "Could not load alerts.")));
  }, [status, kind]);
  useEffect(load, [load]);

  async function ack(a: Alert) {
    try {
      await api.ackAlert(a.id, "Acknowledged from the alerts panel.");
      load();
      onChanged();
    } catch (e) {
      setError(errText(e, "Acknowledge failed."));
    }
  }

  return (
    <div className="card">
      <div className="card-head">
        <h2>Proactive alerts</h2>
        <div className="row gap filters">
          <label>Status
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="OPEN">Open</option>
              <option value="ACKNOWLEDGED">Acknowledged</option>
              <option value="RESOLVED">Closed with case</option>
              <option value="">All</option>
            </select>
          </label>
          <label>Kind
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">All</option>
              <option value="AT_RISK">SLA at risk</option>
              <option value="BREACHED">SLA breached</option>
              <option value="RECURRENCE">Recurring problem</option>
            </select>
          </label>
        </div>
      </div>
      <p className="muted small">
        The SLA agent compares each open case with past cases of the same category that were still open at the same
        age, and escalates <em>before</em> the deadline. Risk figures are predictions from synthetic demo data.
      </p>
      <ErrorNote error={error} />
      {!items.length && <p className="muted empty">No alerts. Use “Run now” or “Simulate +48 h” above.</p>}
      <ul className="alert-list">
        {items.map((a) => (
          <li key={a.id} className={`alert-card alert-${a.kind.toLowerCase()}`}>
            <div className="row between">
              <span className="row gap">
                <AlertBadge kind={a.kind} />
                <button className="link" onClick={() => onOpen(a.grievance_id)}>{a.grievance_id}</button>
                <span className="muted small">{a.department_id} · {fmtTime(a.created_at)}</span>
                {a.simulated && <span className="badge">simulated time</span>}
              </span>
              {a.risk != null && <span className="muted small">risk {pct(a.risk)}</span>}
            </div>
            <div>{a.message}</div>
            <div className="row between small">
              <span className="muted">
                {a.escalation_work_order_id ? `Escalation ${a.escalation_work_order_id} sent to the department` : "No escalation (insight for supervisors)"}
              </span>
              {a.status === "OPEN"
                ? <button className="btn-ghost small-btn" onClick={() => ack(a)}>Acknowledge</button>
                : <span className="muted">Acknowledged by {a.acknowledged_by}</span>}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- incidents (④ duplicate groups)

function incidentSummary(members: IncidentMember[]): string {
  const count = (st: string[]) => members.filter((m) => st.includes(m.status)).length;
  const closed = count(["Closed"]);
  const resolved = count(["Resolved"]);
  const open = members.length - closed - resolved;
  const parts = [`${members.length} reports`];
  if (open) parts.push(`${open} open`);
  if (resolved) parts.push(`${resolved} awaiting citizen confirmation`);
  if (closed) parts.push(`${closed} closed`);
  return parts.join(" · ");
}

export function IncidentsView({ onOpen }: { onOpen: OpenCase }) {
  const [data, setData] = useState<Incidents | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  const load = useCallback(() => { api.incidents().then(setData, (e) => setError(errText(e, "Could not load incidents."))); }, []);
  useEffect(load, [load]);

  async function run(label: string, fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setInfo(`${label}: done`);
      load();
    } catch (e) {
      setError(errText(e, `${label} failed`));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid-2">
      <div className="card">
        <div className="card-head"><h2>Incident groups</h2></div>
        <p className="muted small">Officer-confirmed groups of reports about the same problem. Every report keeps its own ID and gets its own updates.</p>
        <ErrorNote error={error} />
        {info && <div className="info">{info}</div>}
        {data && !data.groups.length && <p className="muted empty">No confirmed incidents yet.</p>}
        {data?.groups.map((grp) => (
          <div key={grp.incident_group_id} className="incident">
            <div className="row between">
              <strong>{grp.incident_group_id}</strong>
              <span className="muted small">{incidentSummary(grp.members)}</span>
            </div>
            <table className="table">
              <tbody>
                {grp.members.map((m) => (
                  <tr key={m.id}>
                    <td><button className="link" onClick={() => onOpen(m.id)}>{m.id}</button></td>
                    <td className="small">{m.subcategory}</td>
                    <td className="small">{[m.locality, m.taluka].filter(Boolean).join(", ")}</td>
                    <td><PriorityBadge priority={m.priority} /></td>
                    <td><StatusBadge status={m.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {grp.members.some((m) => !["Resolved", "Closed"].includes(m.status)) && (
              <div className="row gap">
                <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Resolution note for every citizen in this incident" />
                <button className="btn" disabled={busy || !note.trim()}
                        onClick={() => run(`Resolve ${grp.incident_group_id}`, () => api.resolveIncident(grp.incident_group_id, note))}>
                  Resolve all
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="card">
        <div className="card-head"><h2>Suggested duplicates</h2></div>
        <p className="muted small">Found by the Duplicate agent (similar text, same taluka, last 7 days). Nothing is merged until an officer confirms.</p>
        {data && !data.suggestions.length && <p className="muted empty">No suggestions.</p>}
        <ul className="notes">
          {data?.suggestions.map((s) => (
            <li key={s.grievance_id}>
              <div className="row between">
                <span>
                  <button className="link" onClick={() => onOpen(s.grievance_id)}>{s.grievance_id}</button>
                  {" ≈ "}
                  <button className="link" onClick={() => onOpen(s.candidate_id)}>{s.candidate_id}</button>
                </span>
                <button className="btn-ghost small-btn" disabled={busy}
                        onClick={() => run("Link", () => api.linkIncident(s.grievance_id, s.candidate_id))}>
                  Confirm same incident
                </button>
              </div>
              <div className="muted small">
                {s.subcategory} · {s.taluka} · {s.similarity != null ? `similarity ${pct(s.similarity)}` : s.method}
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- insights (supervisor bottlenecks)

export function InsightsView() {
  const [data, setData] = useState<Insights | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cats, setCats] = useState<{ id: string; label: string }[]>([]);
  useEffect(() => { api.insights().then(setData, (e) => setError(errText(e, "Could not load insights."))); }, []);
  useEffect(() => {
    api.categories().then((cs) => setCats(cs.map((c) => ({ id: c.category_id, label: c.subcategory + (c.sensitive ? " (sensitive)" : "") }))), () => undefined);
  }, []);

  return (
    <>
    <HotspotMap categories={cats} />
    <div className="grid-2 insights">
      <div className="card">
        <div className="card-head"><h2>Department bottlenecks</h2></div>
        <p className="muted small">Live queue against each department's past record. {data?.note}</p>
        <ErrorNote error={error} />
        {data && (
          <table className="table">
            <thead>
              <tr><th>Department</th><th>Open</th><th>Overdue</th><th>At risk</th><th>Alerts</th><th>Past SLA breach rate</th><th>Past median</th></tr>
            </thead>
            <tbody>
              {data.departments.map((d) => (
                <tr key={d.department_id} className={d.open || d.open_alerts ? "" : "row-dim"}>
                  <td><strong>{d.department_id}</strong> <span className="small">{d.department_name}</span></td>
                  <td>{d.open}</td>
                  <td className={d.overdue ? "text-bad" : ""}>{d.overdue}</td>
                  <td className={d.at_risk ? "text-warn" : ""}>{d.at_risk}</td>
                  <td>{d.open_alerts}</td>
                  <td>
                    {d.history_breach_rate != null && (
                      <span className="bar-cell" title={`${d.history_cases} past cases`}>
                        <span className="bar" style={{ width: `${Math.round(d.history_breach_rate * 100)}%` }} />
                        <span className="bar-label">{pct(d.history_breach_rate)}</span>
                      </span>
                    )}
                  </td>
                  <td>{d.history_median_days != null ? `${d.history_median_days} d` : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div className="card">
        <div className="card-head"><h2>Chronic locations</h2></div>
        <p className="muted small">Places where the same problem was reported 3 or more times in the history: candidates for a lasting fix.</p>
        <table className="table">
          <thead><tr><th>Problem</th><th>Location</th><th>Past cases</th></tr></thead>
          <tbody>
            {data?.chronic_locations.map((c) => (
              <tr key={`${c.subcategory}|${c.taluka}|${c.locality}`}>
                <td className="small">{c.subcategory}</td>
                <td className="small">{c.locality}, {c.taluka}</td>
                <td>{c.past_cases}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
    </>
  );
}
