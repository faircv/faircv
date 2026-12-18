"""Orologio simulato: tutto il codice deve usare now(db) invece di datetime.now().

Cosi' nel video si puo' "saltare avanti" di 30 giorni e mostrare la regola anti-ghosting.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from ..models import SystemClock


def _row(db: Session) -> SystemClock:
    row = db.get(SystemClock, 1)
    if row is None:
        row = SystemClock(id=1, offset_seconds=0)
        db.add(row)
        db.flush()
    return row


def now(db: Session) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=_row(db).offset_seconds)


def advance(db: Session, days: int) -> datetime:
    row = _row(db)
    row.offset_seconds += days * 86400
    db.commit()
    return now(db)


def offset_days(db: Session) -> float:
    return _row(db).offset_seconds / 86400
