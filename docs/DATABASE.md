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
    applications ||--o| feedback_surveys : questionario
    users ||--o{ audit_logs : "azioni sensibili"
    users ||--o{ notifications : "e-mail simulate"
```

| Tabella | A cosa serve | Campi chiave |
|---|---|---|
| `users` | Utenti e ruolo | `email` (unica), `password_hash` (bcrypt), `role` = candidate / recruiter / admin |
| `job_postings` | Annunci | `requirements`, `nice_to_have` (JSON), `top_m`, `screening_threshold`, `status` = draft / open / suspended / closed, `last_recruiter_activity_at` (regola 30 giorni) |
| `applications` | Candidature | `pseudonym` ("Candidato #A7F3"), `status` (vedi sotto), `screening_score`, `interview_score`, `final_score` = 40% screening + 60% colloquio, `ai_consent_at`, `data_purged_at` |
| `cv_documents` | CV | `encrypted_pdf` (Fernet, diventa NULL quando si cancellano i dati), `anonymized_text`, `anonymization_report` |
| `screening_results` | Output dello Screener | `score`, `decision` = pass / reject, `matched_requirements`, `missing_requirements`, `rationale`, `candidate_feedback`, `model_name` |
| `interview_sessions` | Colloquio | `status` = open / completed / abandoned, `max_questions`, `evaluation` (JSON), `score` |
| `interview_messages` | Chat | `sender` = interviewer / candidate, `content` |
| `outcomes` | Esito finale | `decision` = hired / not_selected, `feedback_text`, `decided_by` |
| `feedback_surveys` | Questionario candidato | `rating` 1–5, `perceived_fairness` 1–5, `comment` |
| `audit_logs` | Log di audit | `action` (es. `identity_reveal`, `outcome_set`, `job_created`), `details` (JSON con motivazione) |
| `notifications` | E-mail simulate | `kind`, `subject`, `body`, `sent_at` |
| `system_clock` | Orologio simulato | una riga, `offset_seconds` |

## Ciclo di vita di una candidatura

```mermaid
stateDiagram-v2
    [*] --> submitted : upload CV
    submitted --> anonymizing
    anonymizing --> screening
    screening --> rejected : punteggio < soglia (PDF cancellato)
    screening --> interview_pending : punteggio >= soglia
    interview_pending --> interview_in_progress : apre la chat
    interview_in_progress --> interview_done : valutazione finale
    interview_done --> revealed : recruiter svela identità (audit)
    interview_done --> hired
    interview_done --> not_selected
    revealed --> hired
    revealed --> not_selected
    interview_done --> expired : 30 giorni senza esito
    revealed --> expired : 30 giorni senza esito
    anonymizing --> error
    screening --> error
```
