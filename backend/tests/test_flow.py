"""Percorso completo: annuncio -> candidatura -> screening -> colloquio -> graduatoria -> svelamento -> esito."""
import uuid

import pymupdf
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import Role, User
from app.security import create_token, hash_password

API = "/api/v1"


def make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), text)
    return doc.tobytes()


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def register(c: TestClient, email: str, role: str) -> str:
    r = c.post(f"{API}/auth/register", json={"email": email, "password": "password123", "full_name": "Mario Rossi", "role": role})
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


def test_full_flow():
    with TestClient(app) as c:
        assert c.get(f"{API}/health").json() == {"status": "ok"}
        rec = register(c, "rec@test.it", "recruiter")
        cand = register(c, "cand@test.it", "candidate")
        assert c.post(f"{API}/auth/register", json={"email": "x@test.it", "password": "password123", "full_name": "X Y", "role": "admin"}).status_code == 403

        job = c.post(f"{API}/jobs", headers=auth(rec), json={
            "title": "Backend Python", "description": "API REST", "requirements": ["Python", "FastAPI", "SQL"], "top_m": 3,
        }).json()
        assert [j["id"] for j in c.get(f"{API}/jobs").json()] == [job["id"]]
        assert c.post(f"{API}/jobs", headers=auth(cand), json={"title": "abc", "description": "x"}).status_code == 403

        pdf = make_pdf("Mario Rossi mario@rossi.it +39 333 1234567 esperto Python FastAPI SQL")
        r = c.post(f"{API}/jobs/{job['id']}/applications", headers=auth(cand),
                   files={"cv": ("cv.pdf", pdf, "application/pdf")}, data={"ai_consent": "true"})
        assert r.status_code == 201, r.text
        app_id = r.json()["id"]
        assert c.get(f"{API}/applications/{app_id}", headers=auth(cand)).json()["status"] == "interview_pending"

        detail = c.get(f"{API}/recruiter/applications/{app_id}", headers=auth(rec)).json()
        assert "mario@rossi.it" not in detail["anonymized_cv"] and "[EMAIL]" in detail["anonymized_cv"]
        assert detail["screening"]["score"] == 100

        with c.websocket_connect(f"{API}/ws/interview/{app_id}?token={cand}") as ws:
            msg = ws.receive_json()
            while msg["type"] == "question":
                ws.send_json({"type": "answer", "content": "Risposta di prova"})
                msg = ws.receive_json()
            assert msg["type"] == "completed"

        ranking = c.get(f"{API}/recruiter/jobs/{job['id']}/ranking", headers=auth(rec)).json()
        assert ranking["entries"][0]["application_id"] == app_id
        assert "full_name" not in ranking["entries"][0]

        rev = c.post(f"{API}/recruiter/applications/{app_id}/reveal", headers=auth(rec), json={"reason": "Colloquio finale"})
        assert rev.json()["email"] == "cand@test.it"
        assert c.post(f"{API}/recruiter/applications/{app_id}/outcome", headers=auth(rec),
                      json={"decision": "hired", "feedback_text": "Ottimo colloquio, benvenuto!"}).status_code == 204
        assert c.get(f"{API}/me/applications", headers=auth(cand)).json()[0]["status"] == "hired"


def test_ghosting_rule():
    with TestClient(app) as c:
        db = SessionLocal()
        admin = User(email="admin@test.it", full_name="Admin", role=Role.admin, password_hash=hash_password("password123"))
        db.add(admin)
        db.commit()
        adm = create_token(admin.id, "admin")
        db.close()
        rec = register(c, "rec2@test.it", "recruiter")
        job = c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Frontend", "description": "React"}).json()

        assert c.post(f"{API}/system/scheduler/run", headers=auth(adm)).json()["suspended_jobs"] == []
        c.post(f"{API}/system/clock/advance", headers=auth(adm), json={"days": 31})
        assert job["id"] in c.post(f"{API}/system/scheduler/run", headers=auth(adm)).json()["suspended_jobs"]
        assert job["id"] not in [j["id"] for j in c.get(f"{API}/jobs").json()]


def _admin_token() -> str:
    db = SessionLocal()
    admin = User(email=f"admin{id(db)}@test.it", full_name="Admin", role=Role.admin, password_hash=hash_password("password123"))
    db.add(admin)
    db.commit()
    token = create_token(admin.id, "admin")
    db.close()
    return token


def test_expired_application_is_purged_and_survey():
    with TestClient(app) as c:
        adm = _admin_token()
        rec = register(c, "rec3@test.it", "recruiter")
        cand = register(c, "cand3@test.it", "candidate")
        job = c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Data", "description": "x", "requirements": ["Python"]}).json()
        app_id = c.post(f"{API}/jobs/{job['id']}/applications", headers=auth(cand),
                        files={"cv": ("cv.pdf", make_pdf("Giulia Bianchi esperta Python"), "application/pdf")},
                        data={"ai_consent": "true"}).json()["id"]
        detail = c.get(f"{API}/recruiter/applications/{app_id}", headers=auth(rec)).json()
        assert "Giulia Bianchi" not in detail["anonymized_cv"] and "Python" in detail["anonymized_cv"]
        with c.websocket_connect(f"{API}/ws/interview/{app_id}?token={cand}") as ws:
            msg = ws.receive_json()
            while msg["type"] == "question":
                ws.send_json({"type": "answer", "content": "ok"})
                msg = ws.receive_json()

        c.post(f"{API}/system/clock/advance", headers=auth(adm), json={"days": 31})
        report = c.post(f"{API}/system/scheduler/run", headers=auth(adm)).json()
        assert app_id in report["expired_applications"]
        db = SessionLocal()
        from app.models import Application
        a = db.get(Application, uuid.UUID(app_id))
        assert a.cv.encrypted_pdf is None and a.data_purged_at is not None
        db.close()
        outbox = c.get(f"{API}/system/outbox", headers=auth(adm)).json()
        assert any(n["kind"] == "application_expired" for n in outbox)

        body = {"rating": 4, "perceived_fairness": 5, "comment": "Processo chiaro"}
        assert c.post(f"{API}/applications/{app_id}/survey", headers=auth(cand), json=body).status_code == 204
        assert c.post(f"{API}/applications/{app_id}/survey", headers=auth(cand), json=body).status_code == 409


def test_error_is_explained_and_retry(monkeypatch):
    from app.agents import registry
    from app.agents.fakes import FakeScreener

    class Broken:
        def run(self, data):
            raise RuntimeError("400 INVALID_ARGUMENT. API key not valid. Please pass a valid API key.")

    with TestClient(app) as c:
        rec = register(c, "rec4@test.it", "recruiter")
        cand = register(c, "cand4@test.it", "candidate")
        jr = c.post(f"{API}/jobs", headers=auth(rec), json={"title": "QA test", "description": "x", "requirements": ["Python"]})
        assert jr.status_code == 201, jr.text
        job = jr.json()
        monkeypatch.setattr(registry, "screener", lambda: Broken())
        r = c.post(f"{API}/jobs/{job['id']}/applications", headers=auth(cand),
                        files={"cv": ("cv.pdf", make_pdf("esperto Python"), "application/pdf")},
                        data={"ai_consent": "true"})
        assert r.status_code == 201, r.text
        app_id = r.json()["id"]
        a = c.get(f"{API}/applications/{app_id}", headers=auth(cand)).json()
        assert a["status"] == "error" and "Chiave Gemini non valida" in a["feedback"]

        monkeypatch.setattr(registry, "screener", lambda: FakeScreener())
        assert c.post(f"{API}/applications/{app_id}/retry", headers=auth(cand)).status_code == 200
        assert c.get(f"{API}/applications/{app_id}", headers=auth(cand)).json()["status"] == "interview_pending"
        assert c.post(f"{API}/applications/{app_id}/retry", headers=auth(cand)).status_code == 409
