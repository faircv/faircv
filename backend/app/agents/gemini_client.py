"""Client Gemini condiviso: output JSON validato con Pydantic e retry se non valido."""
import logging
import time
from typing import TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from ..config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class GeminiError(RuntimeError):
    pass


_client: genai.Client | None = None


def client() -> genai.Client:
    global _client
    if _client is None:
        key = get_settings().gemini_api_key
        if not key:
            raise GeminiError("GEMINI_API_KEY mancante nel file .env")
        _client = genai.Client(api_key=key)
    return _client


def _config(system: str, schema: type[BaseModel], thinking: str | None) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_schema=schema,
        temperature=0.2,
        thinking_config=types.ThinkingConfig(thinking_level=thinking) if thinking else None,
    )


# Errori temporanei lato Google (server sovraccarico, troppe richieste): conviene aspettare e riprovare.
_TRANSIENT_CODES = {429, 500, 503, 504}
_BACKOFF_SECONDS = (2, 5, 10)
_sleep = time.sleep  # sostituibile nei test


def _is_transient(e: Exception) -> bool:
    return isinstance(e, genai_errors.APIError) and getattr(e, "code", None) in _TRANSIENT_CODES


class _ThinkingState:
    """Ricorda per ogni modello se accetta GEMINI_THINKING_LEVEL."""

    unsupported: set[str] = set()


def _call(model: str, system: str, prompt: str, schema: type[BaseModel]):
    thinking = get_settings().gemini_thinking_level or None
    if model in _ThinkingState.unsupported:
        thinking = None
    try:
        return client().models.generate_content(model=model, contents=prompt, config=_config(system, schema, thinking))
    except genai_errors.ClientError as e:
        if thinking and "thinking" in str(e).lower():
            # Il modello non accetta questo livello di ragionamento: riprovo con quello predefinito.
            log.warning("%s non supporta thinking_level=%s, uso il predefinito", model, thinking)
            _ThinkingState.unsupported.add(model)
            return client().models.generate_content(model=model, contents=prompt, config=_config(system, schema, None))
        raise


def _call_resilient(models: list[str], system: str, prompt: str, schema: type[BaseModel]):
    """Prova ogni modello fino a len(_BACKOFF_SECONDS)+1 volte se Google e' sovraccarico, poi passa al successivo."""
    last: Exception | None = None
    for model in models:
        for attempt in range(len(_BACKOFF_SECONDS) + 1):
            t0 = time.perf_counter()
            try:
                resp = _call(model, system, prompt, schema)
                log.info("Gemini %s -> %s in %.1fs", model, schema.__name__, time.perf_counter() - t0)
                return resp
            except Exception as e:  # noqa: BLE001
                if not _is_transient(e):
                    raise
                last = e
                if attempt < len(_BACKOFF_SECONDS):
                    wait = _BACKOFF_SECONDS[attempt]
                    log.warning("Gemini %s sovraccarico (%s), riprovo tra %ss", model, getattr(e, "code", "?"), wait)
                    _sleep(wait)
        log.warning("Gemini %s ancora non disponibile, provo il modello successivo", model)
    assert last is not None
    raise last


def generate_json(system: str, prompt: str, schema: type[T], retries: int = 1, fast: bool = False) -> T:
    """Chiede a Gemini una risposta conforme a `schema`; riprova fino a `retries` volte se il JSON non e' valido.

    fast=True usa GEMINI_FAST_MODEL (Flash-Lite): molto piu' rapido, adatto ai compiti semplici
    (anonimizzazione, domande del colloquio). Il ragionamento e' limitato da GEMINI_THINKING_LEVEL.
    Se Google risponde "sovraccarico" (503/429) aspetta e riprova, poi passa all'altro modello.
    """
    s = get_settings()
    models = [s.gemini_fast_model, s.gemini_model] if fast else [s.gemini_model, s.gemini_fast_model]
    models = list(dict.fromkeys(m for m in models if m))  # senza doppioni
    last_err: Exception | None = None
    for attempt in range(1, retries + 2):
        resp = _call_resilient(models, system, prompt, schema)
        try:
            return schema.model_validate_json(resp.text or "")
        except (ValidationError, ValueError) as e:
            log.warning("Risposta Gemini non valida (tentativo %s): %s", attempt, e)
            last_err = e
    raise GeminiError(f"Gemini non ha prodotto un JSON valido: {last_err}")
