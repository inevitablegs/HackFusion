import { useEffect, useState } from "react";
import { api, type Health } from "./api";
import Citizen from "./citizen/Citizen";
import Officer from "./officer/Officer";

type View = "citizen" | "officer";

const viewFromHash = (): View => (location.hash.startsWith("#/officer") ? "officer" : "citizen");

export default function App() {
  const [view, setView] = useState<View>(viewFromHash);
  const [health, setHealth] = useState<Health | null>(null);
  const [apiDown, setApiDown] = useState(false);

  useEffect(() => {
    const onHash = () => setView(viewFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api.health().then(setHealth, () => setApiDown(true));
  }, []);

  // Larger text for readers who need it; remembered in this browser.
  const [large, setLarge] = useState(() => localStorage.getItem("hf.largeText") === "1");
  useEffect(() => {
    document.documentElement.classList.toggle("large-text", large);
    localStorage.setItem("hf.largeText", large ? "1" : "0");
  }, [large]);
  // The officer console is in English; the citizen page sets its own language.
  useEffect(() => { if (view === "officer") document.documentElement.lang = "en"; }, [view]);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden>⚖</span>
          <div>
            <strong>Grievance Redressal</strong>
            <span className="muted"> · Nanded district · synthetic demo</span>
          </div>
        </div>
        <nav className="tabs" aria-label="View">
          <a href="#/" className={view === "citizen" ? "active" : ""}>Citizen</a>
          <a href="#/officer" className={view === "officer" ? "active" : ""}>Officer</a>
        </nav>
        <div className="status-pills">
          <button className={`pill text-size ${large ? "active" : ""}`} onClick={() => setLarge((v) => !v)}
                  aria-pressed={large} title="Larger text">A<span aria-hidden>+</span><span className="sr-only"> larger text</span></button>
          {apiDown && <span className="pill pill-bad">API offline: start uvicorn on :8010</span>}
          {health && (
            <>
              <span className={`pill ${health.llm_providers.length ? "pill-ok" : "pill-warn"}`}
                    title={health.llm_providers.join(", ") || "No LLM key: intake uses similar past cases and every case goes to an officer"}>
                AI: {health.llm_providers.length ? health.llm_providers[0] : "off (fallback)"}
              </span>
              <span className={`pill ${health.embeddings.enabled ? "pill-ok" : "pill-warn"}`}>
                Case memory: {health.embeddings.enabled ? "on" : "off"}
              </span>
              <span className="pill">Threshold {health.confidence_threshold}</span>
            </>
          )}
        </div>
      </header>
      <main>{view === "citizen" ? <Citizen /> : <Officer />}</main>
      <footer className="footer muted">
        All data is synthetic (HackFusion 4.0 dataset). Departments and contacts are placeholders; nothing is sent to real offices.
      </footer>
    </div>
  );
}
