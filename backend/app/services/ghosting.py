"""Regola anti-ghosting dei 30 giorni. Responsabile: Andrea.

Un recruiter viene SOSPESO quando ha almeno un esito (feedback) in ritardo da piu' di GHOSTING_DAYS giorni:
- per i colloqui dal vivo il conto parte dalla data del colloquio dal vivo;
- per le candidature delle versioni precedenti (colloquio AI concluso) dall'ultimo aggiornamento.

Da sospeso non puo' usare il sito (annunci, graduatorie, nuovi candidati): puo' solo inviare gli esiti in ritardo.
Appena non ha piu' esiti in ritardo viene SBLOCCATO IN AUTOMATICO.
Le candidature non vengono mai cancellate o fatte scadere da questa regola.

Lo stato viene ricalcolato ogni volta che serve (pubblicazione, /auth/me, invio di un esito, scheduler),
quindi non dipende da quando gira lo scheduler.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Application, ApplicationStatus, JobPosting, Role, User
from . import audit, clock, email

AWAITING_OUTCOME = {ApplicationStatus.live_interview, ApplicationStatus.interview_done, ApplicationStatus.revealed}


def _aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def waiting_since(app: Application) -> datetime:
    """Da quando il candidato aspetta l'esito del recruiter."""
    if app.status == ApplicationStatus.live_interview and app.live_interview_at:
        return _aware(app.live_interview_at)
    return _aware(app.updated_at)


def overdue_applications(db: Session, recruiter_id) -> list[Application]:
    """Candidature del recruiter che aspettano l'esito da piu' di GHOSTING_DAYS giorni."""
    limit = clock.now(db) - timedelta(days=get_settings().ghosting_days)
    apps = db.scalars(
        select(Application)
        .join(JobPosting, Application.job_id == JobPosting.id)
        .where(JobPosting.recruiter_id == recruiter_id, Application.status.in_(AWAITING_OUTCOME))
    ).all()
    return sorted((a for a in apps if a.outcome is None and waiting_since(a) < limit), key=waiting_since)


def refresh(db: Session, user: User) -> str | None:
    """Aggiorna la sospensione del recruiter. Ritorna "blocked", "unblocked" o None se non cambia nulla."""
    if user.role != Role.recruiter:
        return None
    overdue = overdue_applications(db, user.id)
    days = get_settings().ghosting_days
    if overdue:
        user.blocked_reason = (f"{len(overdue)} esiti in ritardo da piu' di {days} giorni: "
                               "invia gli esiti ai candidati per riattivare l'account")
        if user.blocked_at is None:
            user.blocked_at = clock.now(db)
            audit.log(db, None, "recruiter_suspended", "user", user.id, {"overdue": [str(a.id) for a in overdue]})
            email.send(db, user.id, "account_suspended", "Account FairCV sospeso",
                       f"Il tuo account e' sospeso: {user.blocked_reason}.")
            return "blocked"
        return None
    if user.blocked_at is not None:
        user.blocked_at = None
        user.blocked_reason = None
        audit.log(db, None, "recruiter_unsuspended", "user", user.id)
        email.send(db, user.id, "account_reactivated", "Account FairCV riattivato",
                   "Hai inviato tutti gli esiti in ritardo: il tuo account e' di nuovo attivo.")
        return "unblocked"
    return None
