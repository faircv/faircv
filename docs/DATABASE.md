# Schema del database

Fonte unica dello schema: `backend/app/models.py` (SQLAlchemy). Le tabelle vengono create
all'avvio del backend. `docs/schema.sql` è il DDL PostgreSQL generato da quei modelli, utile per la relazione.

Gli stati (ruoli, stati di annuncio e candidatura...) sono salvati come `VARCHAR` con vincolo `CHECK`.

```mermaid
erDiagram
    users ||--o{ job_postings : "pubblica (recruiter)"
    users ||--o{ applications : "si candida (candidato)"
    job_postings ||--o{ applications : riceve
    applications ||--o| cv_documents : "CV cifrato + testo anonimo"
    applications ||--o| screening_results : "output Screener"
    applications ||--o| interview_sessions : colloquio
    interview_sessions ||--o{ interview_messages : messaggi
    applications ||--o| outcomes : "esito finale"
    users ||--o{ audit_logs : "azioni sensibili"
    users ||--o{ notifications : "e-mail simulate"
```

| Tabella | A cosa serve | Campi chiave |
|---|---|---|
| `users` | Utenti e ruolo | `email` (unica), `password_hash` (bcrypt), `role` = candidate / recruiter / admin, `blocked_at` + `blocked_reason` (recruiter sospeso: esiti in ritardo da più di 30 giorni; si azzerano da soli) |
| `job_postings` | Annunci | `requirements`, `nice_to_have` (JSON), `top_m`, `screening_threshold` (punteggio minimo: sotto, scarto automatico), `closes_at` (fine della durata scelta dal recruiter), `status` = draft / open / suspended / closed, `last_recruiter_activity_at` (regola 30 giorni) |
| `applications` | Candidature | `pseudonym` ("Candidato #A7F3"), `status` (vedi sotto), `screening_score`, `interview_score`, `final_score` = 40% screening + 60% colloquio, `live_interview_at` (colloquio dal vivo fissato in automatico), `ai_consent_at`, `data_purged_at` |
| `cv_documents` | CV | `encrypted_pdf` (Fernet, diventa NULL quando si cancellano i dati), `anonymized_text`, `anonymization_report` |
| `screening_results` | Output dello Screener | `score`, `decision` = pass / reject, `matched_requirements`, `missing_requirements`, `rationale`, `candidate_feedback`, `model_name` |
| `interview_sessions` | Colloquio | `status` = open / completed / abandoned, `max_questions`, `evaluation` (JSON), `score` |
| `interview_messages` | Chat | `sender` = interviewer / candidate, `content`; per le domande `level` (1-5), `seconds`, `expires_at` (scadenza del timer); per le risposte `score` e `feedback` dell'AI |
| `outcomes` | Esito finale | `decision` = hired / not_selected, `feedback_text` (obbligatorio solo se negativo), `decided_by` (NULL = scarto automatico) |
| `audit_logs` | Log di audit | `action` (es. `identity_auto_reveal`, `original_cv_download`, `live_interview_scheduled`, `recruiter_blocked`, `outcome_set`, `auto_not_selected`), `details` (JSON) |
| `notifications` | E-mail simulate | `kind`, `subject`, `body`, `sent_at` |
| `system_clock` | Orologio simulato | una riga, `offset_seconds` |

## Ciclo di vita di una candidatura

```mermaid
stateDiagram-v2
    [*] --> submitted : upload CV
    submitted --> anonymizing
    anonymizing --> screening
    screening --> rejected : punteggio < minimo (automatico, feedback AI, PDF cancellato)
    screening --> interview_pending : punteggio >= minimo
    interview_pending --> interview_in_progress : apre la chat
    interview_in_progress --> live_interview : punteggio finale >= minimo (data fissata in automatico)
    interview_in_progress --> not_selected : punteggio finale < minimo (automatico, feedback AI)
    live_interview --> hired : dopo il colloquio dal vivo
    live_interview --> not_selected : dopo il colloquio dal vivo (feedback obbligatorio)
    anonymizing --> error
    screening --> error
```
