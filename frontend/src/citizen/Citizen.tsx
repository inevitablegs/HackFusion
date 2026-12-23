import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, TALUKAS, type ChatOut, type ConfirmOut, type Grievance, type Notification } from "../api";
import { AiTag, DecisionBadge, ErrorNote, Notifications, Section, SlaLine, StatusBadge, Timeline } from "../components";
import { STRINGS, UI_LANGS, useUiLang, type UiLang } from "./i18n";
import { canSpeak, speak, ttsSupported, voicesReady } from "./speak";
import { listen, VOICE_LANGS, voiceSupported } from "./voice";

type T = (typeof STRINGS)["en"];
const VOICE_FOR: Record<UiLang, string> = { mr: "mr-IN", hi: "hi-IN", en: "en-IN" };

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
  const [lang, setLang, t] = useUiLang();
  return (
    <>
      <div className="lang-bar" role="group" aria-label={t.pageLang}>
        <span className="muted small">{t.pageLang}:</span>
        {UI_LANGS.map((l) => (
          <button key={l.code} className={`lang-btn ${l.code === lang ? "active" : ""}`} lang={l.code}
                  aria-pressed={l.code === lang} onClick={() => setLang(l.code)}>{l.label}</button>
        ))}
      </div>
      <div className="grid-2">
        <ChatPanel onFiled={onFiled} t={t} lang={lang} />
        <TrackPanel initialId={trackId} key={trackId} t={t} />
      </div>
    </>
  );
}

// ---------------------------------------------------------------- chat with the Intake agent

function ChatPanel({ onFiled, t, lang }: { onFiled: (id: string) => void; t: T; lang: UiLang }) {
  const [chat, setChat] = useState<ChatOut | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ConfirmOut | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const [voiceLang, setVoiceLang] = useState(VOICE_FOR[lang]);
  useEffect(() => setVoiceLang(VOICE_FOR[lang]), [lang]);
  const [speaking, setSpeaking] = useState<number | null>(null);
  const stopSpeakRef = useRef<(() => void) | null>(null);
  const [, setVoicesLoaded] = useState(0);
  useEffect(() => { voicesReady().then(() => setVoicesLoaded((n) => n + 1)); }, []);

  function toggleSpeak(i: number, content: string) {
    if (speaking === i) {
      stopSpeakRef.current?.();
      return;
    }
    stopSpeakRef.current?.();
    setSpeaking(i);
    stopSpeakRef.current = speak(content, chat?.language ?? lang, () => setSpeaking((cur) => (cur === i ? null : cur)));
  }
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
      setError(e instanceof ApiError ? e.message : t.apiDown);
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
        <h2>{t.fileTitle}</h2>
        {(chat || result) && <button className="btn-ghost" onClick={reset}>{t.newGrievance}</button>}
      </div>
      <p className="muted small">{t.fileHint}</p>

      <div className="messages" aria-live="polite">
        {!chat && !pending && (
          <div className="examples">
            <div className="muted small">{t.tryExample}</div>
            {EXAMPLES.map((ex) => (
              <button key={ex.lang} className="example" onClick={() => send(ex.text)} disabled={busy}>
                <span className="example-lang">{ex.lang}</span> {ex.text}
              </button>
            ))}
          </div>
        )}
        {chat?.messages.map((m, i) => {
          const sayable = m.role === "assistant" && ttsSupported() && canSpeak(chat.language ?? lang);
          return (
            <div key={i} className={`msg msg-${m.role}`} lang={m.role === "assistant" ? chat.language ?? undefined : undefined}>
              {m.content}
              {sayable && (
                <button type="button" className="say" onClick={() => toggleSpeak(i, m.content)}
                        aria-label={speaking === i ? t.stopListening : t.listen} title={speaking === i ? t.stopListening : t.listen}>
                  {speaking === i ? "■" : "🔊"}
                </button>
              )}
            </div>
          );
        })}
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
        <ConfirmCard chat={chat} t={t} onDone={(r) => { setResult(r); onFiled(r.grievance.id); }} />
      )}
      {result && <Filed result={result} t={t} />}

      {!result && (
        <form className="composer" onSubmit={onSubmit}>
          {voiceSupported() && (
            <div className="voice">
              <select value={voiceLang} onChange={(e) => setVoiceLang(e.target.value)} aria-label={t.voiceLang} disabled={listening}>
                {VOICE_LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
              </select>
              <button type="button" className={`mic ${listening ? "mic-on" : ""}`} onClick={toggleVoice}
                      aria-pressed={listening} disabled={busy}
                      title={t.micHelp}>
                {listening ? t.stop : t.speak}
              </button>
            </div>
          )}
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }}
            placeholder={chat ? t.reply : t.describe}
            aria-label={chat ? t.reply : t.describe}
            rows={2}
            maxLength={2000}
            disabled={busy}
          />
          <button className="btn" disabled={busy || listening || !text.trim()}>{t.send}</button>
        </form>
      )}
    </div>
  );
}

function ConfirmCard({ chat, onDone, t }: { chat: ChatOut; onDone: (r: ConfirmOut) => void; t: T }) {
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
      setError(e instanceof ApiError ? e.message : t.couldNotSubmit);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="confirm">
      <div className="confirm-head">
        <strong>{t.checkBefore}</strong>
        <AiTag confidence={d.confidence} label={d.source === "fallback" ? t.fromPastCases : t.aiSuggestion} />
      </div>
      <dl className="kv">
        <dt>{t.problem}</dt>
        <dd>{d.category} / {d.subcategory}</dd>
        {d.description_en && (<><dt>{t.summary}</dt><dd lang="en">{d.description_en}</dd></>)}
        <dt>{t.department}</dt>
        <dd>{d.department_name}</dd>
        <dt>{t.expectedTime}</dt>
        <dd>{d.sla_days != null ? t.days(d.sla_days) : "–"}</dd>
      </dl>
      {d.sensitive && (
        <div className="notice">
          {t.sensitiveNotice}
        </div>
      )}
      <div className="form-row">
        <label>
          {t.taluka}
          <select value={taluka} onChange={(e) => setTaluka(e.target.value)}>
            {TALUKAS.map((t) => <option key={t}>{t}</option>)}
          </select>
        </label>
        <label>
          {t.locality}
          <input value={locality} onChange={(e) => setLocality(e.target.value)} placeholder={t.optional} maxLength={200} />
        </label>
      </div>
      <div className="form-row">
        <label>
          {t.yourName} <span className="muted">({t.optional})</span>
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
        </label>
        <label>
          {t.phone} <span className="muted">({t.optional})</span>
          <input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" maxLength={15} />
        </label>
        <label>
          {t.email} <span className="muted">({t.optionalUpdates})</span>
          <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" maxLength={120} />
        </label>
      </div>
      <ErrorNote error={error} />
      <button className="btn btn-wide" onClick={confirm} disabled={busy}>
        {busy ? t.submitting : t.confirmSubmit}
      </button>
    </div>
  );
}

function Filed({ result, t }: { result: ConfirmOut; t: T }) {
  const g = result.grievance;
  return (
    <div className="filed">
      <div className="filed-id">
        <span className="muted small">{t.yourId}</span>
        <strong>{g.id}</strong>
      </div>
      <p>{result.reply}</p>
      <div className="row gap">
        <StatusBadge status={g.status} label={t.status[g.status]} />
        <DecisionBadge decision={g.policy_decision} />
        <SlaLine sla={g.sla} status={g.status} />
      </div>
      <details className="actions">
        <summary>{t.whatDone(result.actions.length)}</summary>
        <ul>
          {result.actions.map((a, i) => (
            <li key={i} className={a.ok ? "" : "action-failed"}>
              <span className={`by by-${a.by}`}>{a.by}</span> {t.tools[a.tool] ?? a.tool}
              {!a.ok && <span className="muted"> · {t.refused}</span>}
              <div className="muted small">{a.detail}</div>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

// ---------------------------------------------------------------- tracking

function TrackPanel({ initialId, t }: { initialId: string; t: T }) {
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
      setError(e instanceof ApiError ? e.message : t.couldNotLoad);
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
      setError(e instanceof ApiError ? e.message : t.actionFailed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card">
      <div className="card-head"><h2>{t.trackTitle}</h2></div>
      <form className="row gap" onSubmit={(e) => { e.preventDefault(); load(); }}>
        <input value={id} onChange={(e) => setId(e.target.value)} placeholder="GRV-2026-00001" aria-label={t.grievanceId} />
        <button className="btn">{t.track}</button>
        {g && <button type="button" className="btn-ghost" onClick={() => load()}>{t.refresh}</button>}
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
              <StatusBadge status={g.status} label={t.status[g.status]} />
              <SlaLine sla={g.sla} status={g.status} />
            </div>
          </div>

          {g.status === "Resolved" && (
            <div className="respond">
              <strong>{t.isFixed}</strong>
              {g.resolution_text && <p className="muted">{t.resolution}: {g.resolution_text}</p>}
              <div className="row gap">
                <button className="btn" disabled={busy} onClick={() => respond("Closed")}>{t.yesClose}</button>
                <input value={disputeNote} onChange={(e) => setDisputeNote(e.target.value)} placeholder={t.stillWrong} aria-label={t.stillWrong} />
                <button className="btn btn-danger" disabled={busy} onClick={() => respond("Reopened")}>{t.noDispute}</button>
              </div>
            </div>
          )}
          {g.status === "Closed" && (
            <div className="row gap">
              <span className="muted">{t.notFixedAfterAll}</span>
              <button className="btn-ghost" disabled={busy} onClick={() => respond("Reopened")}>{t.reopen}</button>
            </div>
          )}

          <Section title={t.messages}><Notifications items={notes} /></Section>
          <Section title={t.history}><Timeline events={g.events} /></Section>
        </>
      )}
    </div>
  );
}
