"""Struttura del colloquio: 5 domande, dalla piu' semplice alla piu' difficile.

Per cambiare il colloquio basta modificare LEVELS. I secondi a disposizione si cambiano nel file .env
con INTERVIEW_ANSWER_SECONDS (uno per domanda, separati da virgola).
"""
from dataclasses import dataclass

from ..config import get_settings
from .contracts import ChatTurn


@dataclass(frozen=True)
class Level:
    label: str  # mostrata al candidato
    weight: int  # peso nel punteggio del colloquio: le domande specifiche contano di piu'
    instructions: str  # per l'Interviewer


LEVELS = [
    Level("Per iniziare", 10,
          "Domanda di apertura molto semplice e generale, a cui chiunque sa rispondere senza preparazione: "
          "motivazione, interesse per il ruolo, modo di organizzare il lavoro."),
    Level("Attitudini", 15,
          "Domanda semplice su UNA attitudine personale che serve davvero in questo ruolo. Scegli tu quale in base "
          "all'annuncio: lavoro in team, autonomia, contatto con i clienti, precisione, gestione delle scadenze... "
          "Chiedi del lavoro in team SOLO se dall'annuncio risulta che il ruolo lo richiede."),
    Level("Competenze di base", 20,
          "Domanda di difficoltà media su una competenza fondamentale tra i requisiti dell'annuncio: "
          "verifica che il candidato la conosca e la sappia spiegare con parole sue."),
    Level("Approfondimento", 25,
          "Domanda specifica e impegnativa su un altro requisito, collegata a un'esperienza o a un progetto del CV: "
          "chiedi come e perché ha fatto certe scelte."),
    Level("Caso pratico", 30,
          "La domanda più difficile: un breve caso realistico di questo lavoro, da risolvere descrivendo il "
          "ragionamento passo per passo. Il caso si deve poter leggere in pochi secondi."),
]


def seconds_for(level: int) -> int:
    """Tempo per rispondere alla domanda numero `level` (da 1). Se nel .env mancano valori vale l'ultimo."""
    values = [int(v) for v in get_settings().interview_answer_seconds.split(",") if v.strip()]
    return values[min(level, len(values)) - 1]


def final_score(answers: list[ChatTurn]) -> int:
    """Media pesata dei punteggi delle risposte, nell'ordine in cui sono state date."""
    scored = [(a.score, LEVELS[min(i, len(LEVELS) - 1)].weight) for i, a in enumerate(answers) if a.score is not None]
    if not scored:
        return 0
    return round(sum(s * w for s, w in scored) / sum(w for _, w in scored))
