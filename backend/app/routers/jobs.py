import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_role
from ..models import JobPosting, JobStatus, Role, User
from ..schemas import JobIn, JobOut, JobUpdate
from ..services import audit, clock

router = APIRouter(prefix="/jobs", tags=["annunci"])
recruiter_only = require_role(Role.recruiter, Role.admin)


@router.get("", response_model=list[JobOut])
def list_open_jobs(db: Session = Depends(get_db)):
    """Annunci aperti, visibili a tutti (anche senza login)."""
    return db.scalars(select(JobPosting).where(JobPosting.status == JobStatus.open).order_by(JobPosting.created_at.desc())).all()


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db)):
    job = db.get(JobPosting, job_id)
    if not job:
        raise HTTPException(404, "Annuncio non trovato")
    return job


@router.post("", response_model=JobOut, status_code=201)
def create_job(body: JobIn, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    now = clock.now(db)
    job = JobPosting(**body.model_dump(), recruiter_id=user.id, status=JobStatus.open,
                     published_at=now, last_recruiter_activity_at=now)
    db.add(job)
    db.flush()
    audit.log(db, user.id, "job_created", "job_posting", job.id)
    db.commit()
    return job


def own_job(job_id: uuid.UUID, db: Session, user: User) -> JobPosting:
    job = db.get(JobPosting, job_id)
    if not job:
        raise HTTPException(404, "Annuncio non trovato")
    if user.role != Role.admin and job.recruiter_id != user.id:
        raise HTTPException(403, "Non sei il proprietario dell'annuncio")
    return job


@router.patch("/{job_id}", response_model=JobOut)
def update_job(job_id: uuid.UUID, body: JobUpdate, db: Session = Depends(get_db), user: User = Depends(recruiter_only)):
    job = own_job(job_id, db, user)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(job, k, v)
    job.last_recruiter_activity_at = clock.now(db)
    db.commit()
    return job
