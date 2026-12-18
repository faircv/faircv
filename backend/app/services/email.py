"""E-mail simulate: vengono salvate nella tabella notifications (vedi GET /api/v1/system/outbox)."""
import uuid

from sqlalchemy.orm import Session

from ..models import Notification
from . import clock


def send(db: Session, user_id: uuid.UUID, kind: str, subject: str, body: str) -> Notification:
    n = Notification(user_id=user_id, kind=kind, subject=subject, body=body, sent_at=clock.now(db))
    db.add(n)
    return n
