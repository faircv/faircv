"""Vista recruiter: graduatoria anonima, dettaglio anonimo, svelamento identita', esito. Responsabili: Andrea e Giuseppe."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_role
from ..models import Application, ApplicationStatus, JobPosting, Outcome, OutcomeDecision, Role, User
from ..schemas import (
    AnonymousApplicationDetail,
    InterviewMessageOut,
    JobOut,
    OutcomeIn,
    RankingEntry,
    RankingOut,
    RevealIn,
    RevealOut,
    ScreeningOut,
)
from ..services import audit, clock, email
from .jobs import own_job

router = APIRouter(prefix="/recruiter", tags=["recruiter"])
recruiter_only = require_role(Role.recruiter, Role.admin)
EXCLUDED = {ApplicationStatus.rejected, ApplicationStatus.error, ApplicationStatus.expired}


def own_app(application_id: uuid.UUID, db: Session, user: User) -> Application:
    app = db.get(Application, application_id)
    if not app:
        raise HTTPException(404, "Candidatura non trovata")
    own_job(app.job_id, db, user)
    return app


def touch(db: Session, job: JobPosting) -> None:
    """Ogni azione del recruiter azzera il contatore dei 30 giorni."""
    job.last_recruiter_activity_at = clock.now(db)


@router.get("/jobs", response_model=list[JobOut])
def my_jobs(db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    return db.scalars(select(JobPosting).where(JobPosting.recruiter_id == user.id).order_by(JobPosting.created_at.desc())).all()


@router.get("/jobs/{job_id}/ranking", response_model=RankingOut)
def ranking(job_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    """Graduatoria anonima Top M: niente nomi, solo pseudonimi e punteggi."""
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
                         screening_score=a.screening_score, interview_score=a.interview_score, final_score=a.final_score)
            for i, a in enumerate(apps[: job.top_m])
        ],
    )


@router.get("/applications/{application_id}", response_model=AnonymousApplicationDetail)
def application_detail(application_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    app = own_app(application_id, db, user)
    return AnonymousApplicationDetail(
        application_id=app.id,
        pseudonym=app.pseudonym,
        status=app.status,
        anonymized_cv=app.cv.anonymized_text if app.cv else None,
        screening=ScreeningOut.model_validate(app.screening) if app.screening else None,
        interview_evaluation=app.interview.evaluation if app.interview else None,
        interview_transcript=[InterviewMessageOut.model_validate(m) for m in app.interview.messages] if app.interview else [],
    )


@router.post("/applications/{application_id}/reveal", response_model=RevealOut)
def reveal_identity(application_id: uuid.UUID, body: RevealIn, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    """Svela nome ed e-mail: consentito solo dopo il colloquio e sempre registrato nel log di audit."""
    app = own_app(application_id, db, user)
    if app.status not in {ApplicationStatus.interview_done, ApplicationStatus.revealed}:
        raise HTTPException(409, "L'identita' si puo' svelare solo dopo il colloquio")
    now = clock.now(db)
    app.status = ApplicationStatus.revealed
    audit.log(db, user.id, "identity_reveal", "application", app.id, {"reason": body.reason, "pseudonym": app.pseudonym})
    touch(db, app.job)
    db.commit()
    return RevealOut(application_id=app.id, full_name=app.candidate.full_name, email=app.candidate.email, revealed_at=now)


@router.post("/applications/{application_id}/outcome", status_code=204)
def set_outcome(application_id: uuid.UUID, body: OutcomeIn, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    app = own_app(application_id, db, user)
    if app.outcome:
        raise HTTPException(409, "Esito gia' registrato")
    if app.status not in {ApplicationStatus.interview_done, ApplicationStatus.revealed}:
        raise HTTPException(409, "L'esito si registra dopo il colloquio")
    db.add(Outcome(application_id=app.id, decision=body.decision, feedback_text=body.feedback_text, decided_by=user.id))
    app.status = ApplicationStatus.hired if body.decision == OutcomeDecision.hired else ApplicationStatus.not_selected
    email.send(db, app.candidate_id, "final_outcome", f"Esito finale: {app.job.title}", body.feedback_text)
    audit.log(db, user.id, "outcome_set", "application", app.id, {"decision": body.decision.value})
    touch(db, app.job)
    db.commit()
