"""Chat del colloquio via WebSocket. Responsabili: Santolo (agente) e Felice (UI).

URL: ws://localhost:8000/api/v1/ws/interview/{application_id}?token=<JWT>
Protocollo (JSON, vedi docs/API.md):
  server -> client  {"type": "question",  "content": "..."}
  client -> server  {"type": "answer",    "content": "..."}
  server -> client  {"type": "completed", "content": "messaggio di chiusura"}
  server -> client  {"type": "error",     "detail": "..."}
"""
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from ..agents import registry
from ..agents.contracts import ChatTurn, InterviewerInput
from ..agents.orchestrator import explain_error, job_context
from ..db import SessionLocal
from ..deps import user_from_token
from ..models import Application, ApplicationStatus, InterviewMessage, InterviewStatus, MessageSender
from ..services import clock

router = APIRouter(tags=["colloquio"])


@router.websocket("/ws/interview/{application_id}")
async def interview_ws(ws: WebSocket, application_id: uuid.UUID, token: str):
    await ws.accept()
    db = SessionLocal()
    try:
        try:
            user = user_from_token(token, db)
        except Exception:
            await ws.send_json({"type": "error", "detail": "Token non valido"})
            return
        app = db.get(Application, application_id)
        if not app or app.candidate_id != user.id or not app.interview or app.interview.status != InterviewStatus.open:
            await ws.send_json({"type": "error", "detail": "Colloquio non disponibile"})
            return
        session = app.interview
        app.status = ApplicationStatus.interview_in_progress
        db.commit()

        async def next_turn() -> bool:
            history = [ChatTurn(sender=m.sender.value, content=m.content) for m in session.messages]
            try:
                out = await run_in_threadpool(registry.interviewer().run, InterviewerInput(
                    job=job_context(app), anonymized_cv=app.cv.anonymized_text or "", history=history,
                    max_questions=session.max_questions))
            except Exception as e:  # noqa: BLE001
                # La risposta del candidato e' gia' salvata: ricaricando la pagina il colloquio riprende da qui.
                await ws.send_json({"type": "error", "detail": explain_error(e).split("\n")[0]
                                    + " Ricarica la pagina per continuare il colloquio."})
                raise WebSocketDisconnect() from e
            db.add(InterviewMessage(session_id=session.id, sender=MessageSender.interviewer, content=out.message))
            if out.is_final:
                session.status = InterviewStatus.completed
                session.completed_at = clock.now(db)
                session.evaluation = out.evaluation.model_dump() if out.evaluation else None
                session.score = out.evaluation.score if out.evaluation else None
                app.interview_score = session.score
                if app.screening_score is not None and session.score is not None:
                    app.final_score = round(0.4 * app.screening_score + 0.6 * session.score)
                app.status = ApplicationStatus.interview_done
            db.commit()
            db.refresh(session)
            await ws.send_json({"type": "completed" if out.is_final else "question", "content": out.message})
            return out.is_final

        # Riprende da dove si era interrotto: se l'ultimo messaggio e' una domanda la rimanda.
        if session.messages and session.messages[-1].sender == MessageSender.interviewer:
            await ws.send_json({"type": "question", "content": session.messages[-1].content})
        elif await next_turn():
            return

        while True:
            msg = await ws.receive_json()
            if msg.get("type") != "answer" or not str(msg.get("content", "")).strip():
                await ws.send_json({"type": "error", "detail": "Messaggio non valido"})
                continue
            db.add(InterviewMessage(session_id=session.id, sender=MessageSender.candidate, content=str(msg["content"])[:4000]))
            db.commit()
            db.refresh(session)
            if await next_turn():
                return
    except WebSocketDisconnect:
        pass
    finally:
        db.close()
        try:
            await ws.close()
        except RuntimeError:
            pass
