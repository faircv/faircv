"""Interviewer: conduce il colloquio in chat e alla fine produce la valutazione. Responsabile: Santolo."""
from .contracts import InterviewerInput, InterviewerOutput
from .gemini_client import generate_json

SYSTEM = (
    "Sei l'Interviewer di FairCV. Fai una domanda alla volta, tecnica e pertinente all'annuncio e "
    "al CV. Non chiedere mai dati personali (eta', famiglia, origine, salute). Quando hai fatto il "
    "numero massimo di domande, chiudi con is_final=true e una valutazione 0-100 che contenga anche un feedback "
    "costruttivo per il candidato (candidate_feedback), scritto in seconda persona. Rispondi in italiano."
)


class GeminiInterviewer:
    def run(self, data: InterviewerInput) -> InterviewerOutput:
        asked = sum(1 for t in data.history if t.sender == "interviewer")
        transcript = "\n".join(f"{t.sender.upper()}: {t.content}" for t in data.history) or "(nessun messaggio)"
        prompt = (
            f"ANNUNCIO: {data.job.title}\nRequisiti: {data.job.requirements}\n\n"
            f"CV ANONIMIZZATO:\n{data.anonymized_cv}\n\n"
            f"TRASCRIZIONE:\n{transcript}\n\n"
            f"Domande gia' fatte: {asked} su {data.max_questions}. "
            + ("Ora chiudi il colloquio con la valutazione." if asked >= data.max_questions else "Fai la prossima domanda.")
        )
        # Le domande sono un compito semplice: modello veloce. La valutazione finale usa il modello principale.
        return generate_json(SYSTEM, prompt, InterviewerOutput, fast=asked < data.max_questions)
