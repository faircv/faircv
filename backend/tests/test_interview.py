"""Colloquio AI: 5 domande con timer, commento a ogni risposta, ripresa dopo il ricaricamento della pagina."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents import interviewer as gemini_interviewer
from app.agents import registry
from app.agents.contracts import ChatTurn, InterviewerInput, JobContext
from app.agents.fakes import FakeInterviewer
from app.agents.interview_plan import LEVELS, final_score, seconds_for
from app.db import SessionLocal
from app.main import app
from app.models import InterviewMessage
from tests.test_flow import API, auth, do_interview, make_pdf, register

_n = iter(range(1000))


@pytest.fixture
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture
def cand(c):
    """Candidatura pronta per il colloquio: (token del candidato, id candidatura, token del recruiter)."""
    i = next(_n)
    rec, tok = register(c, f"rec_i{i}@test.it", "recruiter"), register(c, f"cand_i{i}@test.it", "candidate")
    job = c.post(f"{API}/jobs", headers=auth(rec), json={"title": "Dev", "description": "x", "requirements": ["Python"]}).json()
    app_id = c.post(f"{API}/jobs/{job['id']}/applications", headers=auth(tok),
                    files={"cv": ("cv.pdf", make_pdf("Python"), "application/pdf")}, data={"ai_consent": "true"}).json()["id"]
    return tok, app_id, rec


def ws_url(cand) -> str:
    return f"{API}/ws/interview/{cand[1]}?token={cand[0]}"


def until(ws, kind: str) -> dict:
    while (m := ws.receive_json())["type"] != kind:
        assert m["type"] != "error", m
    return m


def expire_question(seconds_ago: float) -> None:
    db = SessionLocal()
    q = db.scalars(select(InterviewMessage).where(InterviewMessage.expires_at.is_not(None))
                   .order_by(InterviewMessage.created_at.desc())).first()
    q.expires_at = datetime.now(UTC) - timedelta(seconds=seconds_ago)
    db.commit()
    db.close()


def test_five_questions_with_growing_time_and_feedback_on_each_answer(c, cand):
    seen = do_interview(c, cand[1], cand[0])
    questions = [m for m in seen if m["type"] == "question"]
    assert [q["number"] for q in questions] == [1, 2, 3, 4, 5]
    assert [q["label"] for q in questions] == [lv.label for lv in LEVELS]
    times = [q["seconds"] for q in questions]
    assert times == sorted(times) and times[0] < times[-1]
    assert sum(m["type"] == "feedback" for m in seen) == 5
    assert seen[-1]["interview"]["evaluation"]["candidate_feedback"]
    assert "score" not in str(seen)  # il candidato non vede i punteggi

    mine = c.get(f"{API}/applications/{cand[1]}/interview", headers=auth(cand[0])).json()
    assert len([m for m in mine["messages"] if m["feedback"]]) == 5 and "score" not in str(mine)
    detail = c.get(f"{API}/recruiter/applications/{cand[1]}", headers=auth(cand[2])).json()
    assert [m["score"] for m in detail["interview_transcript"] if m["sender"] == "candidate"] == [70] * 5


def test_reload_shows_old_messages_and_does_not_restart_the_timer(c, cand):
    with c.websocket_connect(ws_url(cand)) as ws:
        q1 = until(ws, "question")
        ws.send_json({"type": "answer", "question_id": q1["id"], "content": "prima risposta"})
        q2 = until(ws, "question")
    expire_question(-20)  # restano 20 secondi
    with c.websocket_connect(ws_url(cand)) as ws:
        history = ws.receive_json()
        assert [m["content"] for m in history["messages"]] == [q1["content"], "prima risposta"]
        again = until(ws, "question")
        assert again["id"] == q2["id"] and again["seconds_left"] <= 20


def test_expired_question_becomes_empty_answer(c, cand):
    with c.websocket_connect(ws_url(cand)) as ws:
        q1 = until(ws, "question")
    expire_question(60)
    with c.websocket_connect(ws_url(cand)) as ws:
        q2 = until(ws, "question")
        assert q2["number"] == 2
        # Risposta in ritardo alla domanda 1: non deve valere per la 2.
        ws.send_json({"type": "answer", "question_id": q1["id"], "content": "in ritardo"})
        ws.send_json({"type": "answer", "question_id": q2["id"], "content": ""})  # vuota prima della scadenza: ignorata
        ws.send_json({"type": "answer", "question_id": q2["id"], "content": "ok"})
        until(ws, "question")
    msgs = c.get(f"{API}/applications/{cand[1]}/interview", headers=auth(cand[0])).json()["messages"]
    assert [m["content"] for m in msgs if m["sender"] == "candidate"] == ["", "ok"]


def test_server_moves_on_when_time_runs_out(c, cand, monkeypatch):
    from app.routers import interview

    monkeypatch.setattr(interview, "GRACE_SECONDS", 0)
    monkeypatch.setattr(interview, "seconds_for", lambda level: 1)
    with c.websocket_connect(ws_url(cand)) as ws:
        assert until(ws, "question")["number"] == 1
        assert until(ws, "question")["number"] == 2  # senza inviare nulla


def test_two_connections_do_not_duplicate_the_question(c, cand, monkeypatch):
    import time

    class Slow(FakeInterviewer):
        def run(self, data):
            time.sleep(0.4)
            return super().run(data)

    monkeypatch.setattr(registry, "interviewer", lambda: Slow())

    def first_question(_):
        with c.websocket_connect(ws_url(cand)) as ws:
            return until(ws, "question")["id"]

    with ThreadPoolExecutor(2) as pool:
        assert len(set(pool.map(first_question, range(2)))) == 1
    assert len(c.get(f"{API}/applications/{cand[1]}/interview", headers=auth(cand[0])).json()["messages"]) == 1


def test_ai_error_keeps_the_answer_and_resumes(c, cand, monkeypatch):
    class Broken:
        def run(self, data):
            raise RuntimeError("503 UNAVAILABLE high demand")

    with c.websocket_connect(ws_url(cand)) as ws:
        q = until(ws, "question")
        monkeypatch.setattr(registry, "interviewer", lambda: Broken())
        ws.send_json({"type": "answer", "question_id": q["id"], "content": "da non perdere"})
        while (m := ws.receive_json())["type"] != "error":
            pass
        assert m["retry"] and "sovraccarichi" in m["detail"]
    monkeypatch.setattr(registry, "interviewer", lambda: FakeInterviewer())
    with c.websocket_connect(ws_url(cand)) as ws:
        assert ws.receive_json()["messages"][-1]["content"] == "da non perdere"
        assert until(ws, "question")["number"] == 2


def test_reopening_a_finished_interview_shows_the_feedback(c, cand):
    do_interview(c, cand[1], cand[0])
    with c.websocket_connect(ws_url(cand)) as ws:
        assert len(ws.receive_json()["messages"]) == 10
        assert ws.receive_json()["interview"]["evaluation"]["strengths"] == ["chiarezza"]


def test_plan():
    assert [seconds_for(i) for i in range(1, 7)] == [90, 120, 150, 180, 210, 210]
    hard_wrong = [ChatTurn(sender="candidate", content="x", score=s) for s in (100, 100, 100, 100, 0)]
    easy_wrong = [ChatTurn(sender="candidate", content="x", score=s) for s in (0, 100, 100, 100, 100)]
    assert (final_score(hard_wrong), final_score(easy_wrong)) == (70, 90)


def test_missing_answer_always_scores_zero(monkeypatch):
    """Anche se Gemini desse punti, una risposta non arrivata vale 0."""
    monkeypatch.setattr(gemini_interviewer, "generate_json",
                        lambda system, prompt, schema: schema(score=90, feedback="ottimo", question="?"))
    out = gemini_interviewer.GeminiInterviewer().run(InterviewerInput(
        job=JobContext(title="t", description="d", requirements=[]), anonymized_cv="", max_questions=5,
        history=[ChatTurn(sender="interviewer", content="q"), ChatTurn(sender="candidate", content="")]))
    assert out.review.score == 0 and "tempo" in out.review.feedback
