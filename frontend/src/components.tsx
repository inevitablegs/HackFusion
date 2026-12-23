import type { ReactNode } from "react";
import { fmtTime, pct, type EventOut, type Notification } from "./api";

export function StatusBadge({ status }: { status: string }) {
  const cls = status.toLowerCase().replace(/\s+/g, "-");
  return <span className={`badge status-${cls}`}>{status}</span>;
}

export function PriorityBadge({ priority, score }: { priority: string; score?: number | null }) {
  return (
    <span className={`badge prio-${priority.toLowerCase()}`}>
      {priority}
      {score != null && <span className="badge-sub"> {Math.round(score)}</span>}
    </span>
  );
}

export function DecisionBadge({ decision }: { decision: string | null }) {
  if (!decision) return null;
  const human = decision === "HUMAN_REVIEW";
  return (
    <span className={`badge ${human ? "decision-human" : "decision-auto"}`}>
      {human ? "👤 Human review" : "⚙ Automated"}
    </span>
  );
}

/** Every AI output is labelled as a suggestion with its confidence, never shown as fact. */
export function AiTag({ confidence, label = "AI suggestion" }: { confidence?: number | null; label?: string }) {
  return (
    <span className="ai-tag" title="Produced by an AI agent. An officer can change it.">
      🤖 {label}
      {confidence != null && <> · confidence {pct(confidence)}</>}
    </span>
  );
}

export function ErrorNote({ error }: { error: string | null }) {
  return error ? <div className="error" role="alert">{error}</div> : null;
}

export function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="section">
      <div className="section-head">
        <h3>{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  );
}

export function Timeline({ events }: { events: EventOut[] }) {
  if (!events.length) return <p className="muted">No events yet.</p>;
  return (
    <ol className="timeline">
      {events.map((e, i) => (
        <li key={i}>
          <div className="timeline-dot" />
          <div>
            <div>
              <StatusBadge status={e.to_status} /> <span className="muted">by {e.actor}</span>
            </div>
            {e.note && <div className="timeline-note">{e.note}</div>}
            <div className="muted small">{fmtTime(e.created_at)}</div>
          </div>
        </li>
      ))}
    </ol>
  );
}

export function Notifications({ items }: { items: Notification[] }) {
  if (!items.length) return <p className="muted">No messages yet.</p>;
  return (
    <ul className="notes">
      {items.map((n) => (
        <li key={n.id}>
          <div>{n.message}</div>
          <div className="muted small">
            {fmtTime(n.created_at)} · {n.language} · {n.actor}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function SlaLine({ sla }: { sla: { sla_days: number; due_at: string; hours_remaining: number; breached: boolean } }) {
  const h = sla.hours_remaining;
  const text = h >= 0 ? (h >= 48 ? `${Math.round(h / 24)} days left` : `${Math.round(h)} h left`) : `${Math.round(-h)} h overdue`;
  return (
    <span className={`sla ${sla.breached ? "sla-bad" : h < 24 ? "sla-warn" : ""}`}>
      SLA {sla.sla_days}d · {text}
    </span>
  );
}
