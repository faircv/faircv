"""Agenti finti e deterministici: si usano nei test e quando GEMINI_API_KEY non e' impostata.

Permettono a frontend e backend di lavorare anche prima che gli agenti veri siano pronti.
"""
from .contracts import (
    AnswerReview,
    InterviewerInput,
    InterviewerOutput,
    InterviewEvaluation,
    ScreenerInput,
    ScreenerOutput,
)
from .interview_plan import LEVELS, final_score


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
        review = None
        if data.history:
            # Punteggio basso se il candidato risponde "non so", zero se non risponde, altrimenti 70.
            answer = data.history[-1].content.lower()
            review = AnswerReview(score=0 if not answer else 20 if "non so" in answer else 70,
                                  feedback=f"[FAKE] Commento alla risposta {asked}.")
        if asked >= data.max_questions:
            answers = [t for t in data.history if t.sender == "candidate"]
            answers[-1] = answers[-1].model_copy(update={"score": review.score})
            return InterviewerOutput(
                message="[FAKE] Grazie, il colloquio e' concluso.",
                is_final=True,
                review=review,
                evaluation=InterviewEvaluation(
                    score=final_score(answers), strengths=["chiarezza"], weaknesses=["esempi concreti"],
                    summary="[FAKE] valutazione",
                    candidate_feedback="[FAKE] Grazie per il colloquio: approfondisci gli argomenti tecnici richiesti.",
                ),
            )
        level = LEVELS[min(asked, len(LEVELS) - 1)]
        return InterviewerOutput(message=f"[FAKE] Domanda {asked + 1} ({level.label}) per {data.job.title}.",
                                 is_final=False, review=review)
