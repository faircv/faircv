"""Chat del colloquio via WebSocket. Responsabili: Santolo (agente) e Felice (UI).

URL: ws://localhost:8000/api/v1/ws/interview/{application_id}?token=<JWT>
Protocollo (JSON, vedi docs/API.md):
  server -> client  {"type": "history",    "messages": [...], "total": 5}       a ogni connessione
  server -> client  {"type": "thinking",   "final": false}                      l'Interviewer sta lavorando
  server -> client  {"type": "feedback",   "content": "..."}                    commento all'ultima risposta
  server -> client  {"type": "question",   "id", "content", "number", "total", "label", "seconds", "seconds_left"}
  client -> server  {"type": "answer",     "question_id": "...", "content": "..."}
  server -> client  {"type": "completed",  "content": "...", "interview": {...}}
  server -> client  {"type": "error",      "detail": "...", "retry": true}

Il tempo lo decide il server: la scadenza e' salvata con la domanda, quindi ricaricare la pagina o chiudere
il browser non ferma il timer. Scaduto il tempo la risposta viene registrata vuota e si va avanti.
"""
import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from weakref import WeakValueDictionary

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from ..agents import registry
from ..agents.contracts import ChatTurn, InterviewerInput
from ..agents.interview_plan import LEVELS, seconds_for
from ..agents.orchestrator import explain_error, finalize_interview, job_context
from ..db import SessionLocal
from ..deps import user_from_token
from ..models import Application, ApplicationStatus, InterviewMessage, InterviewStatus, MessageSender
from ..schemas import InterviewMessageOut, InterviewOut

log = logging.getLogger(__name__)
router = APIRouter(tags=["colloquio"])

GRACE_SECONDS = 5  # margine per la rete: allo scadere il browser invia da solo cio' che e' stato scritto
# Un turno alla volta per candidatura, anche con due connessioni aperte (due schede, React StrictMode):
# senza, la stessa domanda verrebbe generata due volte.
_locks: WeakValueDictionary[uuid.UUID, asyncio.Lock] = WeakValueDictionary()


def _seconds_left(q: InterviewMessage) -> float:
    expires = q.expires_at if q.expires_at.tzinfo else q.expires_at.replace(tzinfo=UTC)
    return (expires - datetime.now(UTC)).total_seconds()


class _Chat:
    def __init__(self, ws: WebSocket, db: Session, app: Application):
        self.ws, self.db, self.app = ws, db, app
        self.lock = _locks.setdefault(app.id, asyncio.Lock())

    @property
    def messages(self) -> list[InterviewMessage]:
        return self.app.interview.messages

    @property
    def completed(self) -> bool:
        return self.app.interview.status == InterviewStatus.completed

    def pending_question(self) -> InterviewMessage | None:
        last = self.messages[-1] if self.messages else None
        return last if last and last.sender == MessageSender.interviewer and not self.completed else None

    def refresh(self) -> None:
        """Rilegge lo stato: un'altra connessione puo' averlo cambiato."""
        self.db.rollback()
        self.db.expire_all()

    async def send_history(self) -> None:
        pending = self.pending_question()
        closing = self.messages[-1] if self.completed else None
        await self.ws.send_json({
            "type": "history",
            "total": self.app.interview.max_questions,
            "messages": [InterviewMessageOut.model_validate(m).model_dump(mode="json")
                         for m in self.messages if m is not pending and m is not closing],
        })

    async def send_state(self) -> None:
        """Domanda in attesa di risposta oppure chiusura."""
        if self.completed:
            await self.ws.send_json({"type": "completed", "content": self.messages[-1].content,
                                     "interview": InterviewOut.model_validate(self.app.interview).model_dump(mode="json")})
            return
        q = self.pending_question()
        await self.ws.send_json({
            "type": "question", "id": str(q.id), "content": q.content,
            "number": sum(1 for m in self.messages if m.sender == MessageSender.interviewer),
            "total": self.app.interview.max_questions, "label": LEVELS[q.level - 1].label,
            "seconds": q.seconds, "seconds_left": max(0, round(_seconds_left(q), 1)),
        })

    def save_answer(self, content: str) -> None:
        self.db.add(InterviewMessage(session_id=self.app.interview.id, sender=MessageSender.candidate, content=content))
        self.db.commit()
        self.db.expire_all()

    async def next_turn(self) -> None:
        """Valuta l'ultima risposta e fa la domanda successiva, oppure chiude il colloquio."""
        session = self.app.interview
        asked = sum(1 for m in self.messages if m.sender == MessageSender.interviewer)
        await self.ws.send_json({"type": "thinking", "final": asked >= session.max_questions})
        data = InterviewerInput(
            job=job_context(self.app), anonymized_cv=self.app.cv.anonymized_text or "", max_questions=session.max_questions,
            history=[ChatTurn(sender=m.sender.value, content=m.content, score=m.score, feedback=m.feedback) for m in self.messages],
        )
        self.db.commit()  # niente transazioni aperte mentre si aspetta Gemini
        out = await run_in_threadpool(registry.interviewer().run, data)

        if out.review and self.messages:
            self.messages[-1].score = out.review.score
            self.messages[-1].feedback = out.review.feedback
        msg = InterviewMessage(session_id=session.id, sender=MessageSender.interviewer, content=out.message)
        if out.is_final:
            finalize_interview(self.db, self.app, out.evaluation)
        else:
            msg.level = min(asked + 1, len(LEVELS))
            msg.seconds = seconds_for(msg.level)
            msg.expires_at = datetime.now(UTC) + timedelta(seconds=msg.seconds)
        self.db.add(msg)
        self.db.commit()
        self.db.expire_all()
        if out.review:
            await self.ws.send_json({"type": "feedback", "content": out.review.feedback})

    async def advance(self) -> None:
        """Porta il colloquio al prossimo punto in cui tocca al candidato (o alla fine) e lo invia."""
        q = self.pending_question()
        if q and q.expires_at is None:  # domanda fatta prima dell'introduzione del timer
            q.level = min(sum(1 for m in self.messages if m.sender == MessageSender.interviewer), len(LEVELS))
            q.seconds = seconds_for(q.level)
            q.expires_at = datetime.now(UTC) + timedelta(seconds=q.seconds)
            self.db.commit()
        if q and _seconds_left(q) < -GRACE_SECONDS:
            self.save_answer("")
        if not self.completed and self.pending_question() is None:
            await self.next_turn()
        await self.send_state()

    async def run(self) -> None:
        async with self.lock:
            self.refresh()
            if self.app.status == ApplicationStatus.interview_pending:
                self.app.status = ApplicationStatus.interview_in_progress
                self.db.commit()
            await self.send_history()
            await self.advance()

        while not self.completed:
            current = self.pending_question()
            timeout = max(0.0, _seconds_left(current) + GRACE_SECONDS) + 0.1
            self.db.commit()
            try:
                msg = await asyncio.wait_for(self.ws.receive_json(), timeout)
            except TimeoutError:
                msg = None
            async with self.lock:
                self.refresh()
                pending = self.pending_question()
                if pending is None or pending.id != current.id:
                    await self.send_history()  # il colloquio e' andato avanti da un'altra scheda
                    await self.advance()
                    continue
                if msg is not None:
                    content = str(msg.get("content", "")).strip()[:4000]
                    if msg.get("type") != "answer" or msg.get("question_id") != str(pending.id):
                        continue  # messaggio estraneo, o risposta arrivata dopo la scadenza della sua domanda
                    left = _seconds_left(pending)
                    if left < -GRACE_SECONDS:
                        content = ""
                    elif not content and left > GRACE_SECONDS:
                        continue  # una risposta vuota vale solo a tempo scaduto
                    self.save_answer(content)
                await self.advance()


@router.websocket("/ws/interview/{application_id}")
async def interview_ws(ws: WebSocket, application_id: uuid.UUID, token: str):
    await ws.accept()
    db = SessionLocal()
    try:
        try:
            user = user_from_token(token, db)
        except Exception:  # noqa: BLE001
            await ws.send_json({"type": "error", "detail": "Accesso scaduto: esci e accedi di nuovo.", "retry": False})
            return
        app = db.get(Application, application_id)
        if not app or app.candidate_id != user.id or not app.interview:
            await ws.send_json({"type": "error", "detail": "Colloquio non disponibile", "retry": False})
            return
        try:
            await _Chat(ws, db, app).run()
        except WebSocketDisconnect:
            raise
        except Exception as e:  # noqa: BLE001
            # Le risposte sono gia' salvate: riconnettendosi il colloquio riprende da qui.
            log.exception("Colloquio %s interrotto", application_id)
            db.rollback()
            await ws.send_json({"type": "error", "detail": explain_error(e).split("\n")[0], "retry": True})
    except (WebSocketDisconnect, RuntimeError):
        pass  # il candidato ha chiuso o ricaricato la pagina
    finally:
        db.close()
        try:
            await ws.close()
        except (RuntimeError, WebSocketDisconnect):
            pass
