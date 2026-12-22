// Specchio di backend/app/schemas.py: se cambiate il contratto, aggiornate entrambi + docs/API.md.

export type Role = "candidate" | "recruiter" | "admin";
export type JobStatus = "draft" | "open" | "suspended" | "closed";
export type ApplicationStatus =
  | "submitted" | "anonymizing" | "screening" | "rejected"
  | "interview_pending" | "interview_in_progress" | "interview_done" | "live_interview"
  | "revealed" | "hired" | "not_selected" | "expired" | "error";

export interface User {
  id: string; email: string; full_name: string; role: Role;
  blocked_at?: string | null; blocked_reason?: string | null; // recruiter sospeso (esiti in ritardo > 30 giorni)
}
export interface TokenOut { access_token: string; token_type: "bearer"; user: User }

export interface JobIn {
  title: string; description: string; requirements: string[]; nice_to_have: string[];
  location?: string | null; contract_type?: string | null; top_m: number;
  screening_threshold: number; closes_at?: string | null;
  active_days?: number | null; // per quanti giorni l'annuncio resta attivo
}
export interface Job extends JobIn {
  id: string; status: JobStatus; published_at: string | null; created_at: string;
}

export interface Application {
  id: string; job_id: string; job_title: string; pseudonym: string;
  status: ApplicationStatus; created_at: string; updated_at: string; feedback: string | null;
  live_interview_at: string | null;
  interview_feedback: boolean; // c'e' un feedback del colloquio AI da leggere
}

export interface InterviewMessage {
  sender: "interviewer" | "candidate";
  content: string; // vuoto = nessuna risposta entro il tempo
  created_at: string;
  level: number | null; // domande: difficolta' 1-5
  feedback: string | null; // risposte: commento dell'AI
  score?: number | null; // risposte: solo per il recruiter
}
export interface CandidateEvaluation { candidate_feedback: string; strengths: string[]; weaknesses: string[] }
export interface Interview {
  status: "open" | "completed" | "abandoned"; max_questions: number; messages: InterviewMessage[];
  evaluation: CandidateEvaluation | null;
}

export interface RankingEntry {
  rank: number; application_id: string; pseudonym: string; status: ApplicationStatus;
  screening_score: number | null; interview_score: number | null; final_score: number | null;
  live_interview_at: string | null;
}
export interface Ranking { job_id: string; top_m: number; entries: RankingEntry[] }

export interface Screening {
  score: number; decision: "pass" | "reject"; matched_requirements: string[];
  missing_requirements: string[]; rationale: string;
}
export interface AnonymousApplicationDetail {
  application_id: string; pseudonym: string; status: ApplicationStatus; anonymized_cv: string | null;
  screening: Screening | null; interview_evaluation: Record<string, unknown> | null;
  interview_transcript: InterviewMessage[];
  live_interview_at: string | null;
  identity_visible_from: string | null; // 1 ora prima del colloquio dal vivo
  identity: RevealOut | null;
  can_decide: boolean;
}
export interface RevealOut { application_id: string; full_name: string; email: string; revealed_at: string }

// Messaggi WebSocket del colloquio
export type WsServerMsg =
  | { type: "history"; messages: InterviewMessage[]; total: number }
  | { type: "thinking"; final: boolean }
  | { type: "feedback"; content: string }
  | { type: "question"; id: string; content: string; number: number; total: number; label: string; seconds: number; seconds_left: number }
  | { type: "completed"; content: string; interview: Interview }
  | { type: "error"; detail: string; retry: boolean };
export type WsClientMsg = { type: "answer"; question_id: string; content: string };

export interface Clock { now: string; offset_days: number }
export interface SchedulerReport { closed_jobs: string[]; blocked_recruiters: string[]; unblocked_recruiters: string[] }
export interface Notification { id: string; user_id: string; kind: string; subject: string; body: string; sent_at: string }
export interface BlockedRecruiter { id: string; email: string; full_name: string; blocked_at: string; blocked_reason: string | null; overdue: number }
// Esito in ritardo da piu' di 30 giorni: finche' ce ne sono il recruiter e' sospeso
export interface Overdue { application_id: string; job_id: string; job_title: string; pseudonym: string; waiting_since: string; days_late: number }
