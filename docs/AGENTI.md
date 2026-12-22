# Contratto degli agenti AI

Codice: `backend/app/agents/`. Ogni agente è una classe con un metodo `run(input) -> output`,
e input e output sono modelli Pydantic definiti in `agents/contracts.py`.

```
CV PDF --(PyMuPDF)--> testo --> Anonymizer --> Screener --+--> score < soglia: rejected, PDF cancellato, feedback
                                                           +--> score >= soglia: interview_pending --> Interviewer (chat WebSocket)
```

L'orchestratore (`agents/orchestrator.py`) parte in background dopo l'upload del CV.

## Anonymizer (Giuseppe)
- **Input** `AnonymizerInput { raw_text, keep_terms, known_names }` (`keep_terms` = requisiti dell'annuncio, mai oscurati; `known_names` = nome del candidato, noto dalla registrazione)
- **Output** `AnonymizerOutput { anonymized_text, removed: [{type, count}], levels_applied: ["regex","spacy","llm"] }`
- Sostituisce i dati personali con segnaposto: `[PERSON]`, `[EMAIL]`, `[PHONE]`, `[ADDRESS]`, `[DATE_OF_BIRTH]`, `[NATIONALITY]`, `[URL]`, `[OTHER]`.
- Livello 1, regole: nome del candidato, e-mail, telefoni, URL, codice fiscale, vie e CAP, capoluoghi e comuni grandi
  (`anonymizer_data.py`), data e luogo di nascita, età, nazionalità, stato civile. Le parole che rivelano il genere
  diventano neutre ("Laureata" → "Laureato/a") e "madrelingua" diventa "C2", così l'informazione utile resta.
- Livello 2, spaCy `it_core_news_sm`: altri nomi di persona (es. referenze), accettati solo se contengono un nome di
  battesimo, perché il modello piccolo scambia per nomi anche "Data Analyst" o "NumPy".
- Livello 3, Gemini: segnala gli indizi rimasti (piccoli comuni, figli, salute, religione...). **Non riscrive il CV**:
  restituisce i frammenti esatti da oscurare e li sostituiamo noi, quindi non può alterare o inventare contenuti.
- Restano leggibili competenze, lingue, titoli di studio, atenei, aziende e date di lavoro, che servono alla valutazione.
- Limiti: un CV scritto in modo insolito può contenere indizi non riconosciuti (es. un piccolo comune accanto a un'azienda).
- Se spaCy o la chiave Gemini mancano, il livello viene saltato e non compare in `levels_applied`.

## Screener (Santolo)
- **Input** `ScreenerInput { job: {title, description, requirements, nice_to_have}, anonymized_cv, threshold }`
- **Output** `ScreenerOutput { score 0-100, matched_requirements, missing_requirements, rationale, candidate_feedback }`
- La decisione pass/reject la prende l'orchestratore confrontando `score` con `screening_threshold` dell'annuncio.

## Interviewer (Santolo)
- **Input** `InterviewerInput { job, anonymized_cv, history: [{sender, content, score?, feedback?}], max_questions }`
- **Output** `InterviewerOutput { message, is_final, review?: {score, feedback}, evaluation?: {score, strengths, weaknesses, summary, candidate_feedback} }`
- 5 domande a difficoltà crescente, definite in `agents/interview_plan.py`:

| # | Livello | Peso | Tempo |
|---|---|---|---|
| 1 | Per iniziare (generale, motivazione) | 10% | 1:30 |
| 2 | Attitudini utili al ruolo (lavoro in team solo se l'annuncio lo richiede) | 15% | 2:00 |
| 3 | Competenze di base | 20% | 2:30 |
| 4 | Approfondimento su un'esperienza del CV | 25% | 3:00 |
| 5 | Caso pratico | 30% | 3:30 |

- A ogni turno **una sola richiesta** valuta l'ultima risposta (`review`) e scrive la domanda successiva. A fine colloquio
  resta da valutare solo l'ultima risposta, quindi la chiusura dura quanto una domanda normale.
- Punteggio del colloquio = media pesata delle 5 risposte, calcolata dal codice; una risposta non arrivata in tempo vale 0.
- Punteggio finale = 40% screening + 60% colloquio. Se è sotto il punteggio minimo dell'annuncio il candidato è scartato in automatico e riceve `candidate_feedback`.
- Il candidato vede i commenti ma non i punteggi; il recruiter vede entrambi.

## Gemini
`agents/gemini_client.py` → `generate_json(system, prompt, Schema)`: chiede a Gemini un JSON conforme allo schema Pydantic
(structured output) e ritorna la prima risposta valida.
- Tutti gli agenti usano `GEMINI_FAST_MODEL`, così i candidati sono valutati di norma dallo stesso modello.
- Se una richiesta non risponde entro 3 secondi ne parte un'altra in parallelo con il modello di riserva
  (`GEMINI_FAST_BACKUP_MODEL`, poi `GEMINI_MODEL`) e vince la prima risposta valida.
- Se un modello è sovraccarico (503) o ha finito le richieste (429) si passa subito al successivo, fino a 3 giri.

`GEMINI_THINKING_LEVEL` (default `low`) limita il ragionamento interno; se un modello non accetta il livello si usa quello
predefinito. Il backend scrive nel log la durata di ogni chiamata e di ogni fase (`anonimizzazione Xs, screening Ys`).

## Modalità senza chiave
Se `GEMINI_API_KEY` è vuota, `agents/registry.py` usa agenti finti (`agents/fakes.py`) con risposte
deterministiche marcate `[FAKE]`. Servono per i test e per far lavorare il frontend prima che gli agenti veri siano pronti.
