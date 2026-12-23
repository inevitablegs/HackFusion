// Typed client for the local mock API (proxied by Vite from /api to 127.0.0.1:8010).

export type Status = "Submitted" | "In Progress" | "Resolved" | "Closed" | "Reopened";

export interface Draft {
  description_en: string | null;
  category_id: string | null;
  category: string | null;
  subcategory: string | null;
  department_id: string | null;
  department_name: string | null;
  sla_days: number | null;
  sensitive: boolean | null;
  taluka: string | null;
  locality: string | null;
  urgency: string | null;
  sentiment: string | null;
  confidence: number | null;
  source: "llm" | "fallback" | null;
  model: string | null;
}

export interface ChatOut {
  session_id: string;
  state: "collecting" | "ready" | "submitted";
  language: string | null;
  reply: string;
  missing_fields: string[];
  draft: Draft | null;
  grievance_id: string | null;
  messages: { role: "citizen" | "assistant"; content: string; at: string }[];
}

export interface AgentAction {
  tool: string;
  by: "agent" | "fallback" | "policy";
  ok: boolean;
  detail: string;
}

export interface EventOut {
  from_status: string | null;
  to_status: string;
  actor: string;
  note: string | null;
  created_at: string;
}

export interface SimilarCase {
  grievance_id: string;
  category_id: string;
  subcategory?: string;
  taluka?: string;
  status?: string;
  similarity: number;
  resolution_days?: number | null;
  sla_days?: number;
  resolution_text?: string;
  complaint_text?: string;
}

export interface AiDetails {
  chat_session_id?: string;
  intake?: { model: string; source: string; llm_confidence: number; reasoning: string; attempts: string[] };
  confidence?: { final: number; method: string };
  safety_scan?: Record<string, string[]>;
  policy_flags?: string[];
  retrieval?: { agreement: number | null; cases: SimilarCase[]; precedents: Record<string, number | string | null> } | null;
  duplicate_candidate?: { grievance_id: string; similarity: number | null; method: string } | null;
  priority?: Record<string, unknown>;
  review_reason?: string;
  trace_url?: string | null;
}

export interface Grievance {
  id: string;
  status: Status;
  original_text: string;
  language: string;
  description_en: string | null;
  category_id: string;
  category: string;
  subcategory: string;
  department_id: string;
  department_name: string;
  assignee: string | null;
  taluka: string | null;
  locality: string | null;
  priority: string;
  priority_score: number | null;
  urgency: string | null;
  sentiment: string | null;
  ai_confidence: number | null;
  policy_decision: string | null;
  policy_rule: string | null;
  sensitive: boolean;
  identity_hiding: boolean;
  incident_group_id: string | null;
  submitted_at: string;
  resolved_at: string | null;
  closed_at: string | null;
  resolution_actor: string | null;
  resolution_text: string | null;
  reopen_count: number;
  sla: { sla_days: number; due_at: string; hours_remaining: number; breached: boolean };
  citizen: { id: string | null; name: string | null; phone: string | null; email: string | null; masked: boolean } | null;
  ai_summary: string | null;
  breach_risk: number | null;
  ai_details: AiDetails | null;
  events: EventOut[];
}

export interface ConfirmOut {
  session_id: string;
  reply: string;
  grievance: Grievance;
  actions: AgentAction[];
}

export interface WorkOrder {
  id: string;
  grievance_id: string;
  department_id: string;
  webhook_id: string;
  kind: "WORK_ORDER" | "ESCALATION" | "RESOLUTION_NOTICE" | string;
  payload: Record<string, unknown>;
  status: string;
  dispatch_response: string | null;
  attempts: number;
  last_attempt_at: string | null;
  created_at: string;
}

export interface Notification {
  id: number;
  grievance_id: string;
  language: string;
  message: string;
  actor: string;
  status: string;
  created_at: string;
}

export interface AuditLog {
  id: number;
  actor: string;
  model: string | null;
  confidence: number | null;
  timestamp: string;
  reasoning: string | null;
  agent_name: string | null;
  action: string;
  policy_rule: string | null;
  outcome: string;
}

export interface Department {
  department_id: string;
  department_name: string;
}

export interface Health {
  status: string;
  counts: Record<string, number>;
  embeddings: { enabled: boolean; model: string };
  llm_providers: string[];
  langfuse_tracing: boolean;
  webhooks: string;
  email: string;
  sla_scan_minutes: number;
  confidence_threshold: number;
  officer_sign_in?: string;
}

export interface Hotspots {
  source: "live" | "history";
  total: number;
  sensitive_excluded: boolean;
  note: string;
  talukas: { taluka: string; lat: number; lon: number; count: number; open: number;
             top: { category_id: string; subcategory: string; n: number }[] }[];
}

export interface CategoryRef {
  category_id: string;
  category: string;
  subcategory: string;
  sensitive: boolean;
}

export interface Alert {
  id: number;
  kind: "AT_RISK" | "BREACHED" | "RECURRENCE";
  grievance_id: string;
  department_id: string;
  risk: number | null;
  message: string;
  details: Record<string, unknown>;
  status: "OPEN" | "ACKNOWLEDGED" | "RESOLVED";
  escalation_work_order_id: string | null;
  simulated: boolean;
  created_at: string;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
}

export interface IncidentMember {
  id: string;
  status: Status;
  category_id: string;
  subcategory: string;
  taluka: string | null;
  locality: string | null;
  priority: string;
  submitted_at: string;
  sensitive: boolean;
}

export interface Incidents {
  groups: { incident_group_id: string; size: number; open: number; members: IncidentMember[] }[];
  suggestions: { grievance_id: string; candidate_id: string; similarity: number | null; method: string; subcategory: string; taluka: string | null }[];
}

export interface DeptInsight {
  department_id: string;
  department_name: string;
  open: number;
  overdue: number;
  at_risk: number;
  open_alerts: number;
  history_cases: number;
  history_breach_rate: number | null;
  history_median_days: number | null;
}

export interface Insights {
  departments: DeptInsight[];
  chronic_locations: { subcategory: string; taluka: string; locality: string; past_cases: number }[];
  note: string;
}

export interface TraceStep {
  at: string;
  actor: string;
  agent: string | null;
  action: string;
  target: string | null;
  model: string | null;
  confidence: number | null;
  policy_rule: string | null;
  outcome: string;
  summary: string | null;
}

export interface ScanResult {
  checked: number;
  raised: { kind: string; grievance_id: string; risk: number | null }[];
  retried?: { work_order_id: string; status: string; attempts: number }[];
  as_of: string;
  simulated: boolean;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d?.msg ?? JSON.stringify(d)).join("; ");
  if (detail && typeof detail === "object" && "error" in detail) {
    const d = detail as { error: string; policy_rule?: string };
    return d.policy_rule ? `${d.error} (rule: ${d.policy_rule})` : d.error;
  }
  return JSON.stringify(detail);
}

// Officer sign-in: the token lives in sessionStorage (gone when the tab closes) and is only sent
// from the officer console, so the citizen pages always get the public, masked view.
const TOKEN_KEY = "hf-officer-token";
export const session = {
  token: () => sessionStorage.getItem(TOKEN_KEY),
  user: () => sessionStorage.getItem(`${TOKEN_KEY}-user`),
  set: (token: string, user: string) => {
    sessionStorage.setItem(TOKEN_KEY, token);
    sessionStorage.setItem(`${TOKEN_KEY}-user`, user);
  },
  clear: () => {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(`${TOKEN_KEY}-user`);
    window.dispatchEvent(new Event("hf-signed-out"));
  },
};
const inOfficerConsole = () => location.hash.startsWith("#/officer");

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const token = session.token();
  if (token && inOfficerConsole()) headers["Authorization"] = `Bearer ${token}`;
  const r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && inOfficerConsole()) session.clear();
  if (!r.ok) throw new ApiError(r.status, detailText((data as { detail?: unknown }).detail ?? r.statusText));
  return data as T;
}

const OFFICER = { actor: "HUMAN_OFFICER", actor_ref: "OFF-DEMO" } as const;
const CITIZEN = { actor: "CITIZEN" } as const;

export const api = {
  health: () => call<Health>("GET", "/api/health"),
  departments: () => call<Department[]>("GET", "/api/departments"),

  chat: (message: string, session_id?: string) => call<ChatOut>("POST", "/api/chat", { message, session_id }),
  confirm: (id: string, body: { citizen?: Record<string, string>; taluka?: string; locality?: string }) =>
    call<ConfirmOut>("POST", `/api/chat/${id}/confirm`, body),

  login: (username: string, password: string) =>
    call<{ token: string; username: string; expires_at: number }>("POST", "/api/auth/login", { username, password }),
  grievance: (id: string) => call<Grievance>("GET", `/api/grievances/${id}`),
  queue: (params: Record<string, string>) =>
    call<{ total: number; items: Grievance[] }>(
      "GET", `/api/grievances?${new URLSearchParams({ limit: "200", ...params })}`),
  notifications: (id: string) => call<Notification[]>("GET", `/api/notifications?grievance_id=${id}`),
  workOrders: (id: string) => call<WorkOrder[]>("GET", `/api/work-orders?grievance_id=${id}`),
  audit: (id: string) => call<AuditLog[]>("GET", `/api/audit-logs?grievance_id=${id}`),

  citizenStatus: (id: string, status: Status, note?: string) =>
    call<Grievance>("PATCH", `/api/grievances/${id}/status`, { ...CITIZEN, status, note }),
  officerStatus: (id: string, status: Status, note?: string) =>
    call<Grievance>("PATCH", `/api/grievances/${id}/status`, { ...OFFICER, status, note }),
  officerAssign: (id: string, department_id: string, reasoning?: string) =>
    call<Grievance>("PATCH", `/api/grievances/${id}/assign`, { ...OFFICER, department_id, reasoning }),
  officerWorkOrder: (grievance_id: string, kind: "WORK_ORDER" | "ESCALATION", instructions?: string) =>
    call<WorkOrder>("POST", "/api/work-orders", { ...OFFICER, grievance_id, kind, instructions }),
  retryWorkOrder: (id: string) => call<WorkOrder>("POST", `/api/work-orders/${id}/retry`),
  completeWorkOrder: (id: string, note: string) =>
    call<{ outcome: string }>("POST", `/api/work-orders/${id}/complete`, { actor: "SYSTEM", note }),
  trace: (id: string) => call<{ grievance_id: string; trace_url: string | null; steps: TraceStep[] }>("GET", `/api/grievances/${id}/trace`),
  alerts: (params: Record<string, string> = {}) => call<Alert[]>("GET", `/api/alerts?${new URLSearchParams(params)}`),
  ackAlert: (id: number, note?: string) => call<Alert>("PATCH", `/api/alerts/${id}/ack`, { ...OFFICER, note }),
  scan: (hours_ahead = 0) => call<ScanResult>("POST", `/api/sla/scan?hours_ahead=${hours_ahead}`),
  insights: () => call<Insights>("GET", "/api/insights"),
  categories: () => call<CategoryRef[]>("GET", "/api/categories"),
  hotspots: (p: { source: string; category_id?: string; include_sensitive?: boolean }) =>
    call<Hotspots>("GET", `/api/hotspots?${new URLSearchParams({
      source: p.source, include_sensitive: String(!!p.include_sensitive), ...(p.category_id ? { category_id: p.category_id } : {}),
    })}`),
  incidents: () => call<Incidents>("GET", "/api/incidents"),
  resolveIncident: (group: string, note: string) =>
    call<{ members: { id: string; result: string }[] }>("POST", `/api/incidents/${group}/resolve`, { ...OFFICER, note }),
  linkIncident: (id: string, other_id: string) =>
    call<Grievance>("POST", `/api/grievances/${id}/link-incident`, { ...OFFICER, other_id }),
};

export const TALUKAS = [
  "Nanded", "Ardhapur", "Mudkhed", "Bhokar", "Biloli", "Degloor", "Kandhar", "Loha",
  "Naigaon", "Hadgaon", "Kinwat", "Mahur", "Dharmabad", "Umri", "Himayatnagar", "Mukhed",
];

export const fmtTime = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });

export const pct = (x: number | null | undefined) => (x == null ? "–" : `${Math.round(x * 100)}%`);
