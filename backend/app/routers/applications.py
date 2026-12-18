"""Vista candidato: candidatura con CV, stato, colloquio, questionario. Responsabili: Felice (UI) e Giuseppe (CV)."""
import secrets
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents.orchestrator import process_application
from ..db import get_db
from ..deps import require_role
from ..models import Application, ApplicationStatus, CvDocument, FeedbackSurvey, JobPosting, JobStatus, Role, User
from ..schemas import ApplicationOut, InterviewOut, SurveyIn
from ..services import clock, storage

router = APIRouter(tags=["candidature"])
candidate_only = require_role(Role.candidate)
MAX_PDF_BYTES = 5 * 1024 * 1024


def to_out(app: Application) -> ApplicationOut:
    feedback = None
    if app.outcome:
        feedback = app.outcome.feedback_text
    elif app.screening and app.status.value == "rejected":
        feedback = app.screening.candidate_feedback
    elif app.status.value == "error":
        feedback = app.error_detail
    return ApplicationOut(id=app.id, job_id=app.job_id, job_title=app.job.title, pseudonym=app.pseudonym,
                          status=app.status, created_at=app.created_at, updated_at=app.updated_at, feedback=feedback)


def own_application(application_id: uuid.UUID, db: Session, user: User) -> Application:
    app = db.get(Application, application_id)
    if not app or app.candidate_id != user.id:
        raise HTTPException(404, "Candidatura non trovata")
    return app


@router.post("/jobs/{job_id}/applications", response_model=ApplicationOut, status_code=201)
async def apply(
    job_id: uuid.UUID,
    background: BackgroundTasks,
    cv: UploadFile = File(..., description="CV in formato PDF, max 5 MB"),
    ai_consent: bool = Form(..., description="Il candidato ha letto e accettato l'informativa AI"),
    db: Session = Depends(get_db),
    user: User = Depends(candidate_only),
):
    job = db.get(JobPosting, job_id)
    if not job or job.status != JobStatus.open:
        raise HTTPException(404, "Annuncio non disponibile")
    if not ai_consent:
        raise HTTPException(422, "Serve il consenso all'informativa sull'uso dell'AI")
    data = await cv.read()
    if len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF"):
        raise HTTPException(422, "Il CV deve essere un PDF di massimo 5 MB")
    if db.scalar(select(Application).where(Application.job_id == job_id, Application.candidate_id == user.id)):
        raise HTTPException(409, "Ti sei gia' candidato a questo annuncio")

    app = Application(job_id=job_id, candidate_id=user.id, pseudonym=f"Candidato #{secrets.token_hex(2).upper()}",
                      ai_consent_at=clock.now(db))
    db.add(app)
    db.flush()
    db.add(CvDocument(application_id=app.id, original_filename=cv.filename or "cv.pdf", encrypted_pdf=storage.encrypt(data)))
    db.commit()
    db.refresh(app)
    background.add_task(process_application, app.id)
    return to_out(app)


@router.get("/me/applications", response_model=list[ApplicationOut])
def my_applications(db: Session = Depends(get_db), user: User = Depends(candidate_only)):
    apps = db.scalars(select(Application).where(Application.candidate_id == user.id).order_by(Application.created_at.desc()))
    return [to_out(a) for a in apps]


@router.get("/applications/{application_id}", response_model=ApplicationOut)
def get_application(application_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(candidate_only)):
    return to_out(own_application(application_id, db, user))


@router.get("/applications/{application_id}/interview", response_model=InterviewOut)
def get_interview(application_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(candidate_only)):
    app = own_application(application_id, db, user)
    if not app.interview:
        raise HTTPException(404, "Nessun colloquio per questa candidatura")
    return app.interview


@router.post("/applications/{application_id}/retry", response_model=ApplicationOut)
def retry_application(application_id: uuid.UUID, background: BackgroundTasks, db: Session = Depends(get_db),
                      user: User = Depends(candidate_only)):
    """Rilancia l'analisi di una candidatura finita in errore (es. dopo aver corretto la chiave Gemini)."""
    app = own_application(application_id, db, user)
    if app.status != ApplicationStatus.error or not app.cv or app.cv.encrypted_pdf is None:
        raise HTTPException(409, "Si puo' riprovare solo una candidatura in errore")
    if app.screening:
        db.delete(app.screening)
    app.status = ApplicationStatus.submitted
    app.error_detail = None
    db.commit()
    db.refresh(app)
    background.add_task(process_application, app.id)
    return to_out(app)


@router.post("/applications/{application_id}/survey", status_code=204)
def submit_survey(application_id: uuid.UUID, body: SurveyIn, db: Session = Depends(get_db), user: User = Depends(candidate_only)):
    app = own_application(application_id, db, user)
    if db.scalar(select(FeedbackSurvey).where(FeedbackSurvey.application_id == app.id)):
        raise HTTPException(409, "Questionario gia' inviato")
    db.add(FeedbackSurvey(application_id=app.id, **body.model_dump()))
    db.commit()
