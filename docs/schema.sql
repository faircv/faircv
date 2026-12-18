
\restrict RPoPrLF4qs8mWoPg1d7fjZMxlx0aEmuEq4bSlUCuOMk4t5vZMBZiFFtBjVujYUl

CREATE TABLE public.applications (
    id uuid NOT NULL,
    job_id uuid NOT NULL,
    candidate_id uuid NOT NULL,
    pseudonym character varying(32) NOT NULL,
    status character varying(32) NOT NULL,
    ai_consent_at timestamp with time zone NOT NULL,
    screening_score integer,
    interview_score integer,
    final_score integer,
    error_detail text,
    data_purged_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.audit_logs (
    id uuid NOT NULL,
    actor_id uuid,
    action character varying(64) NOT NULL,
    entity_type character varying(64) NOT NULL,
    entity_id uuid,
    details json,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.cv_documents (
    id uuid NOT NULL,
    application_id uuid NOT NULL,
    original_filename character varying(255) NOT NULL,
    encrypted_pdf bytea,
    anonymized_text text,
    anonymization_report json,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    purged_at timestamp with time zone
);

CREATE TABLE public.feedback_surveys (
    id uuid NOT NULL,
    application_id uuid NOT NULL,
    rating integer NOT NULL,
    perceived_fairness integer NOT NULL,
    comment text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.interview_messages (
    id uuid NOT NULL,
    session_id uuid NOT NULL,
    sender character varying(32) NOT NULL,
    content text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.interview_sessions (
    id uuid NOT NULL,
    application_id uuid NOT NULL,
    status character varying(32) NOT NULL,
    max_questions integer NOT NULL,
    evaluation json,
    score integer,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone
);

CREATE TABLE public.job_postings (
    id uuid NOT NULL,
    recruiter_id uuid NOT NULL,
    title character varying(200) NOT NULL,
    description text NOT NULL,
    requirements json NOT NULL,
    nice_to_have json NOT NULL,
    location character varying(200),
    contract_type character varying(50),
    top_m integer NOT NULL,
    screening_threshold integer NOT NULL,
    status character varying(32) NOT NULL,
    published_at timestamp with time zone,
    closes_at timestamp with time zone,
    last_recruiter_activity_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.notifications (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    kind character varying(64) NOT NULL,
    subject character varying(255) NOT NULL,
    body text NOT NULL,
    sent_at timestamp with time zone NOT NULL
);

CREATE TABLE public.outcomes (
    id uuid NOT NULL,
    application_id uuid NOT NULL,
    decision character varying(32) NOT NULL,
    feedback_text text NOT NULL,
    decided_by uuid NOT NULL,
    decided_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.screening_results (
    id uuid NOT NULL,
    application_id uuid NOT NULL,
    score integer NOT NULL,
    decision character varying(32) NOT NULL,
    matched_requirements json NOT NULL,
    missing_requirements json NOT NULL,
    rationale text NOT NULL,
    candidate_feedback text NOT NULL,
    model_name character varying(100) NOT NULL,
    attempts integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.system_clock (
    id integer NOT NULL,
    offset_seconds integer NOT NULL
);

CREATE TABLE public.users (
    id uuid NOT NULL,
    email character varying(255) NOT NULL,
    password_hash character varying(255) NOT NULL,
    full_name character varying(200) NOT NULL,
    role character varying(32) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.cv_documents
    ADD CONSTRAINT cv_documents_application_id_key UNIQUE (application_id);

ALTER TABLE ONLY public.cv_documents
    ADD CONSTRAINT cv_documents_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.feedback_surveys
    ADD CONSTRAINT feedback_surveys_application_id_key UNIQUE (application_id);

ALTER TABLE ONLY public.feedback_surveys
    ADD CONSTRAINT feedback_surveys_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.interview_messages
    ADD CONSTRAINT interview_messages_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.interview_sessions
    ADD CONSTRAINT interview_sessions_application_id_key UNIQUE (application_id);

ALTER TABLE ONLY public.interview_sessions
    ADD CONSTRAINT interview_sessions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.job_postings
    ADD CONSTRAINT job_postings_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.outcomes
    ADD CONSTRAINT outcomes_application_id_key UNIQUE (application_id);

ALTER TABLE ONLY public.outcomes
    ADD CONSTRAINT outcomes_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.screening_results
    ADD CONSTRAINT screening_results_application_id_key UNIQUE (application_id);

ALTER TABLE ONLY public.screening_results
    ADD CONSTRAINT screening_results_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.system_clock
    ADD CONSTRAINT system_clock_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT uq_application_job_candidate UNIQUE (job_id, candidate_id);

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);

CREATE INDEX ix_applications_candidate_id ON public.applications USING btree (candidate_id);

CREATE INDEX ix_applications_job_id ON public.applications USING btree (job_id);

CREATE INDEX ix_audit_logs_action ON public.audit_logs USING btree (action);

CREATE INDEX ix_interview_messages_session_id ON public.interview_messages USING btree (session_id);

CREATE INDEX ix_job_postings_recruiter_id ON public.job_postings USING btree (recruiter_id);

CREATE INDEX ix_notifications_user_id ON public.notifications USING btree (user_id);

CREATE UNIQUE INDEX ix_users_email ON public.users USING btree (email);

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_candidate_id_fkey FOREIGN KEY (candidate_id) REFERENCES public.users(id);

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.job_postings(id);

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES public.users(id);

ALTER TABLE ONLY public.cv_documents
    ADD CONSTRAINT cv_documents_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id);

ALTER TABLE ONLY public.feedback_surveys
    ADD CONSTRAINT feedback_surveys_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id);

ALTER TABLE ONLY public.interview_messages
    ADD CONSTRAINT interview_messages_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.interview_sessions(id);

ALTER TABLE ONLY public.interview_sessions
    ADD CONSTRAINT interview_sessions_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id);

ALTER TABLE ONLY public.job_postings
    ADD CONSTRAINT job_postings_recruiter_id_fkey FOREIGN KEY (recruiter_id) REFERENCES public.users(id);

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id);

ALTER TABLE ONLY public.outcomes
    ADD CONSTRAINT outcomes_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id);

ALTER TABLE ONLY public.outcomes
    ADD CONSTRAINT outcomes_decided_by_fkey FOREIGN KEY (decided_by) REFERENCES public.users(id);

ALTER TABLE ONLY public.screening_results
    ADD CONSTRAINT screening_results_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id);

\unrestrict RPoPrLF4qs8mWoPg1d7fjZMxlx0aEmuEq4bSlUCuOMk4t5vZMBZiFFtBjVujYUl

