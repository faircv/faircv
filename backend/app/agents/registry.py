"""Sceglie gli agenti veri (Gemini) o quelli finti se manca la chiave."""
from ..config import get_settings
from .anonymizer import RegexSpacyLlmAnonymizer
from .contracts import Anonymizer, Interviewer, Screener
from .fakes import FakeInterviewer, FakeScreener


def use_fakes() -> bool:
    return not get_settings().gemini_api_key or get_settings().gemini_api_key.startswith("incolla")


def anonymizer() -> Anonymizer:
    return RegexSpacyLlmAnonymizer()


def screener() -> Screener:
    if use_fakes():
        return FakeScreener()
    from .screener import GeminiScreener

    return GeminiScreener()


def interviewer() -> Interviewer:
    if use_fakes():
        return FakeInterviewer()
    from .interviewer import GeminiInterviewer

    return GeminiInterviewer()


def model_name() -> str:
    return "fake" if use_fakes() else get_settings().gemini_fast_model
