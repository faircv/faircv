# Contratto API (v1)

Base URL: `http://localhost:8000/api/v1`. La documentazione interattiva generata dal codice è su
**http://localhost:8000/docs** (pulsante *Authorize* per provare con il login).

Autenticazione: `Authorization: Bearer <access_token>` (JWT, scade dopo 8 ore).
Errori: `{"detail": "messaggio"}` con codice HTTP 401 (non autenticato), 403 (ruolo sbagliato),
404, 409 (conflitto, es. già candidato), 422 (dati non validi).

I tipi TypeScript corrispondenti sono in `frontend/src/api/types.ts`; i modelli Python in `backend/app/schemas.py`.

## Auth
| Metodo | Percorso | Chi | Body → Risposta |
|---|---|---|---|
| POST | `/auth/register` | tutti | `{email, password (min 8), full_name, role: candidate\|recruiter}` → `TokenOut` |
| POST | `/auth/login` | tutti | `{email, password}` → `TokenOut {access_token, token_type, user}` |
| GET | `/auth/me` | loggato | → `User {id, email, full_name, role}` |

## Annunci
| Metodo | Percorso | Chi | Body → Risposta |
|---|---|---|---|
| GET | `/jobs` | tutti | → `Job[]` (solo aperti) |
| GET | `/jobs/{job_id}` | tutti | → `Job` |
| POST | `/jobs` | recruiter | `JobIn {title, description, requirements[], nice_to_have[], location?, contract_type?, top_m, screening_threshold, active_days (giorni di attività, default 30)}` → `Job` |
| PATCH | `/jobs/{job_id}` | recruiter proprietario | campi di `JobIn` + `status` → `Job` (`active_days` prolunga da oggi) |

**Regola anti-ghosting:** un recruiter con almeno un esito in ritardo da più di 30 giorni (dalla data del colloquio dal vivo) è **sospeso**: riceve 403 su annunci, graduatorie e candidature, tranne quelle in ritardo, a cui deve rispondere. Il frontend mostra solo la schermata per inviare gli esiti. Appena non ha più esiti in ritardo viene **riattivato in automatico**. Le candidature non vengono mai cancellate da questa regola e gli annunci non vengono sospesi.
Gli annunci oltre `closes_at` spariscono dalla lista e lo scheduler li chiude.

Punteggio minimo dell'annuncio (`screening_threshold`, 0–100), scelto dal recruiter:
- dopo lo screening, se il punteggio dello Screener è sotto il minimo, il candidato è **scartato in automatico** (`rejected`) con il feedback scritto dall'AI;
- dopo il colloquio AI, se il punteggio finale (40% screening + 60% colloquio) è sotto il minimo, il candidato è **scartato in automatico** (`not_selected`) con il feedback scritto dall'Interviewer; il recruiter non deve fare nulla;
- altrimenti il sistema **fissa in automatico il colloquio dal vivo** (`live_interview`, campo `live_interview_at`) nel primo slot libero del recruiter: giorni feriali, 9–17 ora italiana, almeno 2 giorni dopo. Nome, e-mail e CV originale diventano visibili al recruiter **1 ora prima** del colloquio; dopo, il recruiter registra l'esito.

## Candidato
| Metodo | Percorso | Body → Risposta |
|---|---|---|
| POST | `/jobs/{job_id}/applications` | **multipart**: `cv` (PDF ≤ 5 MB), `ai_consent=true` → `Application` (poi la pipeline parte in background) |
| GET | `/me/applications` | → `Application[]` |
| GET | `/applications/{id}` | → `Application {id, job_id, job_title, pseudonym, status, created_at, updated_at, feedback, live_interview_at, interview_feedback}` (con `status = error`, `feedback` contiene il motivo) |
| GET | `/applications/{id}/interview` | → `Interview {status, max_questions, messages[], evaluation}`, senza punteggi |
| POST | `/applications/{id}/retry` | solo se `status = error`: rilancia l'analisi → `Application` |

## Colloquio (WebSocket)
`ws://localhost:8000/api/v1/ws/interview/{application_id}?token=<JWT>` (dal frontend: `/api/v1/ws/...`, passa dal proxy di Vite)

| Direzione | Messaggio |
|---|---|
| server → client | `{"type":"history","messages":[...],"total":5}`: a ogni connessione, i messaggi già scambiati |
| server → client | `{"type":"thinking","final":false}`: l'Interviewer sta lavorando (`final`: sta preparando il feedback finale) |
| server → client | `{"type":"feedback","content":"..."}`: commento all'ultima risposta |
| server → client | `{"type":"question","id","content","number","total","label","seconds","seconds_left"}` |
| client → server | `{"type":"answer","question_id":"...","content":"..."}` |
| server → client | `{"type":"completed","content":"messaggio di chiusura","interview":{...}}` (poi chiude) |
| server → client | `{"type":"error","detail":"...","retry":true}` (`retry`: riconnettendosi il colloquio riprende) |

**Timer:** la scadenza è salvata nel database insieme alla domanda, quindi ricaricare la pagina non fa ripartire il tempo.
Allo scadere il browser invia ciò che è stato scritto; se non arriva nulla entro 5 secondi il server registra una risposta vuota (0 punti) e va avanti.

## Recruiter
| Metodo | Percorso | Body → Risposta |
|---|---|---|
| GET | `/recruiter/jobs` | → `Job[]` (i propri, tutti gli stati) |
| GET | `/recruiter/jobs/{job_id}/ranking` | → `Ranking {job_id, top_m, entries: [{rank, application_id, pseudonym, status, screening_score, interview_score, final_score}]}` — **nessun dato personale** |
| GET | `/recruiter/applications/{id}` | → `AnonymousApplicationDetail {pseudonym, status, anonymized_cv, screening, interview_evaluation, interview_transcript, live_interview_at, identity_visible_from, identity (null finché non è visibile), can_decide}` |
| GET | `/recruiter/overdue` | → `[{application_id, job_id, job_title, pseudonym, waiting_since, days_late}]`: esiti in ritardo da più di 30 giorni |
| GET | `/recruiter/applications/{id}/cv` | → PDF originale; 403 prima di 1 ora dal colloquio dal vivo (audit `original_cv_download`) |
| POST | `/recruiter/applications/{id}/outcome` | `{decision: hired\|not_selected, feedback_text?}` → 204; `feedback_text` obbligatorio (≥ 10 caratteri) **solo** se `not_selected`; consentito da 1 ora prima del colloquio dal vivo |

Ogni chiamata del recruiter su un annuncio aggiorna `last_recruiter_activity_at` (regola dei 30 giorni).

## Sistema e demo
| Metodo | Percorso | Chi | Descrizione |
|---|---|---|---|
| GET | `/health` | tutti | `{"status":"ok"}` |
| GET | `/system/clock` | tutti | ora simulata |
| POST | `/system/clock/advance` | admin | `{days}`: sposta avanti l'orologio |
| POST | `/system/scheduler/run` | admin | chiude gli annunci scaduti e aggiorna le sospensioni dei recruiter → `{closed_jobs, blocked_recruiters, unblocked_recruiters}` |
| GET | `/system/outbox` | admin | e-mail simulate inviate |
| GET | `/system/blocked-recruiters` | admin | recruiter sospesi, con il numero di esiti in ritardo (sola lettura) |
| GET | `/feed/jobs.xml` | tutti | feed XML schema.org/JobPosting (cross-posting simulato) |
