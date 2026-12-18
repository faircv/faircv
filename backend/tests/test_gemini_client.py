"""Gemini simulato: riprova se sovraccarico, passa all'altro modello, gestisce il livello di ragionamento."""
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
            return SimpleNamespace(text=step)

    monkeypatch.setattr(g, "_client", SimpleNamespace(models=Models()))
    monkeypatch.setattr(g, "_sleep", lambda s: None)
    g._ThinkingState.unsupported.clear()
    return calls, script


def test_retries_when_overloaded(fake_gemini):
    calls, script = fake_gemini
    script += [errors.ServerError(503, OVERLOADED), errors.ServerError(503, OVERLOADED)]
    assert g.generate_json("s", "p", ScreenerOutput).score == 80
    assert [m for m, _ in calls] == [get_settings().gemini_model] * 3


def test_falls_back_to_other_model(fake_gemini):
    calls, script = fake_gemini
    script += [errors.ServerError(503, OVERLOADED)] * 4
    assert g.generate_json("s", "p", ScreenerOutput, fast=True).score == 80
    s = get_settings()
    assert [m for m, _ in calls] == [s.gemini_fast_model] * 4 + [s.gemini_model]


def test_unsupported_thinking_level(fake_gemini):
    calls, script = fake_gemini
    script += [errors.ClientError(400, {"error": {"message": "thinking_level is not supported", "status": "INVALID_ARGUMENT"}})]
    g.generate_json("s", "p", ScreenerOutput)
    g.generate_json("s", "p", ScreenerOutput)
    assert calls[0][1] is not None and calls[1][1] is None and calls[2][1] is None


def test_non_transient_error_is_raised(fake_gemini):
    _, script = fake_gemini
    script += [errors.ClientError(400, {"error": {"message": "API key not valid", "status": "INVALID_ARGUMENT"}})]
    with pytest.raises(errors.ClientError):
        g.generate_json("s", "p", ScreenerOutput)
