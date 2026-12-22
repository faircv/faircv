"""Schema del database FairCV (fonte unica: docs/schema.sql viene generato da qui).

Le tabelle seguono i casi d'uso della SRS:
- users                utenti con ruolo (candidato, recruiter, admin)
- job_postings         annunci; last_recruiter_activity_at serve alla regola dei 30 giorni
- applications         candidature, con pseudonimo e stato della pipeline multi-agente
- cv_documents         PDF cifrato + testo anonimizzato (il PDF si cancella per gli scartati)
- screening_results    output JSON validato dello Screener
- interview_sessions / interview_messages   chat con l'Interviewer
- outcomes             esito finale e feedback al candidato
- audit_logs           svelamento identita' e altre azioni sensibili
- notifications        e-mail simulate (casella d'uscita finta)
- system_clock         orologio simulato per mostrare la regola dei 30 giorni nel video
"""
import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _enum(cls: type[enum.Enum]) -> Enum:
    # Salvato come VARCHAR + CHECK: piu' semplice da far evolvere di un ENUM nativo di PostgreSQL.
    return Enum(cls, native_enum=False, length=32, values_callable=lambda e: [m.value for m in e])


class Role(str, enum.Enum):
    candidate = "candidate"
    recruiter = "recruiter"
    admin = "admin"


class JobStatus(str, enum.Enum):
    draft = "draft"
    open = "open"
    suspended = "suspended"  # sospeso dalla regola anti-ghosting dei 30 giorni
    closed = "closed"


class ApplicationStatus(str, enum.Enum):
    submitted = "submitted"
    anonymizing = "anonymizing"
    screening = "screening"
    rejected = "rejected"  # scartato dallo Screener: dati personali cancellati
    interview_pending = "interview_pending"
    interview_in_progress = "interview_in_progress"
    interview_done = "interview_done"  # (versioni precedenti) colloquio AI superato, decide il recruiter
    live_interview = "live_interview"  # colloquio AI superato: colloquio dal vivo fissato in automatico
    revealed = "revealed"  # (versioni precedenti) identita' svelata a mano dal recruiter
    hired = "hired"
    not_selected = "not_selected"  # scelto dal recruiter o scartato in automatico dopo il colloquio
    expired = "expired"  # nessun esito entro 30 giorni
    error = "error"


class ScreeningDecision(str, enum.Enum):
    pass_ = "pass"
    reject = "reject"


class InterviewStatus(str, enum.Enum):
    open = "open"
    completed = "completed"
    abandoned = "abandoned"


class MessageSender(str, enum.Enum):
    interviewer = "interviewer"
    candidate = "candidate"


class OutcomeDecision(str, enum.Enum):
    hired = "hired"
    not_selected = "not_selected"  # scelto dal recruiter o scartato in automatico dopo il colloquio


def _uuid() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _uuid()
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[Role] = mapped_column(_enum(Role))
    # Account recruiter bloccato dalla regola anti-ghosting (sbloccabile dall'admin)
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created()


class JobPosting(Base):
    __tablename__ = "job_postings"
    id: Mapped[uuid.UUID] = _uuid()
    recruiter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    requirements: Mapped[list[str]] = mapped_column(JSON, default=list)
    nice_to_have: Mapped[list[str]] = mapped_column(JSON, default=list)
    location: Mapped[str | None] = mapped_column(String(200))
    contract_type: Mapped[str | None] = mapped_column(String(50))
    top_m: Mapped[int] = mapped_column(Integer, default=5)
    # Punteggio minimo scelto dal recruiter: sotto questa soglia il candidato viene scartato in automatico,
    # sia dopo lo screening (punteggio dello Screener) sia dopo il colloquio AI (punteggio finale).
    screening_threshold: Mapped[int] = mapped_column(Integer, default=60)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus), default=JobStatus.open)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_recruiter_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()

    recruiter: Mapped[User] = relationship()
    applications: Mapped[list["Application"]] = relationship(back_populates="job")


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("job_id", "candidate_id", name="uq_application_job_candidate"),)
    id: Mapped[uuid.UUID] = _uuid()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job_postings.id"), index=True)
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    pseudonym: Mapped[str] = mapped_column(String(32))  # es. "Candidato #A7F3"
    status: Mapped[ApplicationStatus] = mapped_column(
        _enum(ApplicationStatus), default=ApplicationStatus.submitted
    )
    ai_consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # informativa AI accettata
    screening_score: Mapped[int | None] = mapped_column(Integer)
    interview_score: Mapped[int | None] = mapped_column(Integer)
    final_score: Mapped[int | None] = mapped_column(Integer)
    live_interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text)
    data_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    job: Mapped[JobPosting] = relationship(back_populates="applications")
    candidate: Mapped[User] = relationship()
    cv: Mapped["CvDocument | None"] = relationship(back_populates="application")
    screening: Mapped["ScreeningResult | None"] = relationship(back_populates="application")
    interview: Mapped["InterviewSession | None"] = relationship(back_populates="application")
    outcome: Mapped["Outcome | None"] = relationship(back_populates="application")


class CvDocument(Base):
    __tablename__ = "cv_documents"
    id: Mapped[uuid.UUID] = _uuid()
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"), unique=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    encrypted_pdf: Mapped[bytes | None] = mapped_column(LargeBinary)  # Fernet; NULL dopo la cancellazione
    anonymized_text: Mapped[str | None] = mapped_column(Text)
    anonymization_report: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = _created()
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    application: Mapped[Application] = relationship(back_populates="cv")


class ScreeningResult(Base):
    __tablename__ = "screening_results"
    id: Mapped[uuid.UUID] = _uuid()
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"), unique=True)
    score: Mapped[int] = mapped_column(Integer)
    decision: Mapped[ScreeningDecision] = mapped_column(_enum(ScreeningDecision))
    matched_requirements: Mapped[list[str]] = mapped_column(JSON, default=list)
    missing_requirements: Mapped[list[str]] = mapped_column(JSON, default=list)
    rationale: Mapped[str] = mapped_column(Text)
    candidate_feedback: Mapped[str] = mapped_column(Text)
    model_name: Mapped[str] = mapped_column(String(100))
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = _created()

    application: Mapped[Application] = relationship(back_populates="screening")


class InterviewSession(Base):
    __tablename__ = "interview_sessions"
    id: Mapped[uuid.UUID] = _uuid()
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"), unique=True)
    status: Mapped[InterviewStatus] = mapped_column(_enum(InterviewStatus), default=InterviewStatus.open)
    max_questions: Mapped[int] = mapped_column(Integer, default=5)
    evaluation: Mapped[dict | None] = mapped_column(JSON)
    score: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = _created()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    application: Mapped[Application] = relationship(back_populates="interview")
    messages: Mapped[list["InterviewMessage"]] = relationship(
        back_populates="session", order_by="InterviewMessage.created_at"
    )


class InterviewMessage(Base):
    __tablename__ = "interview_messages"
    id: Mapped[uuid.UUID] = _uuid()
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("interview_sessions.id"), index=True)
    sender: Mapped[MessageSender] = mapped_column(_enum(MessageSender))
    content: Mapped[str] = mapped_column(Text)
    # Solo domande: livello di difficolta' (1-5), secondi per rispondere e scadenza (ora reale, non simulata)
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Solo risposte: punteggio (visibile al recruiter) e commento dell'AI (visibile anche al candidato)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), server_default=func.now()
    )

    session: Mapped[InterviewSession] = relationship(back_populates="messages")


class Outcome(Base):
    __tablename__ = "outcomes"
    id: Mapped[uuid.UUID] = _uuid()
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"), unique=True)
    decision: Mapped[OutcomeDecision] = mapped_column(_enum(OutcomeDecision))
    feedback_text: Mapped[str | None] = mapped_column(Text, nullable=True)  # obbligatorio solo se negativo
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)  # NULL = automatico
    decided_at: Mapped[datetime] = _created()

    application: Mapped[Application] = relationship(back_populates="outcome")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = _uuid()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64), index=True)  # es. "identity_reveal"
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[uuid.UUID | None] = mapped_column()
    details: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = _created()


class Notification(Base):
    """E-mail simulata: invece di spedirla la salviamo qui e la mostriamo nella demo."""

    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = _uuid()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SystemClock(Base):
    """Una sola riga (id=1): scostamento dell'orologio simulato rispetto all'ora reale."""

    __tablename__ = "system_clock"
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    offset_seconds: Mapped[int] = mapped_column(Integer, default=0)
