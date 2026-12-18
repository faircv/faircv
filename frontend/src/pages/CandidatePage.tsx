import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Application } from "../api/types";

const LABELS: Record<string, string> = {
  submitted: "Inviata", anonymizing: "Anonimizzazione in corso", screening: "Valutazione in corso",
  rejected: "Non selezionata", interview_pending: "Colloquio da fare", interview_in_progress: "Colloquio in corso",
  interview_done: "In attesa di esito", live_interview: "Colloquio dal vivo fissato", revealed: "In attesa di esito", hired: "Selezionato!",
  not_selected: "Non selezionato", expired: "Scaduta (30 giorni senza esito)", error: "Errore",
};

export default function CandidatePage() {
  const [apps, setApps] = useState<Application[]>([]);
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
          <p>Stato: <b>{LABELS[a.status] ?? a.status}</b> ({a.pseudonym})
            {["submitted", "anonymizing", "screening"].includes(a.status) && <span className="spinner"> ⏳ di solito meno di un minuto</span>}</p>
          {["interview_pending", "interview_in_progress"].includes(a.status) && <Link to={`/colloquio/${a.id}`}>Vai al colloquio</Link>}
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
        </div>
      ))}
    </>
  );
}
