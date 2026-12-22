"""Contratto API tra backend e frontend (Pydantic).

Questi modelli generano anche la documentazione OpenAPI su http://localhost:8000/docs.
Il frontend rispecchia gli stessi tipi in frontend/src/api/types.ts: se cambiate qualcosa
qui, aggiornate anche quel file e docs/API.md.
"""
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from .models import (
    ApplicationStatus,
    InterviewStatus,
    JobStatus,
    MessageSender,
    OutcomeDecision,
    Role,
    ScreeningDecision,
)


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth ----------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str = Field(min_length=2, max_length=200)
    role: Role = Role.candidate  # "admin" non e' ammesso dalla registrazione pubblica


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserOut(ORM):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: Role
    blocked_at: datetime | None = None
    blocked_reason: str | None = None


# ---------- Annunci ----------
class JobIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str
    requirements: list[str] = []
    nice_to_have: list[str] = []
    location: str | None = None
    contract_type: str | None = None
    top_m: int = Field(5, ge=1, le=50)
    screening_threshold: int = Field(60, ge=0, le=100, description="Punteggio minimo: sotto, scarto automatico")
    active_days: int | None = Field(30, ge=1, le=365, description="Per quanti giorni l'annuncio resta attivo")
    closes_at: datetime | None = None  # calcolato da active_days


class JobUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    requirements: list[str] | None = None
    nice_to_have: list[str] | None = None
    location: str | None = None
    contract_type: str | None = None
    top_m: int | None = Field(None, ge=1, le=50)
    screening_threshold: int | None = Field(None, ge=0, le=100)
    active_days: int | None = Field(None, ge=1, le=365, description="Prolunga: attivo per N giorni da oggi")
    closes_at: datetime | None = None
    status: JobStatus | None = None


class JobOut(ORM):
    id: uuid.UUID
    title: str
    description: str
    requirements: list[str]
    nice_to_have: list[str]
    location: str | None
    contract_type: str | None
    top_m: int
    screening_threshold: int
    status: JobStatus
    published_at: datetime | None
    closes_at: datetime | None
    created_at: datetime


# ---------- Candidature (vista candidato) ----------
class ApplicationOut(ORM):
    id: uuid.UUID
    job_id: uuid.UUID
    job_title: str
    pseudonym: str
    status: ApplicationStatus
    created_at: datetime
    updated_at: datetime
    feedback: str | None = None  # feedback dello Screener o esito finale
    live_interview_at: datetime | None = None  # data del colloquio dal vivo, se fissato
    interview_feedback: bool = False  # True se c'e' un feedback del colloquio AI da leggere


# ---------- Colloquio ----------
class InterviewMessageOut(ORM):
    sender: MessageSender
    content: str  # vuoto = nessuna risposta entro il tempo
    created_at: datetime
    level: int | None = None  # domande: difficolta' 1-5
    feedback: str | None = None  # risposte: commento dell'AI


class InterviewOut(ORM):
    status: InterviewStatus
    max_questions: int
    messages: list[InterviewMessageOut]
    evaluation: "CandidateEvaluation | None" = None  # a colloquio concluso


class CandidateEvaluation(BaseModel):
    """Parte della valutazione mostrata al candidato: niente punteggi ne' note per il recruiter."""

    candidate_feedback: str = ""
    strengths: list[str] = []
    weaknesses: list[str] = []


class ScoredMessageOut(InterviewMessageOut):
    """Come InterviewMessageOut, con il punteggio della risposta (solo per il recruiter)."""

    score: int | None = None


# ---------- Vista recruiter (anonima) ----------
class ScreeningOut(ORM):
    score: int
    decision: ScreeningDecision
    matched_requirements: list[str]
    missing_requirements: list[str]
    rationale: str


class RankingEntry(BaseModel):
    rank: int
    application_id: uuid.UUID
    pseudonym: str
    status: ApplicationStatus
    screening_score: int | None
    interview_score: int | None
    final_score: int | None
    live_interview_at: datetime | None = None


class RankingOut(BaseModel):
    job_id: uuid.UUID
    top_m: int
    entries: list[RankingEntry]


class AnonymousApplicationDetail(BaseModel):
    application_id: uuid.UUID
    pseudonym: str
    status: ApplicationStatus
    anonymized_cv: str | None
    screening: ScreeningOut | None
    interview_evaluation: dict | None
    interview_transcript: list[ScoredMessageOut]
    live_interview_at: datetime | None = None
    identity_visible_from: datetime | None = None  # 1 ora prima del colloquio dal vivo
    identity: "RevealOut | None" = None  # nome ed e-mail, solo da identity_visible_from in poi
    can_decide: bool = False


class RevealOut(BaseModel):
    application_id: uuid.UUID
    full_name: str
    email: EmailStr
    revealed_at: datetime


class OutcomeIn(BaseModel):
    decision: OutcomeDecision
    feedback_text: str | None = Field(None, description="Obbligatorio solo se l'esito e' negativo")

    @model_validator(mode="after")
    def _feedback_if_negative(self):
        text = (self.feedback_text or "").strip()
        if self.decision == OutcomeDecision.not_selected and len(text) < 10:
            raise ValueError("Se l'esito e' negativo serve un feedback per il candidato (almeno 10 caratteri)")
        self.feedback_text = text or None
        return self


# ---------- Sistema / demo ----------
class ClockOut(BaseModel):
    now: datetime
    offset_days: float


class ClockAdvanceIn(BaseModel):
    days: int = Field(ge=1, le=365)


class SchedulerReport(BaseModel):
    closed_jobs: list[uuid.UUID] = []  # annunci chiusi perche' scaduta la durata
    blocked_recruiters: list[uuid.UUID] = []  # recruiter appena sospesi (esiti in ritardo > 30 giorni)
    unblocked_recruiters: list[uuid.UUID] = []  # recruiter riattivati (nessun esito in ritardo)


class OverdueOut(BaseModel):
    """Esito che il recruiter deve inviare: in ritardo da piu' di 30 giorni."""

    application_id: uuid.UUID
    job_id: uuid.UUID
    job_title: str
    pseudonym: str
    waiting_since: datetime
    days_late: int


class NotificationOut(ORM):
    id: uuid.UUID
    user_id: uuid.UUID
    kind: str
    subject: str
    body: str
    sent_at: datetime


TokenOut.model_rebuild()
InterviewOut.model_rebuild()
AnonymousApplicationDetail.model_rebuild()


class BlockedRecruiterOut(ORM):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    blocked_at: datetime
    blocked_reason: str | None
    overdue: int = 0
