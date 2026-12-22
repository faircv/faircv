"""Screener: confronta il CV anonimizzato con i requisiti. Responsabile: Santolo."""
from .contracts import ScreenerInput, ScreenerOutput
from .gemini_client import generate_json

SYSTEM = (
    "Sei lo Screener di FairCV, una piattaforma di selezione equa. Valuti SOLO competenze, "
    "esperienze e formazione rispetto ai requisiti dell'annuncio. Ignora qualsiasi indizio su "
    "genere, eta', origine o altri dati personali. Rispondi in italiano nel formato JSON richiesto."
)


class GeminiScreener:
    def run(self, data: ScreenerInput) -> ScreenerOutput:
        prompt = (
            f"ANNUNCIO: {data.job.title}\n{data.job.description}\n"
            f"Requisiti: {data.job.requirements}\nPreferenziali: {data.job.nice_to_have}\n\n"
            f"CV ANONIMIZZATO:\n{data.anonymized_cv}\n\n"
            "Assegna un punteggio 0-100, elenca requisiti soddisfatti e mancanti (parole dell'annuncio), motiva per "
            "il recruiter in 2-3 frasi e scrivi al candidato un feedback costruttivo di 3-4 frasi, in seconda persona."
        )
        # TODO Santolo: migliorare il prompt, aggiungere esempi (few-shot), misurare la coerenza.
        return generate_json(SYSTEM, prompt, ScreenerOutput)
