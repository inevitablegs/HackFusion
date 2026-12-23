// Hotspot map: grievance counts per taluka, drawn as circles on approximate taluka positions.
// Plain SVG, no map tiles or outside service. Taluka level only: never a village or a person.
import { useEffect, useMemo, useState } from "react";
import { api, ApiError, type Hotspots } from "../api";
import { ErrorNote } from "../components";

const W = 560;
const H = 470;
const PAD = 36;
// Bounds of Nanded district (a little wider than the 16 taluka towns).
const LAT = [18.45, 19.95];
const LON = [76.98, 78.38];
const COS = Math.cos(((LAT[0] + LAT[1]) / 2) * (Math.PI / 180));

function project(lat: number, lon: number): [number, number] {
  const spanX = (LON[1] - LON[0]) * COS;
  const spanY = LAT[1] - LAT[0];
  const scale = Math.min((W - 2 * PAD) / spanX, (H - 2 * PAD) / spanY);
  const offX = (W - spanX * scale) / 2;
  const offY = (H - spanY * scale) / 2;
  return [offX + (lon - LON[0]) * COS * scale, offY + (LAT[1] - lat) * scale];
}

const MAX_R = 19;
const MIN_R = 3;
// Label side for the crowded centre of the district (default: below the circle).
const LABEL_SIDE: Record<string, "left" | "right" | "above" | "below"> = {
  Nanded: "left", Ardhapur: "above", Mudkhed: "below", Bhokar: "right", Loha: "left", Kandhar: "left",
  Naigaon: "below", Umri: "right", Dharmabad: "right", Biloli: "right", Himayatnagar: "right",
};

function labelPos(name: string, x: number, y: number, r: number): { x: number; y: number; anchor: "start" | "middle" | "end" } {
  switch (LABEL_SIDE[name] ?? "below") {
    case "left": return { x: x - r - 4, y: y + 4, anchor: "end" };
    case "right": return { x: x + r + 4, y: y + 4, anchor: "start" };
    case "above": return { x, y: y - r - 5, anchor: "middle" };
    default: return { x, y: y + r + 12, anchor: "middle" };
  }
}

export function HotspotMap({ categories }: { categories: { id: string; label: string }[] }) {
  const [source, setSource] = useState<"live" | "history">("history");
  const [category, setCategory] = useState("");
  const [sensitive, setSensitive] = useState(false);
  const [data, setData] = useState<Hotspots | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [asTable, setAsTable] = useState(false);

  useEffect(() => {
    setError(null);
    api.hotspots({ source, category_id: category || undefined, include_sensitive: sensitive })
      .then(setData, (e) => setError(e instanceof ApiError ? e.message : "Could not load the map."));
  }, [source, category, sensitive]);

  const max = useMemo(() => Math.max(1, ...(data?.talukas.map((t) => t.count) ?? [1])), [data]);
  const radius = (n: number) => (n ? MIN_R + Math.sqrt(n / max) * (MAX_R - MIN_R) : 3);
  // Draw big circles first so small ones stay on top and hoverable.
  const ordered = useMemo(() => [...(data?.talukas ?? [])].sort((a, b) => b.count - a.count), [data]);
  const hovered = data?.talukas.find((t) => t.taluka === hover) ?? null;

  return (
    <div className="card hotspot-card">
      <div className="card-head">
        <h2>Hotspot map</h2>
        <button className="btn-ghost" onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}>
          {asTable ? "Show map" : "Show as table"}
        </button>
      </div>
      <div className="filters">
        <div className="seg" role="group" aria-label="Data">
          <button className={source === "history" ? "active" : ""} aria-pressed={source === "history"} onClick={() => setSource("history")}>Past 800 cases</button>
          <button className={source === "live" ? "active" : ""} aria-pressed={source === "live"} onClick={() => setSource("live")}>Live grievances</button>
        </div>
        <label className="small">
          Category{" "}
          <select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All (non-sensitive)</option>
            {categories.map((c) => <option key={c.id} value={c.id}>{c.id} · {c.label}</option>)}
          </select>
        </label>
        <label className="small check">
          <input type="checkbox" checked={sensitive} onChange={(e) => setSensitive(e.target.checked)} /> Include sensitive categories
        </label>
      </div>
      <ErrorNote error={error} />
      {data && !asTable && (
        <div className="map-wrap">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" className="hotspot-map"
               aria-label={`Grievances per taluka, ${data.total} in total. Use "Show as table" for the numbers.`}>
            <rect x="1" y="1" width={W - 2} height={H - 2} rx="10" className="map-frame" />
            <g className="map-north" transform={`translate(${W - 26}, 30)`} aria-hidden>
              <path d="M0 -12 L6 6 L0 2 L-6 6 Z" />
              <text y="20" textAnchor="middle">N</text>
            </g>
            {ordered.map((t) => {
              const [x, y] = project(t.lat, t.lon);
              const r = radius(t.count);
              const active = hover === t.taluka;
              return (
                <g key={t.taluka} onMouseEnter={() => setHover(t.taluka)} onMouseLeave={() => setHover(null)}
                   onFocus={() => setHover(t.taluka)} onBlur={() => setHover(null)} tabIndex={0}
                   aria-label={`${t.taluka}: ${t.count} grievances, ${t.open} open`} className="spot">
                  <circle cx={x} cy={y} r={Math.max(r, 12)} className="spot-hit" />
                  <circle cx={x} cy={y} r={r} className={`spot-dot ${t.count ? "" : "spot-zero"} ${active ? "spot-active" : ""}`} />
                  {(() => { const l = labelPos(t.taluka, x, y, r); return <text x={l.x} y={l.y} textAnchor={l.anchor} className="spot-label">{t.taluka}</text>; })()}
                  {t.count > 0 && r >= 12 && <text x={x} y={y + 4} textAnchor="middle" className="spot-count">{t.count}</text>}
                </g>
              );
            })}
          </svg>
          {hovered && (
            <div className="map-tip" role="status">
              <strong>{hovered.taluka}</strong>
              <div>{hovered.count} grievances · {hovered.open} open</div>
              {hovered.top.map((c) => <div key={c.category_id} className="small muted">{c.subcategory}: {c.n}</div>)}
            </div>
          )}
        </div>
      )}
      {data && asTable && (
        <table className="table">
          <thead><tr><th>Taluka</th><th>Grievances</th><th>Open</th><th>Most reported</th></tr></thead>
          <tbody>
            {[...data.talukas].sort((a, b) => b.count - a.count).map((t) => (
              <tr key={t.taluka}>
                <td>{t.taluka}</td><td>{t.count}</td><td>{t.open}</td>
                <td className="small">{t.top.map((c) => `${c.subcategory} (${c.n})`).join(", ") || "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="muted small">
        Circle area = number of grievances. {data?.note}
        {data?.sensitive_excluded && " Sensitive categories are left out: small counts in a small taluka can point to a person."}
      </p>
    </div>
  );
}
