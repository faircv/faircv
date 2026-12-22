import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .agents import registry
from .config import get_settings
from .db import SessionLocal, init_db
from .routers import applications, auth, interview, jobs, recruiter, system
from .services import scheduler

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("faircv")


def _run_scheduler_once() -> None:
    db = SessionLocal()
    try:
        report = scheduler.run(db)
        if report.closed_jobs or report.blocked_recruiters or report.unblocked_recruiters:
            log.info("Scheduler 30 giorni: %s", report)
    finally:
        db.close()


async def _scheduler_loop(interval: int) -> None:
    """Applica la regola dei 30 giorni ogni `interval` secondi (default: ogni ora)."""
    while True:
        try:
            await asyncio.to_thread(_run_scheduler_once)
        except Exception:  # noqa: BLE001
            log.exception("Scheduler fallito")
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    # Carico subito il modello spaCy, cosi' la prima candidatura non aspetta qualche secondo in piu'.
    from .agents.anonymizer import _nlp

    await asyncio.to_thread(_nlp)
    # Anche il client Gemini si prepara all'avvio: importarlo richiede qualche secondo.
    if not registry.use_fakes():
        from .agents.gemini_client import client

        await asyncio.to_thread(client)
    interval = get_settings().scheduler_interval_seconds
    task = asyncio.create_task(_scheduler_loop(interval)) if interval > 0 else None
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="FairCV API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API = "/api/v1"
for r in (auth.router, jobs.router, applications.router, recruiter.router, interview.router, system.router):
    app.include_router(r, prefix=API)
