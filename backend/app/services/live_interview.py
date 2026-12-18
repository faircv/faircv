"""Colloquio dal vivo fissato in automatico. Responsabili: Andrea e Giuseppe.

Dopo che il candidato ha superato il colloquio AI (punteggio finale >= minimo dell'annuncio):
- il sistema fissa il colloquio dal vivo nel primo slot libero del recruiter, almeno
  LIVE_INTERVIEW_MIN_DAYS giorni dopo, nei giorni feriali, nella fascia LIVE_INTERVIEW_HOURS (ora italiana);
- candidato e recruiter ricevono l'e-mail (simulata) con data e ora;
- nome, e-mail e CV originale diventano visibili al recruiter solo REVEAL_HOURS_BEFORE ore prima
  del colloquio (svelamento automatico, registrato nel log di audit).
"""
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Application, ApplicationStatus, AuditLog, JobPosting
from . import audit, clock, email

try:
    from zoneinfo import ZoneInfo

    ROME = ZoneInfo("Europe/Rome")
except Exception:  # noqa: BLE001  (su Windows serve il pacchetto tzdata)
    from datetime import timezone

    ROME = timezone(timedelta(hours=1))


def _aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def format_it(dt: datetime) -> str:
    return _aware(dt).astimezone(ROME).strftime("%d/%m/%Y alle %H:%M")


def _hours() -> tuple[int, int]:
    start, end = get_settings().live_interview_hours.split("-")
    return int(start), int(end)


def next_free_slot(db: Session, recruiter_id, after: datetime) -> datetime:
    """Primo slot da 1 ora, feriale, nella fascia oraria, non gia' occupato da un altro colloquio del recruiter."""
    taken = {
        _aware(t)
        for t in db.scalars(
            select(Application.live_interview_at)
            .join(JobPosting, Application.job_id == JobPosting.id)
            .where(JobPosting.recruiter_id == recruiter_id, Application.live_interview_at.is_not(None))
        )
    }
    start_h, end_h = _hours()
    day = (after.astimezone(ROME) + timedelta(days=get_settings().live_interview_min_days)).date()
    for _ in range(366):
        if day.weekday() < 5:  # lunedi'-venerdi'
            for h in range(start_h, end_h):
                slot = datetime.combine(day, time(h), tzinfo=ROME).astimezone(UTC)
                if slot not in taken:
                    return slot
        day += timedelta(days=1)
    raise RuntimeError("Nessuno slot libero per il colloquio dal vivo")


def schedule(db: Session, app: Application) -> None:
    """Fissa il colloquio dal vivo e avvisa candidato e recruiter."""
    slot = next_free_slot(db, app.job.recruiter_id, clock.now(db))
    app.live_interview_at = slot
    app.status = ApplicationStatus.live_interview
    when = format_it(slot)
    reveal = format_it(identity_visible_from(app))
    email.send(db, app.candidate_id, "live_interview_scheduled", f"Colloquio dal vivo: {app.job.title}",
               f"Hai superato il colloquio con l'AI. Il colloquio dal vivo con il recruiter e' fissato per il {when}.")
    email.send(db, app.job.recruiter_id, "live_interview_scheduled", f"Colloquio dal vivo con {app.pseudonym}",
               f"Colloquio dal vivo fissato per il {when} con {app.pseudonym} ({app.job.title}). "
               f"Nome, contatti e CV saranno visibili dal {reveal}.")
    audit.log(db, None, "live_interview_scheduled", "application", app.id, {"at": slot.isoformat()})


def identity_visible_from(app: Application) -> datetime | None:
    if app.live_interview_at is None:
        return None
    return _aware(app.live_interview_at) - timedelta(hours=get_settings().reveal_hours_before)


def identity_visible(db: Session, app: Application) -> bool:
    if app.status in {ApplicationStatus.revealed, ApplicationStatus.hired}:
        return True
    start = identity_visible_from(app)
    return start is not None and clock.now(db) >= start


def log_auto_reveal_once(db: Session, app: Application) -> None:
    """Registra nel log di audit lo svelamento automatico, una sola volta per candidatura."""
    exists = db.scalar(select(AuditLog.id).where(AuditLog.action == "identity_auto_reveal", AuditLog.entity_id == app.id))
    if not exists:
        audit.log(db, None, "identity_auto_reveal", "application", app.id, {"pseudonym": app.pseudonym})
