"""Orchestratore della pipeline: Anonymizer -> Screener -> (scarto | colloquio).

Viene lanciato in background dopo il caricamento del CV (POST /jobs/{id}/applications).
Responsabile: Santolo (logica agenti) con Giuseppe (cancellazione dati).
"""
import logging
import time
import uuid

from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import (
    Application,
    ApplicationStatus,
    InterviewSession,
    InterviewStatus,
    Outcome,
    OutcomeDecision,
    ScreeningDecision,
    ScreeningResult,
)
from ..services import audit, clock, email, live_interview, pdf, storage
from ..services.scheduler import purge_personal_data
from . import registry
from .contracts import AnonymizerInput, InterviewEvaluation, JobContext, ScreenerInput
from .interview_plan import LEVELS

log = logging.getLogger(__name__)


def job_context(app: Application) -> JobContext:
    j = app.job
    return JobContext(title=j.title, description=j.description, requirements=j.requirements, nice_to_have=j.nice_to_have)


def explain_error(e: Exception) -> str:
    """Traduce l'eccezione in un messaggio comprensibile, seguito dal dettaglio tecnico."""
    raw = f"{type(e).__name__}: {e}"
    low = raw.lower()
    if "api key not valid" in low or "api_key_invalid" in low or "permission_denied" in low:
        why = "Chiave Gemini non valida: controlla GEMINI_API_KEY nel file .env e riavvia il backend."
    elif "resource_exhausted" in low or "429" in low or "quota" in low:
        why = "Limite di richieste Gemini raggiunto: aspetta un minuto e premi Riprova."
    elif "high demand" in low or "503" in low or "overloaded" in low:
        why = "I server di Gemini sono sovraccarichi (problema temporaneo di Google): aspetta qualche minuto e premi Riprova."
    elif "not_found" in low or ("404" in low and "model" in low):
        why = "Modello Gemini non disponibile: cambia GEMINI_MODEL nel file .env (es. gemini-3.5-flash-lite)."
    elif "gemini_api_key mancante" in low:
        why = "Manca la chiave Gemini nel file .env."
    elif type(e).__name__ == "InvalidToken":
        why = "Impossibile decifrare il CV: CV_ENCRYPTION_KEY e' cambiata dopo il caricamento. Ricandidati."
    elif "unavailable" in low or "503" in low or "timeout" in low or "connect" in low:
        why = "Gemini non raggiungibile in questo momento: controlla la connessione e riprova."
    else:
        why = "Errore imprevisto durante l'analisi del CV."
    return f"{why}\n[dettaglio tecnico] {raw}"[:2000]


def process_application(application_id: uuid.UUID, db: Session | None = None) -> None:
    own_session = db is None
    db = db or SessionLocal()
    try:
        app = db.get(Application, application_id)
        if app is None or app.cv is None or app.cv.encrypted_pdf is None:
            return

        # 1. Anonymizer
        app.status = ApplicationStatus.anonymizing
        db.commit()
        t0 = time.perf_counter()
        raw = pdf.extract_text(storage.decrypt(app.cv.encrypted_pdf))
        anon = registry.anonymizer().run(
            AnonymizerInput(raw_text=raw, keep_terms=app.job.requirements + app.job.nice_to_have,
                            known_names=[app.candidate.full_name])
        )
        app.cv.anonymized_text = anon.anonymized_text
        app.cv.anonymization_report = anon.model_dump()
        t1 = time.perf_counter()

        # 2. Screener
        app.status = ApplicationStatus.screening
        db.commit()
        res = registry.screener().run(
            ScreenerInput(job=job_context(app), anonymized_cv=anon.anonymized_text, threshold=app.job.screening_threshold)
        )
        passed = res.score >= app.job.screening_threshold
        db.add(
            ScreeningResult(
                application_id=app.id,
                score=res.score,
                decision=ScreeningDecision.pass_ if passed else ScreeningDecision.reject,
                matched_requirements=res.matched_requirements,
                missing_requirements=res.missing_requirements,
                rationale=res.rationale,
                candidate_feedback=res.candidate_feedback,
                model_name=registry.model_name(),
            )
        )
        app.screening_score = res.score
        t2 = time.perf_counter()
        log.info("Candidatura %s: anonimizzazione %.1fs, screening %.1fs, totale %.1fs", app.id, t1 - t0, t2 - t1, t2 - t0)

        # 3. Esito dello screening rispetto al punteggio minimo scelto dal recruiter
        job = app.job
        if passed:
            app.status = ApplicationStatus.interview_pending
            db.add(InterviewSession(application_id=app.id, max_questions=len(LEVELS)))
            email.send(db, app.candidate_id, "interview_invite", f"Colloquio per {job.title}",
                       "La tua candidatura ha superato lo screening. Accedi a FairCV per il colloquio in chat.")
        else:
            # Sotto il punteggio minimo: scartato in automatico, feedback dell'AI, dati personali cancellati.
            app.status = ApplicationStatus.rejected
            purge_personal_data(db, app)
            email.send(db, app.candidate_id, "screening_rejected", f"Esito candidatura: {job.title}",
                       res.candidate_feedback)
        db.commit()
    except Exception as e:  # noqa: BLE001
        log.exception("Pipeline fallita per %s", application_id)
        db.rollback()
        app = db.get(Application, application_id)
        if app:
            app.status = ApplicationStatus.error
            app.error_detail = explain_error(e)
            db.commit()
    finally:
        if own_session:
            db.close()


def finalize_interview(db: Session, app: Application, evaluation: InterviewEvaluation | None) -> None:
    """Chiude il colloquio AI: calcola il punteggio finale e, se e' sotto il punteggio minimo
    dell'annuncio, scarta il candidato in automatico con il feedback scritto dall'AI."""
    session = app.interview
    session.status = InterviewStatus.completed
    session.completed_at = clock.now(db)
    session.evaluation = evaluation.model_dump() if evaluation else None
    session.score = evaluation.score if evaluation else None
    app.interview_score = session.score
    if app.screening_score is not None and session.score is not None:
        app.final_score = round(0.4 * app.screening_score + 0.6 * session.score)

    if app.final_score is not None and evaluation and app.final_score < app.job.screening_threshold:
        app.status = ApplicationStatus.not_selected
        db.add(Outcome(application_id=app.id, decision=OutcomeDecision.not_selected,
                       feedback_text=evaluation.candidate_feedback, decided_by=None))
        purge_personal_data(db, app)
        email.send(db, app.candidate_id, "final_outcome", f"Esito finale: {app.job.title}", evaluation.candidate_feedback)
        audit.log(db, None, "auto_not_selected", "application", app.id,
                  {"final_score": app.final_score, "threshold": app.job.screening_threshold})
    else:
        # Approvato dall'AI: colloquio dal vivo fissato in automatico.
        live_interview.schedule(db, app)
