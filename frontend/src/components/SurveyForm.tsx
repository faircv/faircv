import { FormEvent, useState } from "react";
import { api } from "../api/client";

// Questionario di soddisfazione del candidato, dopo l'esito (POST /applications/{id}/survey).
export default function SurveyForm({ appId }: { appId: string }) {
  const [rating, setRating] = useState(5);
  const [fairness, setFairness] = useState(5);
  const [comment, setComment] = useState("");
  const [sent, setSent] = useState(localStorage.getItem(`survey_${appId}`) === "1");
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api.survey(appId, { rating, perceived_fairness: fairness, comment: comment || null });
    } catch (err) {
      if (!(err as Error).message.includes("gia'")) return setError((err as Error).message);
    }
    localStorage.setItem(`survey_${appId}`, "1");
    setSent(true);
  }

  if (sent) return <p>Grazie per il tuo feedback!</p>;
  const scale = (v: number, set: (n: number) => void) => (
    <select value={v} onChange={(e) => set(Number(e.target.value))}>
      {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
    </select>
  );
  return (
    <form onSubmit={submit} className="survey">
      <p><b>Com'è andata?</b></p>
      <label>Soddisfazione generale (1-5): {scale(rating, setRating)}</label><br />
      <label>Quanto ti è sembrato equo il processo (1-5): {scale(fairness, setFairness)}</label><br />
      <textarea rows={2} style={{ width: "100%" }} placeholder="Commento (facoltativo)" value={comment} onChange={(e) => setComment(e.target.value)} /><br />
      <button type="submit">Invia</button>
      {error && <p className="error">{error}</p>}
    </form>
  );
}
