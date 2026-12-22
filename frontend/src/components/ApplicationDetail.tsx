import { FormEvent, useEffect, useState } from "react";
import { api } from "../api/client";
import type { AnonymousApplicationDetail } from "../api/types";

export const STATI: Record<string, string> = {
  interview_pending: "Colloquio AI da fare",
  interview_in_progress: "Colloquio AI in corso",
  interview_done: "In attesa di esito",
  live_interview: "Colloquio dal vivo fissato",
  revealed: "In attesa di esito",
  hired: "Assunto",
  not_selected: "Scartato",
};

const fmt = (iso: string) =>
  new Date(iso).toLocaleString("it-IT", { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });

// Dettaglio di una candidatura per il recruiter. Resta anonimo fino a 1 ora prima del colloquio dal vivo,
// poi mostra da solo nome, e-mail e CV originale. L'esito si da' dopo il colloquio dal vivo.
export default function ApplicationDetail({ appId, onChange }: { appId: string; onChange: () => void }) {
  const [d, setD] = useState<AnonymousApplicationDetail | null>(null);
  const [decision, setDecision] = useState<"hired" | "not_selected">("hired");
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");

  const load = () => api.anonymousDetail(appId).then(setD).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [appId]);

  async function outcome(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api.outcome(appId, decision, feedback.trim() || null);
      onChange();
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (!d) return error ? <p className="error">{error}</p> : <p>Caricamento…</p>;
  const ev = d.interview_evaluation as { score?: number; strengths?: string[]; weaknesses?: string[]; summary?: string } | null;
  const negative = decision === "not_selected";

  return (
    <div className="detail">
      <h4>{d.identity ? `${d.identity.full_name} (${d.identity.email})` : d.pseudonym} — {STATI[d.status] ?? d.status}</h4>

      {d.live_interview_at && (
        <div className="live">
          <p><b>Colloquio dal vivo:</b> {fmt(d.live_interview_at)}</p>
          {d.identity ? (
            <button onClick={() => api.downloadCv(appId).catch((e) => setError(e.message))}>Apri il CV originale</button>
          ) : (
            d.identity_visible_from && <p><i>Nome, contatti e CV originale saranno visibili da {fmt(d.identity_visible_from)} (1 ora prima).</i></p>
          )}
        </div>
      )}

      {d.screening && (
        <>
          <p><b>Screening:</b> {d.screening.score}/100 — {d.screening.rationale}</p>
          <p>Requisiti soddisfatti: {d.screening.matched_requirements.join(", ") || "-"} · mancanti: {d.screening.missing_requirements.join(", ") || "-"}</p>
        </>
      )}
      {ev && (
        <p><b>Colloquio AI:</b> {ev.score}/100 — {ev.summary}<br />
          Punti di forza: {ev.strengths?.join(", ") || "-"} · da migliorare: {ev.weaknesses?.join(", ") || "-"}</p>
      )}
      <details><summary>CV anonimizzato</summary><pre className="cv">{d.anonymized_cv}</pre></details>
      {d.interview_transcript.length > 0 && (
        <details><summary>Trascrizione del colloquio AI</summary>
          <div className="chat">{d.interview_transcript.map((m, i) => (
            <div key={i} className={`bubble ${m.sender}`}>
              {m.content || <i>Nessuna risposta entro il tempo</i>}
              {m.feedback && <div className="note"><b>{m.score}/100</b> {m.feedback}</div>}
            </div>
          ))}</div>
        </details>
      )}

      {d.status === "not_selected" && !d.can_decide && (
        <p><i>Esito già registrato (scartato in automatico se il punteggio finale era sotto il minimo dell'annuncio).</i></p>
      )}

      {d.can_decide && (
        <form onSubmit={outcome}>
          <p><b>Esito finale</b> (dopo il colloquio dal vivo)</p>
          <select value={decision} onChange={(e) => setDecision(e.target.value as "hired" | "not_selected")}>
            <option value="hired">Assunto</option>
            <option value="not_selected">Non selezionato</option>
          </select><br />
          {negative && (
            <>
              <textarea rows={3} style={{ width: "100%" }} placeholder="Feedback per il candidato (obbligatorio se l'esito è negativo)"
                value={feedback} onChange={(e) => setFeedback(e.target.value)} minLength={10} required /><br />
            </>
          )}
          <button type="submit">Invia esito</button>
        </form>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
