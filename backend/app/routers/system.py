"""Endpoint di supporto alla demo: orologio simulato, scheduler, casella e-mail finta, feed annunci."""
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_role
from ..models import JobPosting, JobStatus, Notification, Role, User
from ..schemas import BlockedRecruiterOut, ClockAdvanceIn, ClockOut, NotificationOut, SchedulerReport
from ..services import clock, ghosting, scheduler

router = APIRouter(tags=["sistema"])
admin_only = require_role(Role.admin)


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/system/clock", response_model=ClockOut)
def get_clock(db: Session = Depends(get_db)):
    out = ClockOut(now=clock.now(db), offset_days=clock.offset_days(db))
    db.commit()
    return out


@router.post("/system/clock/advance", response_model=ClockOut)
def advance_clock(body: ClockAdvanceIn, db: Session = Depends(get_db), _: User = Depends(admin_only)):
    clock.advance(db, body.days)
    return ClockOut(now=clock.now(db), offset_days=clock.offset_days(db))


@router.post("/system/scheduler/run", response_model=SchedulerReport)
def run_scheduler(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    return scheduler.run(db)


@router.get("/system/blocked-recruiters", response_model=list[BlockedRecruiterOut])
def blocked_recruiters(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    """Recruiter sospesi dalla regola anti-ghosting (si riattivano da soli inviando gli esiti)."""
    for u in db.scalars(select(User).where(User.role == Role.recruiter)):
        ghosting.refresh(db, u)
    db.commit()
    users = db.scalars(select(User).where(User.blocked_at.is_not(None)).order_by(User.blocked_at.desc())).all()
    return [BlockedRecruiterOut(id=u.id, email=u.email, full_name=u.full_name, blocked_at=u.blocked_at,
                                blocked_reason=u.blocked_reason, overdue=len(ghosting.overdue_applications(db, u.id)))
            for u in users]


@router.get("/system/outbox", response_model=list[NotificationOut])
def outbox(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    return db.scalars(select(Notification).order_by(Notification.sent_at.desc()).limit(200)).all()


@router.get("/feed/jobs.xml", response_class=Response)
def jobs_feed(db: Session = Depends(get_db)):
    """Cross-posting simulato: feed XML degli annunci aperti con i campi di schema.org/JobPosting."""
    items = []
    for j in db.scalars(select(JobPosting).where(JobPosting.status == JobStatus.open)):
        items.append(
            "<JobPosting>"
            f"<identifier>{j.id}</identifier><title>{escape(j.title)}</title>"
            f"<description>{escape(j.description)}</description>"
            f"<datePosted>{j.published_at.isoformat() if j.published_at else ''}</datePosted>"
            f"<validThrough>{j.closes_at.isoformat() if j.closes_at else ''}</validThrough>"
            f"<jobLocation>{escape(j.location or '')}</jobLocation>"
            f"<employmentType>{escape(j.contract_type or '')}</employmentType>"
            "</JobPosting>"
        )
    xml = '<?xml version="1.0" encoding="UTF-8"?><jobs xmlns="https://schema.org/">' + "".join(items) + "</jobs>"
    return Response(xml, media_type="application/xml")
