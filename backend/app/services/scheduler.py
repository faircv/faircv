"""Regola anti-ghosting dei 30 giorni. Responsabile: Andrea.

- Annuncio aperto senza attivita' del recruiter da GHOSTING_DAYS giorni -> sospeso,
  i candidati in attesa ricevono una notifica.
- Candidatura che ha finito il colloquio ma non ha un esito da GHOSTING_DAYS giorni -> expired,
  il candidato riceve una notifica.

Gira in automatico ogni SCHEDULER_INTERVAL_SECONDS (default 1 ora, vedi main.py) e si puo'
lanciare a mano con POST /api/v1/system/scheduler/run (comodo per la demo con l'orologio simulato).
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Application, ApplicationStatus, JobPosting, JobStatus
from ..schemas import SchedulerReport
from . import clock, email


def purge_personal_data(db: Session, app: Application) -> None:
    """Cancella il PDF originale (i dati identificativi) della candidatura."""
    if app.cv:
        app.cv.encrypted_pdf = None
        app.cv.purged_at = clock.now(db)
    app.data_purged_at = clock.now(db)

WAITING = {ApplicationStatus.interview_pending, ApplicationStatus.interview_in_progress,
           ApplicationStatus.interview_done, ApplicationStatus.revealed}


def _aware(dt):
    from datetime import UTC
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def run(db: Session) -> SchedulerReport:
    now = clock.now(db)
    limit = now - timedelta(days=get_settings().ghosting_days)
    suspended, expired, sent = [], [], 0

    for job in db.scalars(select(JobPosting).where(JobPosting.status == JobStatus.open)):
        last = _aware(job.last_recruiter_activity_at or job.published_at or job.created_at)
        if last < limit:
            job.status = JobStatus.suspended
            suspended.append(job.id)
            for app in job.applications:
                if app.status in WAITING:
                    email.send(db, app.candidate_id, "job_suspended", f"Annuncio sospeso: {job.title}",
                               "Il recruiter non ha aggiornato la selezione da 30 giorni: l'annuncio e' stato sospeso.")
                    sent += 1

    for app in db.scalars(select(Application).where(Application.status.in_(
            [ApplicationStatus.interview_done, ApplicationStatus.revealed]))):
        if _aware(app.updated_at) < limit and app.outcome is None:
            app.status = ApplicationStatus.expired
            purge_personal_data(db, app)
            expired.append(app.id)
            email.send(db, app.candidate_id, "application_expired", f"Candidatura scaduta: {app.job.title}",
                       "Non hai ricevuto un esito entro 30 giorni: la candidatura e' chiusa e i tuoi dati verranno cancellati.")
            sent += 1

    db.commit()
    return SchedulerReport(suspended_jobs=suspended, expired_applications=expired, notifications_sent=sent)
