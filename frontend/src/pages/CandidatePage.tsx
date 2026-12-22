import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Application, Interview } from "../api/types";
import InterviewFeedback from "../components/InterviewFeedback";
import { useInterview } from "../components/InterviewWidget";
import Modal from "../components/Modal";

const LABELS: Record<string, string> = {
  submitted: "Inviata", anonymizing: "Anonimizzazione in corso", screening: "Valutazione in corso",
  rejected: "Non selezionata", interview_pending: "Colloquio da fare", interview_in_progress: "Colloquio in corso",
  interview_done: "In attesa di esito", live_interview: "Colloquio dal vivo fissato", revealed: "In attesa di esito", hired: "Selezionato!",
  not_selected: "Non selezionato", expired: "Scaduta (30 giorni senza esito)", error: "Errore",
};

export default function CandidatePage() {
  const [apps, setApps] = useState<Application[]>([]);
  const [feedback, setFeedback] = useState<{ job: string; interview: Interview } | null>(null);
  const [error, setError] = useState("");
  const openInterview = useInterview();
  useEffect(() => {
    const load = () => api.myApplications().then(setApps).catch(() => {});
    load();
    const t = setInterval(load, 1500); // aggiorna lo stato mentre gli agenti lavorano
    return () => clearInterval(t);
  }, []);

  return (
    <>
      <h2>Le mie candidature</h2>
      {apps.map((a) => (
        <div className="card" key={a.id}>
          <h3>{a.job_title}</h3>
          <p>Stato: <b className={`pill ${a.status}`}>{LABELS[a.status] ?? a.status}</b> <span className="hint">{a.pseudonym}</span>
            {["submitted", "anonymizing", "screening"].includes(a.status) && <span className="spinner"> ⏳ di solito bastano pochi secondi</span>}</p>
          {["interview_pending", "interview_in_progress"].includes(a.status) && (
            <button type="button" onClick={() => openInterview(a)}>
              {a.status === "interview_pending" ? "Vai al colloquio" : "Riprendi il colloquio"}
            </button>
          )}
          {a.status === "live_interview" && a.live_interview_at && (
            <p>📅 Il colloquio dal vivo con il recruiter è fissato per <b>{new Date(a.live_interview_at).toLocaleString("it-IT",
              { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" })}</b>.</p>
          )}
          {a.status === "error" ? (
            <>
              <p className="error" style={{ whiteSpace: "pre-wrap" }}>{a.feedback}</p>
              <button onClick={() => api.retry(a.id).then(() => api.myApplications().then(setApps))}>Riprova l'analisi</button>
            </>
          ) : (
            a.feedback && <p><b>Feedback:</b> {a.feedback}</p>
          )}
          {a.interview_feedback && (
            <button type="button" className="secondary" onClick={() => {
              api.interview(a.id).then((interview) => setFeedback({ job: a.job_title, interview })).catch((e) => setError(e.message));
            }}>Vedi il feedback del colloquio</button>
          )}
        </div>
      ))}
      {error && <p className="error">{error}</p>}
      {feedback && (
        <Modal title={`Feedback del colloquio · ${feedback.job}`} icon="💡" onClose={() => setFeedback(null)}>
          {feedback.interview.evaluation && <InterviewFeedback evaluation={feedback.interview.evaluation} />}
          <details><summary>Domande, risposte e commenti</summary>
            <div className="chat">
              {feedback.interview.messages.map((m, i) => (
                <div key={i} className={`bubble ${m.sender}`}>
                  {m.content || <i>Nessuna risposta entro il tempo</i>}
                  {m.feedback && <div className="note">💡 {m.feedback}</div>}
                </div>
              ))}
            </div>
          </details>
        </Modal>
      )}
    </>
  );
}
