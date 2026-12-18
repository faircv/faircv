"""Agenti finti e deterministici: si usano nei test e quando GEMINI_API_KEY non e' impostata.

Permettono a frontend e backend di lavorare anche prima che gli agenti veri siano pronti.
"""
from .contracts import (
    InterviewerInput,
    InterviewerOutput,
    InterviewEvaluation,
    ScreenerInput,
    ScreenerOutput,
)


class FakeScreener:
    def run(self, data: ScreenerInput) -> ScreenerOutput:
        cv = data.anonymized_cv.lower()
        matched = [r for r in data.job.requirements if r.lower() in cv]
        missing = [r for r in data.job.requirements if r not in matched]
        score = round(100 * len(matched) / len(data.job.requirements)) if data.job.requirements else 50
        return ScreenerOutput(
            score=score,
            matched_requirements=matched,
            missing_requirements=missing,
            rationale=f"[FAKE] {len(matched)} requisiti su {len(data.job.requirements)} trovati nel CV.",
            candidate_feedback="[FAKE] Grazie per la candidatura. " + (f"Ti consigliamo di approfondire: {', '.join(missing)}." if missing else ""),
        )


class FakeInterviewer:
    def run(self, data: InterviewerInput) -> InterviewerOutput:
        asked = sum(1 for t in data.history if t.sender == "interviewer")
        if asked >= data.max_questions:
            # Punteggio basso se il candidato risponde "non so", altrimenti 70.
            answers = " ".join(t.content.lower() for t in data.history if t.sender == "candidate")
            score = 20 if "non so" in answers else 70
            return InterviewerOutput(
                message="[FAKE] Grazie, il colloquio e' concluso.",
                is_final=True,
                evaluation=InterviewEvaluation(
                    score=score, strengths=["chiarezza"], weaknesses=[], summary="[FAKE] valutazione",
                    candidate_feedback="[FAKE] Grazie per il colloquio: approfondisci gli argomenti tecnici richiesti.",
                ),
            )
        return InterviewerOutput(message=f"[FAKE] Domanda {asked + 1}: raccontami un progetto su {data.job.title}.", is_final=False)
