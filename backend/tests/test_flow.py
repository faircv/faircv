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


def do_interview(c: TestClient, app_id: str, token: str, answer: str = "Risposta di prova") -> list[dict]:
    """Risponde a tutte le domande e ritorna i messaggi ricevuti dal server."""
    seen = []
    with c.websocket_connect(f"{API}/ws/interview/{app_id}?token={token}") as ws:
        while not seen or seen[-1]["type"] != "completed":
            seen.append(ws.receive_json())
            assert seen[-1]["type"] != "error", seen[-1]
            if seen[-1]["type"] == "question":
                ws.send_json({"type": "answer", "question_id": seen[-1]["id"], "content": answer})
    return seen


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

        do_interview(c, app_id, cand, "Risposta di prova")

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


def test_job_duration():
    with TestClient(app) as c:
        adm = _admin_token()
        rec = register(c, "rec2@test.it", "recruiter")
        short = c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Breve", "description": "x", "active_days": 5}).json()
        assert short["closes_at"] and short["id"] in [j["id"] for j in c.get(f"{API}/jobs").json()]
        c.post(f"{API}/system/clock/advance", headers=auth(adm), json={"days": 6})
        assert short["id"] not in [j["id"] for j in c.get(f"{API}/jobs").json()]
        assert short["id"] in c.post(f"{API}/system/scheduler/run", headers=auth(adm)).json()["closed_jobs"]


def _admin_token() -> str:
    db = SessionLocal()
    admin = User(email=f"admin{id(db)}@test.it", full_name="Admin", role=Role.admin, password_hash=hash_password("password123"))
    db.add(admin)
    db.commit()
    token = create_token(admin.id, "admin")
    db.close()
    return token


def test_ghosting_suspends_recruiter_until_overdue_feedback_is_sent():
    """Esito in ritardo da piu' di 30 giorni: recruiter sospeso, candidatura intatta; inviato l'esito, riattivato da solo."""
    from datetime import UTC, datetime

    def parse(v: str) -> datetime:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)

    with TestClient(app) as c:
        adm = _admin_token()
        rec = register(c, "rec3@test.it", "recruiter")
        cand = register(c, "cand3@test.it", "candidate")
        job = c.post(f"{API}/jobs", headers=auth(rec), json={
            "title": "Data", "description": "x", "requirements": ["Python"], "active_days": 365}).json()
        app_id = c.post(f"{API}/jobs/{job['id']}/applications", headers=auth(cand),
                        files={"cv": ("cv.pdf", make_pdf("Giulia Bianchi esperta Python"), "application/pdf")},
                        data={"ai_consent": "true"}).json()["id"]
        detail = c.get(f"{API}/recruiter/applications/{app_id}", headers=auth(rec)).json()
        assert "Giulia Bianchi" not in detail["anonymized_cv"] and "Python" in detail["anonymized_cv"]
        do_interview(c, app_id, cand, "ok")
        live_at = parse(c.get(f"{API}/applications/{app_id}", headers=auth(cand)).json()["live_interview_at"])
        now = parse(c.get(f"{API}/system/clock").json()["now"])

        # Colloquio dal vivo fatto, esito non ancora inviato ma entro i 30 giorni: account attivo.
        c.post(f"{API}/system/clock/advance", headers=auth(adm), json={"days": (live_at - now).days + 10})
        assert c.get(f"{API}/auth/me", headers=auth(rec)).json()["blocked_at"] is None
        assert c.get(f"{API}/recruiter/overdue", headers=auth(rec)).json() == []

        # Oltre 30 giorni dal colloquio dal vivo: recruiter sospeso.
        c.post(f"{API}/system/clock/advance", headers=auth(adm), json={"days": 25})
        report = c.post(f"{API}/system/scheduler/run", headers=auth(adm)).json()
        me = c.get(f"{API}/auth/me", headers=auth(rec)).json()
        assert me["id"] in report["blocked_recruiters"] and me["blocked_at"]
        overdue = c.get(f"{API}/recruiter/overdue", headers=auth(rec)).json()
        assert [o["application_id"] for o in overdue] == [app_id] and overdue[0]["days_late"] > 30
        assert c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Nuovo", "description": "x"}).status_code == 403
        assert c.patch(f"{API}/jobs/{job['id']}", headers=auth(rec), json={"title": "Modificato"}).status_code == 403
        # Da sospeso non vede annunci, graduatorie e altri candidati: solo la candidatura in ritardo.
        assert c.get(f"{API}/recruiter/jobs", headers=auth(rec)).status_code == 403
        assert c.get(f"{API}/recruiter/jobs/{job['id']}/ranking", headers=auth(rec)).status_code == 403
        assert c.get(f"{API}/recruiter/applications/{app_id}", headers=auth(rec)).status_code == 200
        other = register(c, "cand3b@test.it", "candidate")
        new_id = c.post(f"{API}/jobs/{job['id']}/applications", headers=auth(other),
                        files={"cv": ("cv.pdf", make_pdf("esperto Python"), "application/pdf")},
                        data={"ai_consent": "true"}).json()["id"]
        assert c.get(f"{API}/recruiter/applications/{new_id}", headers=auth(rec)).status_code == 403
        assert me["id"] in [u["id"] for u in c.get(f"{API}/system/blocked-recruiters", headers=auth(adm)).json()]

        # La candidatura NON viene cancellata ne' fatta scadere.
        db = SessionLocal()
        from app.models import Application
        a = db.get(Application, uuid.UUID(app_id))
        assert a.status.value == "live_interview" and a.cv.encrypted_pdf is not None and a.data_purged_at is None
        db.close()
        assert job["id"] in [j["id"] for j in c.get(f"{API}/jobs").json()]  # annuncio non sospeso

        # Inviato l'esito in ritardo: riattivato in automatico.
        assert c.post(f"{API}/recruiter/applications/{app_id}/outcome", headers=auth(rec),
                      json={"decision": "not_selected", "feedback_text": "Profilo valido ma cerchiamo piu' esperienza"}).status_code == 204
        assert c.get(f"{API}/auth/me", headers=auth(rec)).json()["blocked_at"] is None
        assert c.get(f"{API}/recruiter/jobs", headers=auth(rec)).status_code == 200
        assert c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Nuovo", "description": "x"}).status_code == 201
        outbox = c.get(f"{API}/system/outbox", headers=auth(adm)).json()
        assert {"account_suspended", "account_reactivated"} <= {n["kind"] for n in outbox}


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
            do_interview(c, app_id, cand, answer)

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
