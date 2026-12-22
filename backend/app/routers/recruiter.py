"""Vista recruiter: graduatoria anonima, dettaglio anonimo, svelamento automatico dell'identita', esito. Responsabili: Andrea e Giuseppe."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_role
from ..models import Application, ApplicationStatus, JobPosting, Outcome, OutcomeDecision, Role, User
from ..schemas import (
    AnonymousApplicationDetail,
    JobOut,
    OutcomeIn,
    OverdueOut,
    RankingEntry,
    RankingOut,
    RevealOut,
    ScoredMessageOut,
    ScreeningOut,
)
from ..services import audit, clock, email, ghosting, live_interview, storage
from .jobs import ensure_not_blocked, own_job

router = APIRouter(prefix="/recruiter", tags=["recruiter"])
recruiter_only = require_role(Role.recruiter, Role.admin)
EXCLUDED = {ApplicationStatus.rejected, ApplicationStatus.error, ApplicationStatus.expired}


def own_app(application_id: uuid.UUID, db: Session, user: User) -> Application:
    app = db.get(Application, application_id)
    if not app:
        raise HTTPException(404, "Candidatura non trovata")
    own_job(app.job_id, db, user)
    if app.id not in {a.id for a in ghosting.overdue_applications(db, user.id)}:
        ensure_not_blocked(db, user)  # da sospeso si aprono solo le candidature in ritardo
    return app


def touch(db: Session, job: JobPosting) -> None:
    """Ogni azione del recruiter azzera il contatore dei 30 giorni."""
    job.last_recruiter_activity_at = clock.now(db)


@router.get("/jobs", response_model=list[JobOut])
def my_jobs(db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    ensure_not_blocked(db, user)
    return db.scalars(select(JobPosting).where(JobPosting.recruiter_id == user.id).order_by(JobPosting.created_at.desc())).all()


@router.get("/jobs/{job_id}/ranking", response_model=RankingOut)
def ranking(job_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    """Graduatoria anonima Top M: niente nomi, solo pseudonimi e punteggi."""
    ensure_not_blocked(db, user)
    job = own_job(job_id, db, user)
    apps = [a for a in job.applications if a.status not in EXCLUDED and a.screening_score is not None]
    apps.sort(key=lambda a: (a.final_score or -1, a.screening_score or -1), reverse=True)
    touch(db, job)
    db.commit()
    return RankingOut(
        job_id=job.id,
        top_m=job.top_m,
        entries=[
            RankingEntry(rank=i + 1, application_id=a.id, pseudonym=a.pseudonym, status=a.status,
                         screening_score=a.screening_score, interview_score=a.interview_score, final_score=a.final_score,
                         live_interview_at=a.live_interview_at)
            for i, a in enumerate(apps[: job.top_m])
        ],
    )


def can_decide(db: Session, app: Application) -> bool:
    """L'esito si da' dopo il colloquio dal vivo (identita' gia' visibile), o per le candidature delle versioni precedenti."""
    if app.outcome is not None:
        return False
    if app.status in {ApplicationStatus.interview_done, ApplicationStatus.revealed}:
        return True
    return app.status == ApplicationStatus.live_interview and live_interview.identity_visible(db, app)


@router.get("/applications/{application_id}", response_model=AnonymousApplicationDetail)
def application_detail(application_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    """Dettaglio anonimo. Nome ed e-mail compaiono da soli 1 ora prima del colloquio dal vivo."""
    app = own_app(application_id, db, user)
    identity = None
    if live_interview.identity_visible(db, app):
        live_interview.log_auto_reveal_once(db, app)
        identity = RevealOut(application_id=app.id, full_name=app.candidate.full_name, email=app.candidate.email,
                             revealed_at=live_interview.identity_visible_from(app) or clock.now(db))
    out = AnonymousApplicationDetail(
        application_id=app.id,
        pseudonym=app.pseudonym,
        status=app.status,
        anonymized_cv=app.cv.anonymized_text if app.cv else None,
        screening=ScreeningOut.model_validate(app.screening) if app.screening else None,
        interview_evaluation=app.interview.evaluation if app.interview else None,
        interview_transcript=[ScoredMessageOut.model_validate(m) for m in app.interview.messages] if app.interview else [],
        live_interview_at=app.live_interview_at,
        identity_visible_from=live_interview.identity_visible_from(app),
        identity=identity,
        can_decide=can_decide(db, app),
    )
    db.commit()
    return out


@router.get("/applications/{application_id}/cv")
def original_cv(application_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    """CV originale (PDF), disponibile solo da 1 ora prima del colloquio dal vivo."""
    app = own_app(application_id, db, user)
    if not live_interview.identity_visible(db, app):
        raise HTTPException(403, "Il CV originale sara' visibile 1 ora prima del colloquio dal vivo")
    if not app.cv or app.cv.encrypted_pdf is None:
        raise HTTPException(404, "CV non piu' disponibile")
    live_interview.log_auto_reveal_once(db, app)
    audit.log(db, user.id, "original_cv_download", "application", app.id)
    db.commit()
    name = f"CV_{app.candidate.full_name.replace(' ', '_')}.pdf"
    return Response(storage.decrypt(app.cv.encrypted_pdf), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/applications/{application_id}/outcome", status_code=204)
def set_outcome(application_id: uuid.UUID, body: OutcomeIn, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    """Esito finale dopo il colloquio dal vivo. Il feedback e' obbligatorio solo se l'esito e' negativo."""
    app = own_app(application_id, db, user)
    if app.outcome:
        raise HTTPException(409, "Esito gia' registrato")
    if not can_decide(db, app):
        raise HTTPException(409, "L'esito si registra dopo il colloquio dal vivo")
    hired = body.decision == OutcomeDecision.hired
    db.add(Outcome(application_id=app.id, decision=body.decision, feedback_text=body.feedback_text, decided_by=user.id))
    app.status = ApplicationStatus.hired if hired else ApplicationStatus.not_selected
    text = body.feedback_text or ("Congratulazioni! Sei stato selezionato: il recruiter ti contattera' per i prossimi passi."
                                  if hired else "")
    email.send(db, app.candidate_id, "final_outcome", f"Esito finale: {app.job.title}", text)
    audit.log(db, user.id, "outcome_set", "application", app.id, {"decision": body.decision.value})
    touch(db, app.job)
    db.flush()
    ghosting.refresh(db, user)  # se era l'ultimo esito in ritardo, l'account si riattiva da solo
    db.commit()


@router.get("/overdue", response_model=list[OverdueOut])
def overdue(db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    """Esiti in ritardo da piu' di 30 giorni: finche' ce ne sono, l'account e' sospeso."""
    now = clock.now(db)
    return [
        OverdueOut(application_id=a.id, job_id=a.job_id, job_title=a.job.title, pseudonym=a.pseudonym,
                   waiting_since=ghosting.waiting_since(a), days_late=(now - ghosting.waiting_since(a)).days)
        for a in ghosting.overdue_applications(db, user.id)
    ]
