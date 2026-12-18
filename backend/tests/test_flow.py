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

        # Colloquio AI superato: colloquio dal vivo fissato in automatico, identita' ancora nascosta.
        mine = c.get(f"{API}/applications/{app_id}", headers=auth(cand)).json()
        assert mine["status"] == "live_interview" and mine["live_interview_at"]
        detail = c.get(f"{API}/recruiter/applications/{app_id}", headers=auth(rec)).json()
        assert detail["identity"] is None and not detail["can_decide"]
        assert c.get(f"{API}/recruiter/applications/{app_id}/cv", headers=auth(rec)).status_code == 403
        assert c.post(f"{API}/recruiter/applications/{app_id}/outcome", headers=auth(rec),
                      json={"decision": "hired"}).status_code == 409

        # 1 ora prima del colloquio dal vivo: nome, e-mail e CV originale visibili da soli.
        adm = _admin_token()
        from datetime import UTC, datetime

        def parse(v: str) -> datetime:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=UTC)  # SQLite non salva il fuso orario

        live_at = parse(mine["live_interview_at"])
        clock_now = parse(c.get(f"{API}/system/clock").json()["now"])
        days = (live_at - clock_now).days + 1
        c.post(f"{API}/system/clock/advance", headers=auth(adm), json={"days": days})
        detail = c.get(f"{API}/recruiter/applications/{app_id}", headers=auth(rec)).json()
        assert detail["identity"]["email"] == "cand@test.it" and detail["can_decide"]
        cv = c.get(f"{API}/recruiter/applications/{app_id}/cv", headers=auth(rec))
        assert cv.status_code == 200 and cv.content.startswith(b"%PDF")

        # Esito positivo: il feedback non e' obbligatorio.
        assert c.post(f"{API}/recruiter/applications/{app_id}/outcome", headers=auth(rec),
                      json={"decision": "hired"}).status_code == 204
        assert c.get(f"{API}/me/applications", headers=auth(cand)).json()[0]["status"] == "hired"
        # Esito negativo senza feedback: rifiutato.
        assert c.post(f"{API}/recruiter/applications/{app_id}/outcome", headers=auth(rec),
                      json={"decision": "not_selected"}).status_code == 422


def test_ghosting_rule():
    with TestClient(app) as c:
        db = SessionLocal()
        admin = User(email="admin@test.it", full_name="Admin", role=Role.admin, password_hash=hash_password("password123"))
        db.add(admin)
        db.commit()
        adm = create_token(admin.id, "admin")
        db.close()
        rec = register(c, "rec2@test.it", "recruiter")
        job = c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Frontend", "description": "React", "active_days": 90}).json()
        short = c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Breve", "description": "x", "active_days": 5}).json()
        assert short["closes_at"]

        assert c.post(f"{API}/system/scheduler/run", headers=auth(adm)).json()["suspended_jobs"] == []
        c.post(f"{API}/system/clock/advance", headers=auth(adm), json={"days": 6})
        assert short["id"] in c.post(f"{API}/system/scheduler/run", headers=auth(adm)).json()["closed_jobs"]

        c.post(f"{API}/system/clock/advance", headers=auth(adm), json={"days": 25})
        report = c.post(f"{API}/system/scheduler/run", headers=auth(adm)).json()
        assert job["id"] in report["suspended_jobs"]
        assert job["id"] not in [j["id"] for j in c.get(f"{API}/jobs").json()]

        # Account del recruiter bloccato: non puo' pubblicare ne' modificare annunci.
        me = c.get(f"{API}/auth/me", headers=auth(rec)).json()
        assert me["blocked_at"] and me["id"] in report["blocked_recruiters"]
        assert c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Nuovo", "description": "x"}).status_code == 403
        assert c.patch(f"{API}/jobs/{job['id']}", headers=auth(rec), json={"title": "Modificato"}).status_code == 403
        assert me["id"] in [u["id"] for u in c.get(f"{API}/system/blocked-recruiters", headers=auth(adm)).json()]

        # L'admin lo sblocca.
        assert c.post(f"{API}/system/users/{me['id']}/unblock", headers=auth(adm)).status_code == 204
        assert c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Nuovo", "description": "x"}).status_code == 201


def _admin_token() -> str:
    db = SessionLocal()
    admin = User(email=f"admin{id(db)}@test.it", full_name="Admin", role=Role.admin, password_hash=hash_password("password123"))
    db.add(admin)
    db.commit()
    token = create_token(admin.id, "admin")
    db.close()
    return token


def test_expired_application_is_purged():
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


def test_minimum_score_auto_rejects():
    """Sotto il punteggio minimo del recruiter: scarto automatico con feedback AI, dopo lo screening e dopo il colloquio."""
    with TestClient(app) as c:
        rec = register(c, "rec5@test.it", "recruiter")
        job = c.post(f"{API}/jobs", headers=auth(rec), json={
            "title": "Soglia minima", "description": "x", "requirements": ["Python", "SQL", "Docker", "React"],
            "screening_threshold": 50,
        }).json()
        assert job["screening_threshold"] == 50

        def apply(email: str, cv: str) -> tuple[str, dict]:
            cand = register(c, email, "candidate")
            r = c.post(f"{API}/jobs/{job['id']}/applications", headers=auth(cand),
                       files={"cv": ("cv.pdf", make_pdf(cv), "application/pdf")}, data={"ai_consent": "true"})
            assert r.status_code == 201, r.text
            return cand, c.get(f"{API}/applications/{r.json()['id']}", headers=auth(cand)).json()

        def interview(cand: str, app_id: str, answer: str) -> None:
            with c.websocket_connect(f"{API}/ws/interview/{app_id}?token={cand}") as ws:
                msg = ws.receive_json()
                while msg["type"] == "question":
                    ws.send_json({"type": "answer", "content": answer})
                    msg = ws.receive_json()

        # 1) Screening: lo Screener finto da' 25 punti per requisito trovato -> 25 < 50: scartato subito.
        _, a = apply("s1@test.it", "esperto Python")
        assert a["status"] == "rejected" and a["feedback"]

        # 2) Supera lo screening (75) ma va male al colloquio (20): finale 0.4*75 + 0.6*20 = 42 < 50.
        cand, a = apply("s2@test.it", "Python e SQL e Docker")
        assert a["status"] == "interview_pending"
        interview(cand, a["id"], "non so")
        a = c.get(f"{API}/applications/{a['id']}", headers=auth(cand)).json()
        assert a["status"] == "not_selected" and "[FAKE] Grazie per il colloquio" in a["feedback"]
        assert c.post(f"{API}/recruiter/applications/{a['id']}/outcome", headers=auth(rec),
                      json={"decision": "hired", "feedback_text": "non deve essere possibile"}).status_code == 409

        # 3) Colloquio buono (70): finale 0.4*75 + 0.6*70 = 72 >= 50 -> colloquio dal vivo fissato in automatico.
        cand, a = apply("s3@test.it", "Python e SQL e Docker")
        interview(cand, a["id"], "Ho usato Python e SQL in produzione")
        first = c.get(f"{API}/applications/{a['id']}", headers=auth(cand)).json()
        assert first["status"] == "live_interview" and first["live_interview_at"]

        # 4) Un secondo candidato approvato riceve uno slot diverso (niente sovrapposizioni per il recruiter).
        cand, a = apply("s4@test.it", "Python e SQL e Docker")
        interview(cand, a["id"], "Ho usato Python e SQL in produzione")
        second = c.get(f"{API}/applications/{a['id']}", headers=auth(cand)).json()
        assert second["live_interview_at"] != first["live_interview_at"]
