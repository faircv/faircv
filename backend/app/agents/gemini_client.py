"""Client Gemini condiviso: output JSON validato con Pydantic, pensato per rispondere in pochi secondi.

Come si tengono bassi i tempi:
- si usa GEMINI_FAST_MODEL (Flash-Lite) per tutti i compiti; gli altri modelli sono riserve;
- se una richiesta non risponde entro HEDGE_SECONDS ne parte un'altra in parallelo con il modello di riserva
  e vince la prima risposta valida (i tempi di Gemini sono molto variabili da una richiesta all'altra);
- se un modello e' sovraccarico (503/429) si passa subito a quello successivo, senza lunghe attese.
"""
import logging
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import TypeVar

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from ..config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

HEDGE_SECONDS = 3.0  # dopo quanto parte la richiesta parallela
REQUEST_TIMEOUT_SECONDS = 20  # oltre, la singola richiesta viene abbandonata
MAX_PARALLEL = 3  # richieste contemporanee per la stessa domanda
# Pausa prima di ripartire con un nuovo giro di modelli, se quello precedente e' fallito per intero.
_ROUND_PAUSES = (0, 0.5, 3)
_TRANSIENT_CODES = {429, 500, 503, 504}
_sleep = time.sleep  # sostituibile nei test
_pool = ThreadPoolExecutor(max_workers=24, thread_name_prefix="gemini")


class GeminiError(RuntimeError):
    pass


_client: genai.Client | None = None


def client() -> genai.Client:
    global _client
    if _client is None:
        key = get_settings().gemini_api_key
        if not key:
            raise GeminiError("GEMINI_API_KEY mancante nel file .env")
        _client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_SECONDS * 1000))
    return _client


def _config(system: str, schema: type[BaseModel], thinking: str | None) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_schema=schema,
        temperature=0.2,
        thinking_config=types.ThinkingConfig(thinking_level=thinking) if thinking else None,
    )


def _is_transient(e: Exception) -> bool:
    """Errori per cui conviene riprovare: Google sovraccarico, rete lenta, JSON non valido."""
    if isinstance(e, genai_errors.APIError):
        return getattr(e, "code", None) in _TRANSIENT_CODES
    return isinstance(e, (httpx.TransportError, ValidationError))


# Livelli di ragionamento che un modello ha rifiutato: (modello, livello)
_unsupported_thinking: set[tuple[str, str]] = set()


def _call(model: str, system: str, prompt: str, schema: type[T]) -> T:
    """Una singola richiesta. Se il modello non accetta GEMINI_THINKING_LEVEL prova "low", poi il predefinito."""
    t0 = time.perf_counter()
    for level in dict.fromkeys([get_settings().gemini_thinking_level or None, "low", None]):
        if level and (model, level) in _unsupported_thinking:
            continue
        try:
            resp = client().models.generate_content(model=model, contents=prompt, config=_config(system, schema, level))
        except genai_errors.ClientError as e:
            if level and "thinking" in str(e).lower():
                log.warning("%s non supporta thinking_level=%s", model, level)
                _unsupported_thinking.add((model, level))
                continue
            raise
        out = schema.model_validate_json(resp.text or "")
        log.info("Gemini %s -> %s in %.1fs", model, schema.__name__, time.perf_counter() - t0)
        return out
    raise GeminiError(f"{model}: nessun livello di ragionamento accettato")


def generate_json(system: str, prompt: str, schema: type[T]) -> T:
    """Chiede a Gemini una risposta conforme a `schema` e ritorna la prima risposta valida."""
    s = get_settings()
    models = list(dict.fromkeys(m for m in (s.gemini_fast_model, s.gemini_fast_backup_model, s.gemini_model) if m))
    attempts = [(m, pause if i == 0 else 0) for pause in _ROUND_PAUSES for i, m in enumerate(models)]

    running: set[Future] = set()
    started = 0
    last: BaseException | None = None

    def start() -> None:
        nonlocal started
        running.add(_pool.submit(_call, attempts[started][0], system, prompt, schema))
        started += 1

    start()
    patience = HEDGE_SECONDS  # quanto aspettare prima di affiancare un'altra richiesta
    while running:
        can_start = started < len(attempts)
        hedge = patience if can_start and len(running) < MAX_PARALLEL else None
        patience = HEDGE_SECONDS
        done, running = wait(running, timeout=hedge, return_when=FIRST_COMPLETED)
        if not done:
            log.info("Gemini lento, avvio una richiesta parallela (%s)", attempts[started][0])
            start()
            continue
        for f in done:
            err = f.exception()
            if err is None:
                return f.result()
            if not _is_transient(err):
                raise err
            log.warning("Gemini, tentativo fallito: %s", str(err)[:150])
            last = err
        if started < len(attempts):
            pause = attempts[started][1]
            if not pause:
                start()
            elif not running:
                _sleep(pause)
                start()
            else:
                patience = pause
    if isinstance(last, ValidationError):
        raise GeminiError(f"Gemini non ha prodotto un JSON valido: {last}")
    assert last is not None
    raise last
