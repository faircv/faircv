import { FormEvent, useEffect, useState } from "react";
import { api } from "../api/client";
import type { AnonymousApplicationDetail, RevealOut } from "../api/types";

// Dettaglio anonimo di una candidatura per il recruiter, con svelamento identita' ed esito finale.
export default function ApplicationDetail({ appId, onChange }: { appId: string; onChange: () => void }) {
  const [d, setD] = useState<AnonymousApplicationDetail | null>(null);
  const [identity, setIdentity] = useState<RevealOut | null>(null);
  const [reason, setReason] = useState("");
  const [decision, setDecision] = useState<"hired" | "not_selected">("hired");
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");

  const load = () => api.anonymousDetail(appId).then(setD).catch((e) => setError(e.message));
  useEffect(() => { setIdentity(null); load(); }, [appId]);

  async function reveal(e: FormEvent) {
    e.preventDefault();
    try { setIdentity(await api.reveal(appId, reason)); load(); onChange(); } catch (err) { setError((err as Error).message); }
  }
  async function outcome(e: FormEvent) {
    e.preventDefault();
    try { await api.outcome(appId, decision, feedback); load(); onChange(); } catch (err) { setError((err as Error).message); }
  }

  if (!d) return error ? <p className="error">{error}</p> : <p>Caricamento…</p>;
  const ev = d.interview_evaluation as { score?: number; strengths?: string[]; weaknesses?: string[]; summary?: string } | null;
  const canDecide = d.status === "interview_done" || d.status === "revealed";

  return (
    <div className="detail">
      <h4>{identity ? `${identity.full_name} (${identity.email})` : d.pseudonym} — {d.status}</h4>
      {d.screening && (
        <>
          <p><b>Screening:</b> {d.screening.score}/100 — {d.screening.rationale}</p>
          <p>Requisiti soddisfatti: {d.screening.matched_requirements.join(", ") || "-"} · mancanti: {d.screening.missing_requirements.join(", ") || "-"}</p>
        </>
      )}
      {ev && (
        <p><b>Colloquio:</b> {ev.score}/100 — {ev.summary}<br />
          Punti di forza: {ev.strengths?.join(", ") || "-"} · da migliorare: {ev.weaknesses?.join(", ") || "-"}</p>
      )}
      <details><summary>CV anonimizzato</summary><pre className="cv">{d.anonymized_cv}</pre></details>
      {d.interview_transcript.length > 0 && (
        <details><summary>Trascrizione del colloquio</summary>
          <div className="chat">{d.interview_transcript.map((m, i) => <div key={i} className={`bubble ${m.sender}`}>{m.content}</div>)}</div>
        </details>
      )}
      {canDecide && !identity && (
        <form onSubmit={reveal}>
          <p><b>Svela identità</b> (l'operazione viene registrata nel log di audit)</p>
          <input placeholder="Motivazione" value={reason} onChange={(e) => setReason(e.target.value)} minLength={5} required />{" "}
          <button type="submit">Svela</button>
        </form>
      )}
      {canDecide && (
        <form onSubmit={outcome}>
          <p><b>Esito finale</b></p>
          <select value={decision} onChange={(e) => setDecision(e.target.value as "hired" | "not_selected")}>
            <option value="hired">Assunto</option>
            <option value="not_selected">Non selezionato</option>
          </select><br />
          <textarea rows={3} style={{ width: "100%" }} placeholder="Feedback per il candidato (obbligatorio)"
            value={feedback} onChange={(e) => setFeedback(e.target.value)} minLength={10} required /><br />
          <button type="submit">Invia esito</button>
        </form>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
