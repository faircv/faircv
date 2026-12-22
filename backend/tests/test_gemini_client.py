"""Gemini simulato: sovraccarico, lentezza, JSON non valido, livello di ragionamento."""
import time
from types import SimpleNamespace

import pytest
from google.genai import errors

from app.agents import gemini_client as g
from app.agents.contracts import ScreenerOutput
from app.config import get_settings

OK = '{"score":80,"matched_requirements":[],"missing_requirements":[],"rationale":"r","candidate_feedback":"f"}'
OVERLOADED = {"error": {"code": 503, "message": "This model is currently experiencing high demand.", "status": "UNAVAILABLE"}}


@pytest.fixture
def fake_gemini(monkeypatch):
    calls: list[tuple[str, object]] = []
    script: list = []

    class Models:
        def generate_content(self, model, contents, config):
            calls.append((model, config.thinking_config))
            step = script.pop(0) if script else OK
            if isinstance(step, Exception):
                raise step
            if isinstance(step, float):
                time.sleep(step)
                step = OK
            return SimpleNamespace(text=step)

    monkeypatch.setattr(g, "_client", SimpleNamespace(models=Models()))
    monkeypatch.setattr(g, "_sleep", lambda s: None)
    g._unsupported_thinking.clear()
    return calls, script


def test_overloaded_model_falls_back_without_waiting(fake_gemini, monkeypatch):
    calls, script = fake_gemini
    monkeypatch.setattr(g, "_sleep", lambda s: pytest.fail("non deve aspettare"))
    script += [errors.ServerError(503, OVERLOADED), errors.ServerError(503, OVERLOADED)]
    assert g.generate_json("s", "p", ScreenerOutput).score == 80
    s = get_settings()
    assert [m for m, _ in calls] == [s.gemini_fast_model, s.gemini_fast_backup_model, s.gemini_model]


def test_gives_up_after_all_attempts(fake_gemini):
    calls, script = fake_gemini
    script += [errors.ServerError(503, OVERLOADED)] * 9
    with pytest.raises(errors.ServerError):
        g.generate_json("s", "p", ScreenerOutput)
    assert len(calls) == 9


def test_slow_request_is_overtaken_by_a_parallel_one(fake_gemini, monkeypatch):
    calls, script = fake_gemini
    monkeypatch.setattr(g, "HEDGE_SECONDS", 0.1)
    script += [2.0]  # la prima richiesta impiega 2 secondi, la seconda e' immediata
    t0 = time.perf_counter()
    assert g.generate_json("s", "p", ScreenerOutput).score == 80
    assert time.perf_counter() - t0 < 1 and len(calls) == 2


def test_invalid_json_is_retried(fake_gemini):
    calls, script = fake_gemini
    script += ['{"score": 500}']
    assert g.generate_json("s", "p", ScreenerOutput).score == 80
    assert len(calls) == 2


def test_unsupported_thinking_level(fake_gemini, monkeypatch):
    calls, script = fake_gemini
    monkeypatch.setattr(get_settings(), "gemini_thinking_level", "minimal")
    script += [errors.ClientError(400, {"error": {"message": "Thinking level MINIMAL is not supported", "status": "INVALID_ARGUMENT"}})]
    g.generate_json("s", "p", ScreenerOutput)
    g.generate_json("s", "p", ScreenerOutput)
    assert [t.thinking_level.value.lower() for _, t in calls] == ["minimal", "low", "low"]


def test_non_transient_error_is_raised(fake_gemini):
    _, script = fake_gemini
    script += [errors.ClientError(400, {"error": {"message": "API key not valid", "status": "INVALID_ARGUMENT"}})]
    with pytest.raises(errors.ClientError):
        g.generate_json("s", "p", ScreenerOutput)
