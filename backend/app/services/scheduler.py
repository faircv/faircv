"""Regola anti-ghosting dei 30 giorni e scadenza degli annunci. Responsabile: Andrea.

- Annuncio aperto oltre la data di scadenza scelta dal recruiter -> chiuso.
- Annuncio aperto senza attivita' del recruiter da GHOSTING_DAYS giorni -> sospeso,
  i candidati in attesa ricevono una notifica e l'ACCOUNT DEL RECRUITER VIENE BLOCCATO
  (non puo' pubblicare ne' modificare annunci finche' l'admin non lo sblocca).
- Candidatura che ha finito il colloquio ma non ha un esito da GHOSTING_DAYS giorni -> expired,
  il candidato riceve una notifica.

Gira in automatico ogni SCHEDULER_INTERVAL_SECONDS (default 1 ora, vedi main.py) e si puo'
lanciare a mano con POST /api/v1/system/scheduler/run (comodo per la demo con l'orologio simulato).
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Application, ApplicationStatus, JobPosting, JobStatus, User
from ..schemas import SchedulerReport
from . import audit, clock, email


def purge_personal_data(db: Session, app: Application) -> None:
    """Cancella il PDF originale (i dati identificativi) della candidatura."""
    if app.cv:
        app.cv.encrypted_pdf = None
        app.cv.purged_at = clock.now(db)
    app.data_purged_at = clock.now(db)

WAITING = {ApplicationStatus.interview_pending, ApplicationStatus.interview_in_progress,
           ApplicationStatus.interview_done, ApplicationStatus.live_interview, ApplicationStatus.revealed}


def _aware(dt):
    from datetime import UTC
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def run(db: Session) -> SchedulerReport:
    now = clock.now(db)
    limit = now - timedelta(days=get_settings().ghosting_days)
    suspended, expired, closed, blocked, sent = [], [], [], [], 0

    for job in db.scalars(select(JobPosting).where(JobPosting.status == JobStatus.open)):
        if job.closes_at and _aware(job.closes_at) <= now:
            job.status = JobStatus.closed  # scaduta la durata scelta dal recruiter
            closed.append(job.id)
            continue
        last = _aware(job.last_recruiter_activity_at or job.published_at or job.created_at)
        if last < limit:
            job.status = JobStatus.suspended
            suspended.append(job.id)
            recruiter = db.get(User, job.recruiter_id)
            if recruiter and recruiter.blocked_at is None:
                recruiter.blocked_at = now
                recruiter.blocked_reason = (f"nessuna risposta ai candidati di \"{job.title}\" da "
                                            f"{get_settings().ghosting_days} giorni (regola anti-ghosting)")
                blocked.append(recruiter.id)
                audit.log(db, None, "recruiter_blocked", "user", recruiter.id, {"job_id": str(job.id)})
                email.send(db, recruiter.id, "account_blocked", "Account FairCV bloccato",
                           f"Il tuo account e' stato bloccato: {recruiter.blocked_reason}.")
                sent += 1
            for app in job.applications:
                if app.status in WAITING:
                    email.send(db, app.candidate_id, "job_suspended", f"Annuncio sospeso: {job.title}",
                               "Il recruiter non ha aggiornato la selezione da 30 giorni: l'annuncio e' stato sospeso.")
                    sent += 1

    for app in db.scalars(select(Application).where(Application.status.in_(
            [ApplicationStatus.interview_done, ApplicationStatus.live_interview, ApplicationStatus.revealed]))):
        if _aware(app.updated_at) < limit and app.outcome is None:
            app.status = ApplicationStatus.expired
            purge_personal_data(db, app)
            expired.append(app.id)
            email.send(db, app.candidate_id, "application_expired", f"Candidatura scaduta: {app.job.title}",
                       "Non hai ricevuto un esito entro 30 giorni: la candidatura e' chiusa e i tuoi dati verranno cancellati.")
            sent += 1

    db.commit()
    return SchedulerReport(closed_jobs=closed, blocked_recruiters=blocked, suspended_jobs=suspended,
                           expired_applications=expired, notifications_sent=sent)
