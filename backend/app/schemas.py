"""Contratto API tra backend e frontend (Pydantic).

Questi modelli generano anche la documentazione OpenAPI su http://localhost:8000/docs.
Il frontend rispecchia gli stessi tipi in frontend/src/api/types.ts: se cambiate qualcosa
qui, aggiornate anche quel file e docs/API.md.
"""
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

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


# ---------- Annunci ----------
class JobIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str
    requirements: list[str] = []
    nice_to_have: list[str] = []
    location: str | None = None
    contract_type: str | None = None
    top_m: int = Field(5, ge=1, le=50)
    screening_threshold: int = Field(60, ge=0, le=100)
    closes_at: datetime | None = None


class JobUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    requirements: list[str] | None = None
    nice_to_have: list[str] | None = None
    location: str | None = None
    contract_type: str | None = None
    top_m: int | None = Field(None, ge=1, le=50)
    screening_threshold: int | None = Field(None, ge=0, le=100)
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


class SurveyIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    perceived_fairness: int = Field(ge=1, le=5)
    comment: str | None = Field(None, max_length=2000)


# ---------- Colloquio ----------
class InterviewMessageOut(ORM):
    sender: MessageSender
    content: str
    created_at: datetime


class InterviewOut(ORM):
    status: InterviewStatus
    max_questions: int
    messages: list[InterviewMessageOut]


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
    interview_transcript: list[InterviewMessageOut]


class RevealIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


class RevealOut(BaseModel):
    application_id: uuid.UUID
    full_name: str
    email: EmailStr
    revealed_at: datetime


class OutcomeIn(BaseModel):
    decision: OutcomeDecision
    feedback_text: str = Field(min_length=10)


# ---------- Sistema / demo ----------
class ClockOut(BaseModel):
    now: datetime
    offset_days: float


class ClockAdvanceIn(BaseModel):
    days: int = Field(ge=1, le=365)


class SchedulerReport(BaseModel):
    suspended_jobs: list[uuid.UUID]
    expired_applications: list[uuid.UUID]
    notifications_sent: int


class NotificationOut(ORM):
    id: uuid.UUID
    user_id: uuid.UUID
    kind: str
    subject: str
    body: str
    sent_at: datetime


TokenOut.model_rebuild()
