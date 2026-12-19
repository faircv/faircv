import { FormEvent, useEffect, useState } from "react";
import { api } from "../api/client";
import type { Job, Overdue, Ranking, User } from "../api/types";
import ApplicationDetail from "../components/ApplicationDetail";

export default function RecruiterPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [ranking, setRanking] = useState<Ranking | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [requirements, setRequirements] = useState("");
  const [threshold, setThreshold] = useState(60); // punteggio minimo: sotto, scarto automatico
  const [activeDays, setActiveDays] = useState(30); // per quanti giorni l'annuncio resta attivo
  const [me, setMe] = useState<User | null>(null); // serve per sapere se l'account e' sospeso
  const [overdue, setOverdue] = useState<Overdue[]>([]); // esiti in ritardo da piu' di 30 giorni
  const [overdueOpen, setOverdueOpen] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<string | null>(null);

  const load = () => api.recruiterJobs().then(setJobs).catch((e) => setError(e.message));
  const refreshStatus = () => {
    api.me().then(setMe).catch(() => {});
    api.overdue().then(setOverdue).catch(() => {});
  };
  useEffect(() => { load(); refreshStatus(); }, []);
  const blocked = Boolean(me?.blocked_at);

  async function create(e: FormEvent) {
    e.preventDefault();
    try {
      await api.createJob({
        title, description, requirements: requirements.split(",").map((r) => r.trim()).filter(Boolean),
        nice_to_have: [], top_m: 5, screening_threshold: threshold, active_days: activeDays,
      });
      setTitle(""); setDescription(""); setRequirements(""); setThreshold(60); setActiveDays(30);
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <>
      <h2>Area recruiter</h2>
      {error && <p className="error">{error}</p>}
      {blocked && (
        <div className="card blocked">
          <b>Account sospeso.</b> Hai {overdue.length} esiti in ritardo da più di 30 giorni: finché non li invii
          non puoi pubblicare né modificare annunci. Appena li invii tutti l'account si riattiva da solo.
          <ul>
            {overdue.map((o) => (
              <li key={o.application_id}>
                {o.job_title} — {o.pseudonym} — in ritardo di {o.days_late} giorni{" "}
                <button onClick={() => setOverdueOpen(o.application_id)}>Invia esito</button>
                {overdueOpen === o.application_id && (
                  <ApplicationDetail appId={o.application_id} onChange={() => { setOverdueOpen(null); refreshStatus(); load(); }} />
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      <form className="card" onSubmit={create} style={blocked ? { opacity: 0.5, pointerEvents: "none" } : undefined}>
        <h3>Nuovo annuncio</h3>
        <input placeholder="Titolo" value={title} onChange={(e) => setTitle(e.target.value)} required /><br />
        <textarea placeholder="Descrizione" value={description} onChange={(e) => setDescription(e.target.value)} required /><br />
        <input placeholder="Requisiti separati da virgola" value={requirements} onChange={(e) => setRequirements(e.target.value)} /><br />
        <label>Punteggio minimo (0-100): sotto questo punteggio il candidato viene scartato in automatico,
          con un feedback scritto dall'AI (dopo lo screening e dopo il colloquio){" "}
          <input type="number" min={0} max={100} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} required />
        </label><br />
        <label>Durata dell'annuncio (giorni): resta attivo per{" "}
          <input type="number" min={1} max={365} value={activeDays} onChange={(e) => setActiveDays(Number(e.target.value))} required />
          {" "}giorni, poi si chiude da solo
        </label><br />
        <button type="submit" disabled={blocked}>Pubblica</button>
      </form>
      {jobs.map((j) => (
        <div className="card" key={j.id}>
          <h3>{j.title} <small>({j.status})</small></h3>
          <p>Punteggio minimo: {j.screening_threshold}
            {j.closes_at && <> · attivo fino al {new Date(j.closes_at).toLocaleDateString("it-IT")}</>}</p>
          <button onClick={() => { setSelected(null); api.ranking(j.id).then(setRanking); }}>Graduatoria anonima</button>
          {ranking?.job_id === j.id && (
            <table>
              <thead><tr><th>#</th><th>Candidato</th><th>Screening</th><th>Colloquio</th><th>Finale</th><th>Stato</th><th>Colloquio dal vivo</th><th></th></tr></thead>
              <tbody>
                {ranking.entries.map((r) => (
                  <tr key={r.application_id}>
                    <td>{r.rank}</td><td>{r.pseudonym}</td><td>{r.screening_score ?? "-"}</td>
                    <td>{r.interview_score ?? "-"}</td><td>{r.final_score ?? "-"}</td><td>{r.status}</td>
                    <td>{r.live_interview_at ? new Date(r.live_interview_at).toLocaleString("it-IT", { dateStyle: "short", timeStyle: "short" }) : "-"}</td>
                    <td><button onClick={() => setSelected(r.application_id)}>Dettaglio</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {ranking?.job_id === j.id && ranking.entries.length === 0 && <p>Nessun candidato ha ancora superato lo screening.</p>}
          {ranking?.job_id === j.id && selected && (
            <ApplicationDetail appId={selected} onChange={() => { api.ranking(j.id).then(setRanking); refreshStatus(); }} />
          )}
        </div>
      ))}
    </>
  );
}
