from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Crea le tabelle se non esistono (sufficiente per il prototipo, niente migrazioni)."""
    from . import models  # noqa: F401  registra i modelli

    Base.metadata.create_all(engine)
    # create_all non modifica le tabelle gia' esistenti: applico a mano le piccole modifiche allo schema.
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE job_postings DROP COLUMN IF EXISTS live_interview_threshold"))
            conn.execute(text("ALTER TABLE outcomes ALTER COLUMN decided_by DROP NOT NULL"))
            conn.execute(text("ALTER TABLE outcomes ALTER COLUMN feedback_text DROP NOT NULL"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS blocked_at TIMESTAMP WITH TIME ZONE"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS blocked_reason TEXT"))
            conn.execute(text("ALTER TABLE applications ADD COLUMN IF NOT EXISTS live_interview_at TIMESTAMP WITH TIME ZONE"))
            # Colloquio a 5 domande con timer e commento dell'AI su ogni risposta.
            conn.execute(text("ALTER TABLE interview_messages ADD COLUMN IF NOT EXISTS level INTEGER"))
            conn.execute(text("ALTER TABLE interview_messages ADD COLUMN IF NOT EXISTS seconds INTEGER"))
            conn.execute(text("ALTER TABLE interview_messages ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP WITH TIME ZONE"))
            conn.execute(text("ALTER TABLE interview_messages ADD COLUMN IF NOT EXISTS score INTEGER"))
            conn.execute(text("ALTER TABLE interview_messages ADD COLUMN IF NOT EXISTS feedback TEXT"))
            conn.execute(text("UPDATE interview_sessions SET max_questions = 5 WHERE status = 'open'"))
            # Nuova regola dei 30 giorni: gli annunci non vengono piu' sospesi e la sospensione del recruiter
            # viene ricalcolata dagli esiti in ritardo (services/ghosting.py).
            conn.execute(text("UPDATE job_postings SET status = 'open' WHERE status = 'suspended'"))
