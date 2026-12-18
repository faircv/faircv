"""Anonymizer a 3 livelli. Responsabile: Giuseppe.

Livello 1 (regex): e-mail, telefoni, URL, date di nascita, codice fiscale.
Livello 2 (spaCy, modello it_core_news_sm): nomi di persona (PER) e luoghi (LOC).
Livello 3 (Gemini): trova gli indizi rimasti (genere, eta', nazionalita', stato civile...).
    Gemini NON riscrive il CV: restituisce solo l'elenco dei frammenti da oscurare, che
    sostituiamo noi. Cosi' il testo non viene mai alterato o inventato dal modello.

Se il modello spaCy non e' installato o manca la chiave Gemini, il livello viene saltato
e non compare in `levels_applied`.
"""
import logging
import re
from collections import Counter
from functools import lru_cache

from pydantic import BaseModel, Field

from .contracts import AnonymizerInput, AnonymizerOutput, RemovedEntity

log = logging.getLogger(__name__)

_MESI = "gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("URL", re.compile(r"https?://\S+|www\.\S+|linkedin\.com/\S+|github\.com/\S+", re.I)),
    ("OTHER", re.compile(r"\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b")),  # codice fiscale
    ("DATE_OF_BIRTH", re.compile(rf"\b\d{{1,2}}[/.-]\d{{1,2}}[/.-](?:19|20)\d{{2}}\b|\b\d{{1,2}}\s+(?:{_MESI})\s+(?:19|20)\d{{2}}\b", re.I)),
    ("PHONE", re.compile(r"(?<!\w)(?:\+?\d{2,3}[\s.-]?)?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\w)")),
    ("DATE_OF_BIRTH", re.compile(r"\b(?:et[aà]|age)\s*:?\s*\d{2}\b|\b\d{2}\s+anni\b", re.I)),
]

_SPACY_LABELS = {"PER": "PERSON", "LOC": "ADDRESS"}


@lru_cache
def _nlp():
    try:
        import spacy

        return spacy.load("it_core_news_sm")
    except Exception as e:  # noqa: BLE001
        log.warning("spaCy non disponibile, livello 2 saltato: %s", e)
        return None


def level_regex(text: str, removed: Counter[str]) -> str:
    for label, pattern in _PATTERNS:
        text, n = pattern.subn(f"[{label}]", text)
        removed[label] += n
    return text


def _keep(ent, text: str, keep: set[str]) -> bool:
    """True se l'entita' trovata da spaCy va lasciata nel testo (falso positivo probabile)."""
    span = ent.text.strip()
    if "[" in span or "]" in span or text[max(ent.start_char - 1, 0) : ent.start_char] == "[":
        return True  # tocca un segnaposto gia' inserito
    if span.lower() in keep or len(span) < 3 or (span.isupper() and len(span) <= 4):
        return True  # competenza dell'annuncio o sigla (CF, SQL...)
    if ent.label_ == "PER":
        # Il modello piccolo scambia per nomi parole come "Esperienza" o "Docker":
        # consideriamo persona solo 2+ parole con l'iniziale maiuscola (nome e cognome).
        words = span.split()
        return len(words) < 2 or not all(w[:1].isupper() for w in words)
    return False


def level_spacy(text: str, removed: Counter[str], keep: set[str]) -> str | None:
    nlp = _nlp()
    if nlp is None:
        return None
    doc = nlp(text)
    # Sostituisco dalla fine verso l'inizio per non spostare gli indici.
    for ent in reversed(doc.ents):
        label = _SPACY_LABELS.get(ent.label_)
        if label and not _keep(ent, text, keep):
            text = text[: ent.start_char] + f"[{label}]" + text[ent.end_char :]
            removed[label] += 1
    return text


class _LlmFinding(BaseModel):
    text: str = Field(description="Frammento ESATTO del CV da oscurare, copiato carattere per carattere")
    type: str = Field(description="PERSON, GENDER, NATIONALITY, DATE_OF_BIRTH, ADDRESS, PHOTO o OTHER")


class _LlmFindings(BaseModel):
    findings: list[_LlmFinding]


_LLM_SYSTEM = (
    "Sei un revisore privacy. Nel CV gia' parzialmente anonimizzato trova i frammenti che rivelano ancora "
    "identita' o caratteristiche protette: nomi, genere (es. 'nata', 'sposata', 'madre di'), eta', "
    "nazionalita' o origine, stato civile, religione, salute, riferimenti a foto. NON segnalare competenze, "
    "aziende, titoli di studio o date di lavoro. Copia ogni frammento esattamente come appare."
)
_LLM_TYPES = {"PERSON", "GENDER", "NATIONALITY", "DATE_OF_BIRTH", "ADDRESS", "PHOTO", "OTHER"}


def level_llm(text: str, removed: Counter[str], keep_terms: list[str]) -> str | None:
    from . import registry

    if registry.use_fakes():
        return None
    from .gemini_client import GeminiError, generate_json

    try:
        res = generate_json(_LLM_SYSTEM, f"CV:\n{text}", _LlmFindings, fast=True)
    except GeminiError as e:
        log.warning("Livello Gemini saltato: %s", e)
        return None
    for f in res.findings:
        frag = f.text.strip()
        if len(frag) < 3 or frag not in text or frag.lower() in {k.lower() for k in keep_terms}:
            continue  # ignoro frammenti inventati o troppo corti
        label = f.type if f.type in _LLM_TYPES else "OTHER"
        removed[label] += text.count(frag)
        text = text.replace(frag, f"[{label}]")
    return text


class RegexSpacyLlmAnonymizer:
    def run(self, data: AnonymizerInput) -> AnonymizerOutput:
        removed: Counter[str] = Counter()
        levels = ["regex"]
        text = level_regex(data.raw_text, removed)
        keep = {k.lower() for k in data.keep_terms}
        if (t := level_spacy(text, removed, keep)) is not None:
            text, levels = t, levels + ["spacy"]
        if (t := level_llm(text, removed, data.keep_terms)) is not None:
            text, levels = t, levels + ["llm"]
        return AnonymizerOutput(
            anonymized_text=text,
            removed=[RemovedEntity(type=k, count=v) for k, v in removed.items() if v],  # type: ignore[arg-type]
            levels_applied=levels,  # type: ignore[arg-type]
        )
