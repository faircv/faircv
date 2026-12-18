"""Crea utenti e un annuncio di prova.  Uso:  python -m app.seed  (dalla cartella backend)

Utenti creati (password per tutti: password123):
  admin@faircv.it      admin
  recruiter@faircv.it  recruiter
  candidato@faircv.it  candidato
"""
from sqlalchemy import select

from .db import SessionLocal, init_db
from .models import JobPosting, JobStatus, Role, User
from .security import hash_password
from .services import clock


def main() -> None:
    init_db()
    db = SessionLocal()
    users = {}
    for email, name, role in [
        ("admin@faircv.it", "Admin FairCV", Role.admin),
        ("recruiter@faircv.it", "Rita Recruiter", Role.recruiter),
        ("candidato@faircv.it", "Carlo Candidato", Role.candidate),
    ]:
        u = db.scalar(select(User).where(User.email == email))
        if not u:
            u = User(email=email, full_name=name, role=role, password_hash=hash_password("password123"))
            db.add(u)
        users[role] = u
    db.flush()
    if not db.scalar(select(JobPosting)):
        now = clock.now(db)
        db.add(JobPosting(
            recruiter_id=users[Role.recruiter].id, title="Sviluppatore Backend Python",
            description="Sviluppo di API REST per una piattaforma HR.",
            requirements=["Python", "FastAPI", "SQL"], nice_to_have=["Docker", "React"],
            location="Napoli (ibrido)", contract_type="FULL_TIME", top_m=5, screening_threshold=60,
            status=JobStatus.open, published_at=now, last_recruiter_activity_at=now,
        ))
    db.commit()
    db.close()
    print("Dati di prova creati.")


if __name__ == "__main__":
    main()
