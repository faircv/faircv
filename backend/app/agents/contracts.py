"""Contratto tra backend (orchestratore) e i tre agenti AI.

Ogni agente riceve un input Pydantic e restituisce un output Pydantic validato.
Gli output dello Screener e dell'Interviewer sono anche lo schema JSON che chiediamo a Gemini
(structured output), quindi un JSON malformato viene scartato e si riprova (vedi gemini_client).
"""
from typing import Literal, Protocol

from pydantic import BaseModel, Field


class JobContext(BaseModel):
    title: str
    description: str
    requirements: list[str]
    nice_to_have: list[str] = []


# ---------- Anonymizer ----------
class AnonymizerInput(BaseModel):
    raw_text: str
    keep_terms: list[str] = Field([], description="Competenze dell'annuncio da non oscurare mai")
    known_names: list[str] = Field([], description="Nome del candidato, gia' noto dalla registrazione")


class RemovedEntity(BaseModel):
    type: Literal["PERSON", "EMAIL", "PHONE", "ADDRESS", "DATE_OF_BIRTH", "PHOTO", "GENDER", "NATIONALITY", "URL", "OTHER"]
    count: int


class AnonymizerOutput(BaseModel):
    anonymized_text: str
    removed: list[RemovedEntity]
    levels_applied: list[Literal["regex", "spacy", "llm"]]


# ---------- Screener ----------
class ScreenerInput(BaseModel):
    job: JobContext
    anonymized_cv: str
    threshold: int = Field(ge=0, le=100)


class ScreenerOutput(BaseModel):
    score: int = Field(ge=0, le=100, description="Aderenza del CV ai requisiti, 0-100")
    matched_requirements: list[str]
    missing_requirements: list[str]
    rationale: str = Field(description="Motivazione per il recruiter, senza dati personali")
    candidate_feedback: str = Field(description="Feedback costruttivo da inviare al candidato")


# ---------- Interviewer ----------
class ChatTurn(BaseModel):
    sender: Literal["interviewer", "candidate"]
    content: str = Field(description="Vuoto se il candidato non ha risposto in tempo")
    score: int | None = None  # solo risposte gia' valutate
    feedback: str | None = None


class InterviewerInput(BaseModel):
    job: JobContext
    anonymized_cv: str
    history: list[ChatTurn]
    max_questions: int


class AnswerReview(BaseModel):
    score: int = Field(ge=0, le=100)
    feedback: str = Field(description="Commento alla singola risposta, mostrato subito al candidato")


class InterviewEvaluation(BaseModel):
    score: int = Field(ge=0, le=100, description="Media pesata delle risposte (vedi interview_plan.py)")
    strengths: list[str]
    weaknesses: list[str]
    summary: str = Field(description="Sintesi per il recruiter")
    candidate_feedback: str = Field(
        description="Feedback costruttivo e rispettoso per il candidato, in seconda persona: cosa e' andato bene e cosa migliorare"
    )


class InterviewerOutput(BaseModel):
    message: str = Field(description="Prossima domanda, oppure messaggio di chiusura")
    is_final: bool = Field(description="True quando il colloquio e' concluso")
    review: AnswerReview | None = Field(None, description="Valutazione dell'ultima risposta; assente alla prima domanda")
    evaluation: InterviewEvaluation | None = Field(None, description="Presente solo se is_final")


# ---------- Interfacce ----------
class Anonymizer(Protocol):
    def run(self, data: AnonymizerInput) -> AnonymizerOutput: ...


class Screener(Protocol):
    def run(self, data: ScreenerInput) -> ScreenerOutput: ...


class Interviewer(Protocol):
    def run(self, data: InterviewerInput) -> InterviewerOutput: ...
