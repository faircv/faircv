# Contratto degli agenti AI

Codice: `backend/app/agents/`. Ogni agente è una classe con un metodo `run(input) -> output`,
e input e output sono modelli Pydantic definiti in `agents/contracts.py`.

```
CV PDF --(PyMuPDF)--> testo --> Anonymizer --> Screener --+--> score < soglia: rejected, PDF cancellato, feedback
                                                           +--> score >= soglia: interview_pending --> Interviewer (chat WebSocket)
```

L'orchestratore (`agents/orchestrator.py`) parte in background dopo l'upload del CV.

## Anonymizer (Giuseppe)
- **Input** `AnonymizerInput { raw_text, keep_terms }` (`keep_terms` = requisiti dell'annuncio, che non vengono mai oscurati)
- **Output** `AnonymizerOutput { anonymized_text, removed: [{type, count}], levels_applied: ["regex","spacy","llm"] }`
- Sostituisce i dati personali con segnaposto: `[PERSON]`, `[EMAIL]`, `[PHONE]`, `[ADDRESS]`, `[DATE_OF_BIRTH]`, `[URL]`, `[OTHER]`.
- Livello 1, regex: e-mail, telefoni, URL, codice fiscale, date di nascita ed età.
- Livello 2, spaCy `it_core_news_sm`: persone (solo nome + cognome, per evitare falsi positivi come "Esperienza") e luoghi.
- Livello 3, Gemini: segnala gli indizi rimasti (genere, nazionalità, stato civile...). **Non riscrive il CV**: restituisce
  i frammenti esatti da oscurare e li sostituiamo noi, quindi il modello non può alterare o inventare contenuti.
- Se spaCy o la chiave Gemini mancano, il livello viene saltato e non compare in `levels_applied`.

## Screener (Santolo)
- **Input** `ScreenerInput { job: {title, description, requirements, nice_to_have}, anonymized_cv, threshold }`
- **Output** `ScreenerOutput { score 0-100, matched_requirements, missing_requirements, rationale, candidate_feedback }`
- La decisione pass/reject la prende l'orchestratore confrontando `score` con `screening_threshold` dell'annuncio.

## Interviewer (Santolo)
- **Input** `InterviewerInput { job, anonymized_cv, history: [{sender, content}], max_questions }`
- **Output** `InterviewerOutput { message, is_final, evaluation?: {score, strengths, weaknesses, summary, candidate_feedback} }`
- A fine colloquio: punteggio finale = 40% screening + 60% colloquio. Se è sotto il punteggio minimo dell'annuncio il candidato è scartato in automatico e riceve `candidate_feedback`.
- Una domanda per turno; dopo `max_questions` domande (default 5) chiude con `is_final=true` e la valutazione.

## Gemini
`agents/gemini_client.py` → `generate_json(system, prompt, Schema)`: chiede a Gemini un JSON conforme
allo schema Pydantic (structured output), lo valida e riprova fino a 2 volte se non è valido.
Due modelli, configurabili nel `.env`:
- `GEMINI_MODEL` (default `gemini-3.8-flash`): screening e valutazione finale del colloquio;
- `GEMINI_FAST_MODEL` (default `gemini-3.5-flash-lite`): livello 3 dell'anonimizzazione e domande del colloquio.

`GEMINI_THINKING_LEVEL` (default `low`) limita il ragionamento interno del modello, che è la causa principale
dei tempi lunghi; se un modello non accetta il livello, si usa quello predefinito. Il backend scrive nel log la durata
di ogni chiamata e di ogni fase (`anonimizzazione Xs, screening Ys`), utile per la verifica dei requisiti sui tempi.
Il numero di domande del colloquio è `INTERVIEW_MAX_QUESTIONS` (default 4).

## Modalità senza chiave
Se `GEMINI_API_KEY` è vuota, `agents/registry.py` usa agenti finti (`agents/fakes.py`) con risposte
deterministiche marcate `[FAKE]`. Servono per i test e per far lavorare il frontend prima che gli agenti veri siano pronti.
