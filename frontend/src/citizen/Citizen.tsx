import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, TALUKAS, type ChatOut, type ConfirmOut, type Grievance, type Notification } from "../api";
import { AiTag, DecisionBadge, ErrorNote, Notifications, Section, SlaLine, StatusBadge, Timeline } from "../components";
import { listen, VOICE_LANGS, voiceSupported } from "./voice";

const EXAMPLES = [
  { lang: "मराठी", text: "आमच्या गल्लीत पाण्याची पाईपलाईन फुटली आहे, तीन दिवसांपासून पाणी वाया जात आहे." },
  { lang: "हिंदी", text: "हमारे मोहल्ले की स्ट्रीट लाइट एक हफ्ते से बंद है, रात में बहुत अंधेरा रहता है।" },
  { lang: "English", text: "Garbage has not been collected on our street in Kinwat for a week." },
];

export default function Citizen() {
  // Deep link: #/track/GRV-2026-00001, otherwise the last grievance filed in this browser.
  const [trackId, setTrackId] = useState(
    () => (location.hash.startsWith("#/track/") ? location.hash.split("/")[2] : null) ?? localStorage.getItem("hf.lastGrievance") ?? "",
  );
  const onFiled = (id: string) => {
    localStorage.setItem("hf.lastGrievance", id);
    setTrackId(id);
  };
  return (
    <div className="grid-2">
      <ChatPanel onFiled={onFiled} />
      <TrackPanel initialId={trackId} key={trackId} />
    </div>
  );
}

// ---------------------------------------------------------------- chat with the Intake agent

function ChatPanel({ onFiled }: { onFiled: (id: string) => void }) {
  const [chat, setChat] = useState<ChatOut | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ConfirmOut | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const [voiceLang, setVoiceLang] = useState("mr-IN");
  const [listening, setListening] = useState(false);
  const stopRef = useRef<(() => void) | null>(null);
  const baseTextRef = useRef("");

  function toggleVoice() {
    if (listening) {
      stopRef.current?.();
      return;
    }
    setError(null);
    baseTextRef.current = text ? `${text.trim()} ` : "";
    setListening(true);
    stopRef.current = listen(
      voiceLang,
      (spoken) => setText(baseTextRef.current + spoken),
      (err) => {
        setListening(false);
        stopRef.current = null;
        if (err) setError(err);
      },
    );
  }

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [chat, pending, result]);

  async function send(message: string) {
    if (!message.trim() || busy) return;
    setBusy(true);
    setError(null);
    setPending(message);
    setText("");
    try {
      setChat(await api.chat(message.trim(), chat?.session_id));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not reach the API.");
      setText(message);
    } finally {
      setPending(null);
      setBusy(false);
    }
  }

  function reset() {
    setChat(null);
    setResult(null);
    setError(null);
    setText("");
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    send(text);
  };

  return (
    <div className="card chat-card">
      <div className="card-head">
        <h2>File a grievance</h2>
        {(chat || result) && <button className="btn-ghost" onClick={reset}>New grievance</button>}
      </div>
      <p className="muted small">Write or speak in Marathi, Hindi or English. The assistant asks for anything missing.</p>

      <div className="messages" aria-live="polite">
        {!chat && !pending && (
          <div className="examples">
            <div className="muted small">Try an example:</div>
            {EXAMPLES.map((ex) => (
              <button key={ex.lang} className="example" onClick={() => send(ex.text)} disabled={busy}>
                <span className="example-lang">{ex.lang}</span> {ex.text}
              </button>
            ))}
          </div>
        )}
        {chat?.messages.map((m, i) => (
          <div key={i} className={`msg msg-${m.role}`}>
            {m.content}
          </div>
        ))}
        {pending && (
          <>
            <div className="msg msg-citizen">{pending}</div>
            <div className="msg msg-assistant typing">…</div>
          </>
        )}
        <div ref={endRef} />
      </div>

      <ErrorNote error={error} />

      {chat?.state === "ready" && !result && (
        <ConfirmCard chat={chat} onDone={(r) => { setResult(r); onFiled(r.grievance.id); }} />
      )}
      {result && <Filed result={result} />}

      {!result && (
        <form className="composer" onSubmit={onSubmit}>
          {voiceSupported() && (
            <div className="voice">
              <select value={voiceLang} onChange={(e) => setVoiceLang(e.target.value)} aria-label="Voice language" disabled={listening}>
                {VOICE_LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
              </select>
              <button type="button" className={`mic ${listening ? "mic-on" : ""}`} onClick={toggleVoice}
                      aria-pressed={listening} disabled={busy}
                      title="Speak your complaint. Your browser turns it into text (Chrome/Edge use their online speech service; Firefox works on this device after a one-time download). You can edit the text before sending.">
                {listening ? "■ Stop" : "🎤 Speak"}
              </button>
            </div>
          )}
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }}
            placeholder={chat ? "Reply…" : "Describe the problem…"}
            rows={2}
            maxLength={2000}
            disabled={busy}
          />
          <button className="btn" disabled={busy || listening || !text.trim()}>Send</button>
        </form>
      )}
    </div>
  );
}

function ConfirmCard({ chat, onDone }: { chat: ChatOut; onDone: (r: ConfirmOut) => void }) {
  const d = chat.draft!;
  const [taluka, setTaluka] = useState(d.taluka ?? "");
  const [locality, setLocality] = useState(d.locality ?? "");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      const citizen: Record<string, string> = {};
      if (name.trim()) citizen.name = name.trim();
      if (phone.trim()) citizen.phone = phone.trim();
      if (email.trim()) citizen.email = email.trim();
      onDone(await api.confirm(chat.session_id, {
        taluka, locality, citizen: Object.keys(citizen).length ? citizen : undefined,
      }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not submit.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="confirm">
      <div className="confirm-head">
        <strong>Please check before submitting</strong>
        <AiTag confidence={d.confidence} label={d.source === "fallback" ? "Matched from past cases" : "AI suggestion"} />
      </div>
      <dl className="kv">
        <dt>Problem</dt>
        <dd>{d.category} / {d.subcategory}</dd>
        {d.description_en && (<><dt>Summary</dt><dd>{d.description_en}</dd></>)}
        <dt>Department</dt>
        <dd>{d.department_name}</dd>
        <dt>Expected time</dt>
        <dd>{d.sla_days} days</dd>
      </dl>
      {d.sensitive && (
        <div className="notice">
          🔒 This looks like a sensitive matter. An officer will handle it personally and your identity will be kept confidential.
        </div>
      )}
      <div className="form-row">
        <label>
          Taluka
          <select value={taluka} onChange={(e) => setTaluka(e.target.value)}>
            {TALUKAS.map((t) => <option key={t}>{t}</option>)}
          </select>
        </label>
        <label>
          Village / locality
          <input value={locality} onChange={(e) => setLocality(e.target.value)} placeholder="optional" maxLength={200} />
        </label>
      </div>
      <div className="form-row">
        <label>
          Your name <span className="muted">(optional)</span>
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
        </label>
        <label>
          Phone <span className="muted">(optional)</span>
          <input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" maxLength={15} />
        </label>
        <label>
          E-mail <span className="muted">(optional, for updates)</span>
          <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" maxLength={120} />
        </label>
      </div>
      <ErrorNote error={error} />
      <button className="btn btn-wide" onClick={confirm} disabled={busy}>
        {busy ? "Submitting… (agents are working)" : "Confirm and submit"}
      </button>
    </div>
  );
}

const TOOL_LABEL: Record<string, string> = {
  assign_department: "Assigned to department",
  create_work_order: "Work order sent",
  notify_citizen: "Citizen notified",
  request_human_review: "Sent to officer review",
};

function Filed({ result }: { result: ConfirmOut }) {
  const g = result.grievance;
  return (
    <div className="filed">
      <div className="filed-id">
        <span className="muted small">Your grievance ID</span>
        <strong>{g.id}</strong>
      </div>
      <p>{result.reply}</p>
      <div className="row gap">
        <StatusBadge status={g.status} />
        <DecisionBadge decision={g.policy_decision} />
        <SlaLine sla={g.sla} status={g.status} />
      </div>
      <details className="actions">
        <summary>What the system did ({result.actions.length} steps)</summary>
        <ul>
          {result.actions.map((a, i) => (
            <li key={i} className={a.ok ? "" : "action-failed"}>
              <span className={`by by-${a.by}`}>{a.by}</span> {TOOL_LABEL[a.tool] ?? a.tool}
              {!a.ok && <span className="muted"> · refused</span>}
              <div className="muted small">{a.detail}</div>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

// ---------------------------------------------------------------- tracking

function TrackPanel({ initialId }: { initialId: string }) {
  const [id, setId] = useState(initialId);
  const [g, setG] = useState<Grievance | null>(null);
  const [notes, setNotes] = useState<Notification[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [disputeNote, setDisputeNote] = useState("");

  async function load(gid = id) {
    if (!gid.trim()) return;
    setError(null);
    try {
      const [gr, ns] = await Promise.all([api.grievance(gid.trim()), api.notifications(gid.trim())]);
      setG(gr);
      setNotes(ns);
    } catch (e) {
      setG(null);
      setError(e instanceof ApiError ? e.message : "Could not load.");
    }
  }

  useEffect(() => { if (initialId) load(initialId); }, [initialId]); // eslint-disable-line react-hooks/exhaustive-deps

  async function respond(status: "Closed" | "Reopened") {
    if (!g) return;
    setBusy(true);
    try {
      await api.citizenStatus(g.id, status, status === "Reopened" ? disputeNote || "Problem not fixed." : "Confirmed fixed by citizen.");
      setDisputeNote("");
      await load(g.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Action failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card">
      <div className="card-head"><h2>Track a grievance</h2></div>
      <form className="row gap" onSubmit={(e) => { e.preventDefault(); load(); }}>
        <input value={id} onChange={(e) => setId(e.target.value)} placeholder="GRV-2026-00001" aria-label="Grievance ID" />
        <button className="btn">Track</button>
        {g && <button type="button" className="btn-ghost" onClick={() => load()}>Refresh</button>}
      </form>
      <ErrorNote error={error} />
      {g && (
        <>
          <div className="track-head">
            <div>
              <strong>{g.id}</strong>
              <div className="muted">{g.category} / {g.subcategory}</div>
              <div className="muted small">{[g.locality, g.taluka].filter(Boolean).join(", ")} · {g.department_name}</div>
            </div>
            <div className="col-end">
              <StatusBadge status={g.status} />
              <SlaLine sla={g.sla} status={g.status} />
            </div>
          </div>

          {g.status === "Resolved" && (
            <div className="respond">
              <strong>Is the problem fixed?</strong>
              {g.resolution_text && <p className="muted">Resolution: {g.resolution_text}</p>}
              <div className="row gap">
                <button className="btn" disabled={busy} onClick={() => respond("Closed")}>Yes, close it</button>
                <input value={disputeNote} onChange={(e) => setDisputeNote(e.target.value)} placeholder="What is still wrong?" />
                <button className="btn btn-danger" disabled={busy} onClick={() => respond("Reopened")}>No, dispute</button>
              </div>
            </div>
          )}
          {g.status === "Closed" && (
            <div className="row gap">
              <span className="muted">Not fixed after all?</span>
              <button className="btn-ghost" disabled={busy} onClick={() => respond("Reopened")}>Reopen</button>
            </div>
          )}

          <Section title="Messages to you"><Notifications items={notes} /></Section>
          <Section title="Status history"><Timeline events={g.events} /></Section>
        </>
      )}
    </div>
  );
}
