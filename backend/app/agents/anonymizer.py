"""Anonymizer a 3 livelli. Responsabile: Giuseppe.

Livello 1 (regole): nome del candidato (lo conosciamo dalla registrazione), e-mail, telefoni, URL, codice fiscale,
    indirizzi, CAP, citta', data e luogo di nascita, eta', nazionalita', stato civile. Le parole che rivelano il
    genere diventano neutre ("Laureata" -> "Laureato/a") invece di sparire.
Livello 2 (spaCy, modello it_core_news_sm): altri nomi di persona (es. referenze). Il modello piccolo scambia spesso
    competenze per nomi o luoghi ("Data Analyst", "NumPy"), quindi accettiamo solo cio' che contiene un nome di battesimo.
Livello 3 (Gemini): trova gli indizi rimasti (piccoli comuni, salute, religione, figli...).
    Gemini NON riscrive il CV: restituisce solo l'elenco dei frammenti da oscurare, che
    sostituiamo noi. Cosi' il testo non viene mai alterato o inventato dal modello.

Competenze, lingue, titoli di studio, atenei, aziende e date di lavoro restano sempre leggibili: servono alla valutazione.
Se il modello spaCy non e' installato o manca la chiave Gemini, il livello viene saltato
e non compare in `levels_applied`.
"""
import logging
import re
from collections import Counter
from datetime import date
from functools import lru_cache

from pydantic import BaseModel, Field

from .anonymizer_data import FEMALE_TRICE, FIRST_NAMES, GENDERED_STEMS, GENDERED_STEMS_E, PLACES
from .contracts import AnonymizerInput, AnonymizerOutput, RemovedEntity

log = logging.getLogger(__name__)

_MESI = "gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"
_CAP_WORD = r"[A-ZÀ-Ý][\w'’.]*"
_NAME = rf"{_CAP_WORD}(?:[ \t]+(?:(?:d[aeiu]|del|dei|degli|delle|della|dell'|di|e|la|lo|San|Santa)[ \t]+)*{_CAP_WORD}){{0,4}}"

_SIMPLE: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]*\w")),
    ("URL", re.compile(r"https?://\S+|www\.\S+|(?:linkedin|github|facebook|instagram)\.com/\S+", re.I)),
    ("OTHER", re.compile(r"\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b")),  # codice fiscale
    # "Via dei Mercanti 40/B", "P.zza Garibaldi, n. 3"
    ("ADDRESS", re.compile(rf"\b(?:Via|Viale|V\.le|Piazza|P\.zza|Piazzale|Vicolo|Vico|Contrada|C\.da|Lungomare|Traversa|VIA|VIALE|PIAZZA)[ \t]+"
                           rf"(?:(?:d[aei]|del|dei|degli|delle|della|dell'|di)[ \t]*)?{_NAME}(?:[ \t]*,?[ \t]*(?:n\.?[ \t]*|n°[ \t]*)?\d{{1,4}}(?:[ \t]*/?[A-Za-z]\b)?)?")),
    # "Corso Umberto I, 22" si', "Corso Python 40 ore" o "Corso Excel 2023" no
    ("ADDRESS", re.compile(rf"\b(?:Corso|C\.so|Largo|Strada|Salita)[ \t]+{_NAME}[ \t]*,?[ \t]*(?:n\.?[ \t]*)?\d{{1,3}}(?:/?[A-Z]\b)?(?![\d/.]|[ \t]*(?:ore|h|cfu|giorni|mesi|crediti)\b)")),
    ("NATIONALITY", re.compile(r"(?<=\b)(?:nazionalit[aà]|cittadinanza)[ \t]*:?[ \t]*[A-Za-zà-ý]+", re.I)),
    ("OTHER", re.compile(r"\bstato civile[ \t]*:?[ \t]*[A-Za-zà-ý/]+|\b(?:coniugat[oa]|sposat[oa]|nubile|celibe|divorziat[oa]|vedov[oa])\b", re.I)),
    ("GENDER", re.compile(r"\b(?:sesso|genere)[ \t]*:[ \t]*\w+", re.I)),
    ("DATE_OF_BIRTH", re.compile(r"\bet[aà][ \t]*:?[ \t]*\d{2}\b(?:[ \t]*anni)?|\b\d{2}enne\b", re.I)),
    # "Ho 25 anni" si', "10 anni di esperienza" no
    ("DATE_OF_BIRTH", re.compile(r"\b(?<=ho )\d{2} anni\b(?! di| d'| nel| in| come)|(?<=ragazza di )\d{2} anni\b|(?<=ragazzo di )\d{2} anni\b", re.I)),
]

_DATE = rf"\d{{1,2}}[/.-]\d{{1,2}}[/.-](?:19|20)\d{{2}}|\d{{1,2}}°?[ \t]+(?:{_MESI})[ \t]+(?:19|20)\d{{2}}"
_DATE_RE = re.compile(rf"\b(?:{_DATE})\b", re.I)
_RANGE_BEFORE = re.compile(rf"(?:\b(?:dal|al|da|a|fino al)|(?:{_DATE})[ \t]*[-–—])[ \t]*$", re.I)
_RANGE_AFTER = re.compile(r"^[ \t]*(?:[-–—]|al\b|ad oggi|a oggi|a[ \t]+\d)", re.I)
_BIRTH_BEFORE = re.compile(r"(?:\bnat[oa]\b|nascita|birth)[^\n]{0,60}$", re.I)
_BIRTH_YEAR = re.compile(r"(\b(?:nat[oa]|nascita)\b[^\n]{0,40}?\b)(?:19|20)\d{2}\b", re.I)
# Anche spezzato su due righe, come capita nel testo estratto dai PDF
_PHONE = re.compile(
    r"(?<![\w.,/])(?:(?:\+|00)\d{1,3}(?:[ .()/\n-]{0,2}\d){6,12}|\(?0\d{1,3}\)?(?:[ ./\n-]?\d){5,8}|3\d{2}(?:[ ./\n-]?\d){6,7})(?![\w])"
)
_BIRTH_PLACE = re.compile(rf"\b([Nn]at[oa]|[Rr]esidente|[Dd]omiciliat[oa]|[Rr]esidenza|[Dd]omicilio|[Ll]uogo di nascita)([ \t]*:[ \t]*|[ \t]+(?:a|ad|in|presso)[ \t]+)(?!\[){_NAME}")
_PLACE_RE = re.compile(rf"(?<![\w'’])(?:{PLACES})(?!\w)(?:[ \t]*\([A-Z]{{2}}\))?")
_POSTCODE = re.compile(r"(\[ADDRESS\][ \t]*[,·|-]?[ \t]*)\d{5}\b|\b\d{5}(?=[ \t]+\[ADDRESS\])")
_UNIVERSITY = re.compile(r"(?:Universit[aà]|Politecnico|Accademia|Ateneo|Conservatorio)[^,;()\n]*", re.I)
_GENDERED = re.compile(rf"\b({GENDERED_STEMS})[oa]\b(?!/)", re.I)
_GENDERED_E = re.compile(rf"\b({GENDERED_STEMS_E})[ea]\b(?!/)", re.I)
_FEMALE_TRICE = re.compile(rf"\b({FEMALE_TRICE})trice\b", re.I)
_NATIVE = re.compile(r"\b(?:madrelingua|lingua madre|madre lingua|native speaker|mother tongue|nativ[oa])\b", re.I)


@lru_cache
def _nlp():
    try:
        import spacy

        return spacy.load("it_core_news_sm")
    except Exception as e:  # noqa: BLE001
        log.warning("spaCy non disponibile, livello 2 saltato: %s", e)
        return None


def _words(fragment: str) -> re.Pattern[str]:
    """Cerca il frammento solo come parola intera: "Ana" non deve toccare "Analisi"."""
    parts = (re.escape(w) for w in fragment.split())
    return re.compile(r"(?<!\w)" + r"\s+".join(parts) + r"(?!\w)")


def _hide_known_names(text: str, names: list[str], keep: set[str], removed: Counter[str]) -> str:
    for name in names:
        words = [w for w in name.split() if len(w) >= 3 and w.lower() not in keep]
        whole = name.split()
        fragments = [" ".join(whole), " ".join(reversed(whole))] if len(whole) > 1 else []
        for f in [*fragments, *words]:
            for variant in dict.fromkeys([f, f.title(), f.upper()]):  # non in minuscolo: "rosa", "felice" sono parole comuni
                text, n = _words(variant).subn("[PERSON]", text)
                removed["PERSON"] += n
    return re.sub(r"\[PERSON\](?:[ \t]+\[PERSON\])+", "[PERSON]", text)


def _hide_birth_dates(text: str, removed: Counter[str]) -> str:
    def repl(m: re.Match[str]) -> str:
        before, after = text[max(0, m.start() - 80) : m.start()], text[m.end() : m.end() + 15]
        if not _BIRTH_BEFORE.search(before):
            in_range = _RANGE_BEFORE.search(before) or _RANGE_AFTER.search(after)
            if in_range or int(m.group()[-4:]) > date.today().year - 15:
                return m.group()  # periodo di lavoro o data troppo recente per una nascita
        removed["DATE_OF_BIRTH"] += 1
        return "[DATE_OF_BIRTH]"

    return _DATE_RE.sub(repl, text)


def _hide_phones(text: str, removed: Counter[str]) -> str:
    def repl(m: re.Match[str]) -> str:
        if _DATE_RE.search(m.group()) or re.fullmatch(r"\d{1,3}(?:\.\d{3})+", m.group()):
            return m.group()  # date e numeri grandi (300.000.000)
        removed["PHONE"] += 1
        return "[PHONE]"

    return _PHONE.sub(repl, text)


def _hide_places(text: str, keep: set[str], removed: Counter[str]) -> str:
    def birth(m: re.Match[str]) -> str:
        removed["ADDRESS"] += 1
        return f"{m.group(1)}{m.group(2)}[ADDRESS]"

    text = _BIRTH_PLACE.sub(birth, text)
    protected = [m.span() for m in _UNIVERSITY.finditer(text)]

    def place(m: re.Match[str]) -> str:
        if m.group().lower() in keep or any(a <= m.start() < b for a, b in protected):
            return m.group()
        removed["ADDRESS"] += 1
        return "[ADDRESS]"

    text = _PLACE_RE.sub(place, text)
    text = _POSTCODE.sub(lambda m: m.group(1) or "", text)
    # "[ADDRESS], [ADDRESS]" -> un solo segnaposto
    return re.sub(r"\[ADDRESS\](?:[ \t]*[,-]?[ \t]*\[ADDRESS\])+", "[ADDRESS]", text)


def _neutral_gender(text: str, removed: Counter[str]) -> str:
    text, n = _GENDERED.subn(r"\1o/a", text)
    text, m = _GENDERED_E.subn(r"\1e/a", text)
    text, k = _FEMALE_TRICE.subn(r"\1tore", text)
    removed["GENDER"] += n + m + k
    return text


def level_rules(text: str, removed: Counter[str], keep: set[str], names: list[str]) -> str:
    for label, pattern in _SIMPLE[:3]:  # e-mail, URL e codice fiscale prima del nome, che spesso contengono
        text, n = pattern.subn(f"[{label}]", text)
        removed[label] += n
    for label, pattern in _SIMPLE[3:5]:  # "Via Mario Rossi 3" e' un indirizzo, non una persona
        text, n = pattern.subn(f"[{label}]", text)
        removed[label] += n
    text = _hide_known_names(text, names, keep, removed)
    for label, pattern in _SIMPLE[5:]:
        text, n = pattern.subn(f"[{label}]", text)
        removed[label] += n
    text = _hide_birth_dates(text, removed)
    text, n = _BIRTH_YEAR.subn(r"\1[DATE_OF_BIRTH]", text)
    removed["DATE_OF_BIRTH"] += n
    text = _hide_phones(text, removed)
    text = _hide_places(text, keep, removed)
    text, n = _NATIVE.subn("C2", text)  # il livello di lingua resta, l'origine no
    removed["NATIONALITY"] += n
    return _neutral_gender(text, removed)


def level_spacy(text: str, removed: Counter[str], keep: set[str]) -> str | None:
    nlp = _nlp()
    if nlp is None:
        return None
    # Sostituisco dalla fine verso l'inizio per non spostare gli indici.
    for ent in reversed(nlp(text).ents):
        words = ent.text.split()
        if ent.label_ != "PER" or "[" in ent.text or "]" in ent.text or ent.text.strip().lower() in keep:
            continue
        if len(words) < 2 or not all(w[:1].isupper() for w in words) or not any(w.lower() in FIRST_NAMES for w in words):
            continue
        text = text[: ent.start_char] + "[PERSON]" + text[ent.end_char :]
        removed["PERSON"] += 1
    return text


class _LlmFinding(BaseModel):
    text: str = Field(description="Frammento ESATTO del CV da oscurare, copiato carattere per carattere")
    type: str = Field(description="PERSON, GENDER, NATIONALITY, DATE_OF_BIRTH, ADDRESS, PHOTO o OTHER")


class _LlmFindings(BaseModel):
    findings: list[_LlmFinding]


_LLM_SYSTEM = (
    "Sei un revisore privacy. Il CV è già in parte anonimizzato: i segnaposto tra parentesi quadre sono a posto. "
    "Trova SOLO i frammenti che rivelano ancora chi è la persona o una sua caratteristica protetta:\n"
    "- PERSON: nomi e cognomi di persone, anche referenze\n"
    "- ADDRESS: vie, CAP, comuni, quartieri\n"
    "- DATE_OF_BIRTH: età o data di nascita\n"
    "- NATIONALITY: nazionalità, cittadinanza, origine\n"
    "- GENDER: solo riferimenti espliciti come 'madre di', 'servizio militare', 'squadra femminile'\n"
    "- OTHER: stato civile, figli, religione, salute, disabilità, politica, orientamento sessuale\n"
    "NON segnalare mai: competenze, strumenti e tecnologie, ruoli e professioni, aziende, scuole, atenei e titoli di "
    "studio, lingue conosciute e loro livello, voti, numeri, date e durate di studio o lavoro, titoli delle sezioni. "
    "Copia ogni frammento esattamente come appare, il più corto possibile, senza segnaposto. "
    "Se non c'è nulla restituisci un elenco vuoto."
)
_LLM_TYPES = {"PERSON", "GENDER", "NATIONALITY", "DATE_OF_BIRTH", "ADDRESS", "PHOTO", "OTHER"}


def level_llm(text: str, removed: Counter[str], keep_terms: list[str]) -> str | None:
    from . import registry

    if registry.use_fakes():
        return None
    from .gemini_client import GeminiError, generate_json

    try:
        res = generate_json(_LLM_SYSTEM, f"CV:\n{text}", _LlmFindings)
    except GeminiError as e:
        log.warning("Livello Gemini saltato: %s", e)
        return None
    keep = {k.lower() for k in keep_terms}
    for f in res.findings:
        frag = f.text.strip(" .,;:()[]\n")
        if len(frag) < 3 or "[" in frag or "]" in frag or f.type not in _LLM_TYPES:
            continue
        if any(_words(k).search(frag.lower()) for k in keep) or _UNIVERSITY.search(frag):
            continue  # competenza dell'annuncio o ateneo: non si oscura mai
        text, n = _words(frag).subn(f"[{f.type}]", text)  # n = 0 se il frammento e' inventato
        removed[f.type] += n
    return text


class RegexSpacyLlmAnonymizer:
    def run(self, data: AnonymizerInput) -> AnonymizerOutput:
        removed: Counter[str] = Counter()
        levels = ["regex"]
        keep = {k.lower() for k in data.keep_terms}
        text = level_rules(data.raw_text, removed, keep, data.known_names)
        if (t := level_spacy(text, removed, keep)) is not None:
            text, levels = t, levels + ["spacy"]
        if (t := level_llm(text, removed, data.keep_terms)) is not None:
            text, levels = t, levels + ["llm"]
        return AnonymizerOutput(
            anonymized_text=text,
            removed=[RemovedEntity(type=k, count=v) for k, v in removed.items() if v],  # type: ignore[arg-type]
            levels_applied=levels,  # type: ignore[arg-type]
        )
