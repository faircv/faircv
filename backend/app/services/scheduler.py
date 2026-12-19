"""Lavori periodici. Responsabile: Andrea.

- Annuncio aperto oltre la durata scelta dal recruiter -> chiuso.
- Regola anti-ghosting (vedi services/ghosting.py): recruiter con esiti in ritardo da piu' di 30 giorni
  -> sospeso; appena li invia tutti -> riattivato in automatico. Le candidature non vengono cancellate.

Gira in automatico ogni SCHEDULER_INTERVAL_SECONDS (default 1 ora, vedi main.py) e si puo'
lanciare a mano con POST /api/v1/system/scheduler/run (comodo per la demo con l'orologio simulato).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Application, JobPosting, JobStatus, Role, User
from ..schemas import SchedulerReport
from . import clock, ghosting
from .ghosting import _aware


def purge_personal_data(db: Session, app: Application) -> None:
    """Cancella il PDF originale (i dati identificativi) della candidatura (usata per gli scartati)."""
    if app.cv:
        app.cv.encrypted_pdf = None
        app.cv.purged_at = clock.now(db)
    app.data_purged_at = clock.now(db)


def run(db: Session) -> SchedulerReport:
    now = clock.now(db)
    closed, blocked, unblocked = [], [], []

    for job in db.scalars(select(JobPosting).where(JobPosting.status == JobStatus.open)):
        if job.closes_at and _aware(job.closes_at) <= now:
            job.status = JobStatus.closed  # scaduta la durata scelta dal recruiter
            closed.append(job.id)

    for user in db.scalars(select(User).where(User.role == Role.recruiter)):
        change = ghosting.refresh(db, user)
        if change == "blocked":
            blocked.append(user.id)
        elif change == "unblocked":
            unblocked.append(user.id)

    db.commit()
    return SchedulerReport(closed_jobs=closed, blocked_recruiters=blocked, unblocked_recruiters=unblocked)
