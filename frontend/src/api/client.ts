import type {
  AnonymousApplicationDetail, Application, BlockedRecruiter, Clock, Interview, Job, JobIn, Notification, Overdue, Ranking,
  SchedulerReport, TokenOut, User,
} from "./types";

const API = "/api/v1";
export const INTERVIEW_KEY = "faircv_interview"; // colloquio aperto, per ritrovarlo dopo il ricaricamento della pagina
export const SUSPENDED_EVENT = "faircv:suspended"; // il backend ha risposto che il recruiter e' sospeso

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

export function getToken(): string | null {
  return localStorage.getItem("faircv_token");
}
export function setSession(t: TokenOut | null) {
  if (t) {
    localStorage.setItem("faircv_token", t.access_token);
    localStorage.setItem("faircv_user", JSON.stringify(t.user));
  } else {
    localStorage.removeItem("faircv_token");
    localStorage.removeItem("faircv_user");
    localStorage.removeItem(INTERVIEW_KEY);
  }
}
export function getUser(): User | null {
  const u = localStorage.getItem("faircv_user");
  return u ? (JSON.parse(u) as User) : null;
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const res = await fetch(API + path, { ...init, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : `Errore ${res.status}`;
    if (res.status === 403 && detail.startsWith("Account sospeso")) window.dispatchEvent(new Event(SUSPENDED_EVENT));
    throw new ApiError(detail, res.status);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const api = {
  register: (email: string, password: string, full_name: string, role: "candidate" | "recruiter") =>
    req<TokenOut>("/auth/register", { method: "POST", body: JSON.stringify({ email, password, full_name, role }) }),
  me: () => req<User>("/auth/me"),
  login: (email: string, password: string) =>
    req<TokenOut>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),

  jobs: () => req<Job[]>("/jobs"),
  job: (id: string) => req<Job>(`/jobs/${id}`),
  createJob: (body: JobIn) => req<Job>("/jobs", { method: "POST", body: JSON.stringify(body) }),

  apply: (jobId: string, cv: File) => {
    const fd = new FormData();
    fd.append("cv", cv);
    fd.append("ai_consent", "true");
    return req<Application>(`/jobs/${jobId}/applications`, { method: "POST", body: fd });
  },
  myApplications: () => req<Application[]>("/me/applications"),
  interview: (appId: string) => req<Interview>(`/applications/${appId}/interview`),
  retry: (appId: string) => req<Application>(`/applications/${appId}/retry`, { method: "POST" }),

  recruiterJobs: () => req<Job[]>("/recruiter/jobs"),
  overdue: () => req<Overdue[]>("/recruiter/overdue"),
  ranking: (jobId: string) => req<Ranking>(`/recruiter/jobs/${jobId}/ranking`),
  anonymousDetail: (appId: string) => req<AnonymousApplicationDetail>(`/recruiter/applications/${appId}`),
  // CV originale (PDF): disponibile solo da 1 ora prima del colloquio dal vivo
  downloadCv: async (appId: string) => {
    const res = await fetch(`${API}/recruiter/applications/${appId}/cv`, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? `Errore ${res.status}`);
    window.open(URL.createObjectURL(await res.blob()), "_blank");
  },
  outcome: (appId: string, decision: "hired" | "not_selected", feedback_text: string | null) =>
    req<void>(`/recruiter/applications/${appId}/outcome`, { method: "POST", body: JSON.stringify({ decision, feedback_text }) }),

  clock: () => req<Clock>("/system/clock"),
  advanceClock: (days: number) => req<Clock>("/system/clock/advance", { method: "POST", body: JSON.stringify({ days }) }),
  runScheduler: () => req<SchedulerReport>("/system/scheduler/run", { method: "POST" }),
  outbox: () => req<Notification[]>("/system/outbox"),
  blockedRecruiters: () => req<BlockedRecruiter[]>("/system/blocked-recruiters"),
};

export function interviewSocket(appId: string): WebSocket {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return new WebSocket(`${proto}://${location.host}${API}/ws/interview/${appId}?token=${getToken()}`);
}
