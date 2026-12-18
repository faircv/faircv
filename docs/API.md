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
| POST | `/jobs` | recruiter | `JobIn {title, description, requirements[], nice_to_have[], location?, contract_type?, top_m, screening_threshold, closes_at?}` → `Job` |
| PATCH | `/jobs/{job_id}` | recruiter proprietario | campi di `JobIn` + `status` → `Job` |

## Candidato
| Metodo | Percorso | Body → Risposta |
|---|---|---|
| POST | `/jobs/{job_id}/applications` | **multipart**: `cv` (PDF ≤ 5 MB), `ai_consent=true` → `Application` (poi la pipeline parte in background) |
| GET | `/me/applications` | → `Application[]` |
| GET | `/applications/{id}` | → `Application {id, job_id, job_title, pseudonym, status, created_at, updated_at, feedback}` (con `status = error`, `feedback` contiene il motivo) |
| GET | `/applications/{id}/interview` | → `Interview {status, max_questions, messages[]}` |
| POST | `/applications/{id}/retry` | solo se `status = error`: rilancia l'analisi → `Application` |
| POST | `/applications/{id}/survey` | `{rating 1-5, perceived_fairness 1-5, comment?}` → 204 |

## Colloquio (WebSocket)
`ws://localhost:8000/api/v1/ws/interview/{application_id}?token=<JWT>` (dal frontend: `/api/v1/ws/...`, passa dal proxy di Vite)

| Direzione | Messaggio |
|---|---|
| server → client | `{"type":"question","content":"..."}` |
| client → server | `{"type":"answer","content":"..."}` |
| server → client | `{"type":"completed","content":"messaggio di chiusura"}` (poi chiude) |
| server → client | `{"type":"error","detail":"..."}` |

Se la connessione cade, riconnettendosi il server rimanda l'ultima domanda.

## Recruiter
| Metodo | Percorso | Body → Risposta |
|---|---|---|
| GET | `/recruiter/jobs` | → `Job[]` (i propri, tutti gli stati) |
| GET | `/recruiter/jobs/{job_id}/ranking` | → `Ranking {job_id, top_m, entries: [{rank, application_id, pseudonym, status, screening_score, interview_score, final_score}]}` — **nessun dato personale** |
| GET | `/recruiter/applications/{id}` | → `AnonymousApplicationDetail {pseudonym, status, anonymized_cv, screening, interview_evaluation, interview_transcript}` |
| POST | `/recruiter/applications/{id}/reveal` | `{reason}` → `{full_name, email, revealed_at}`; solo dopo il colloquio; scrive in `audit_logs` |
| POST | `/recruiter/applications/{id}/outcome` | `{decision: hired\|not_selected, feedback_text}` → 204; invia e-mail simulata |

Ogni chiamata del recruiter su un annuncio aggiorna `last_recruiter_activity_at` (regola dei 30 giorni).

## Sistema e demo
| Metodo | Percorso | Chi | Descrizione |
|---|---|---|---|
| GET | `/health` | tutti | `{"status":"ok"}` |
| GET | `/system/clock` | tutti | ora simulata |
| POST | `/system/clock/advance` | admin | `{days}`: sposta avanti l'orologio |
| POST | `/system/scheduler/run` | admin | applica la regola dei 30 giorni → `{suspended_jobs, expired_applications, notifications_sent}` |
| GET | `/system/outbox` | admin | e-mail simulate inviate |
| GET | `/feed/jobs.xml` | tutti | feed XML schema.org/JobPosting (cross-posting simulato) |
