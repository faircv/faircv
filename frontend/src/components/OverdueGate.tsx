import { useState } from "react";
import type { Overdue } from "../api/types";
import ApplicationDetail from "./ApplicationDetail";

// Schermata che sostituisce tutto il sito finche' il recruiter ha esiti in ritardo da piu' di 30 giorni.
export default function OverdueGate({ overdue, onChange }: { overdue: Overdue[]; onChange: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div className="gate">
      <div className="gate-head">
        <span className="modal-icon" aria-hidden>🔒</span>
        <h2>Prima rispondi ai candidati in attesa</h2>
        <p>
          {overdue.length === 1 ? "Un candidato aspetta" : `${overdue.length} candidati aspettano`} l'esito da più di 30 giorni.
          Finché non rispondi a tutti non puoi vedere annunci e nuovi candidati. Poi il sito si sblocca da solo.
        </p>
      </div>
      {overdue.map((o) => (
        <div className="card" key={o.application_id}>
          <div className="row">
            <div><b>{o.job_title}</b><br />{o.pseudonym} · in attesa da {o.days_late} giorni</div>
            <button type="button" className={open === o.application_id ? "secondary" : undefined}
              onClick={() => setOpen(open === o.application_id ? null : o.application_id)}>
              {open === o.application_id ? "Chiudi" : "Rispondi"}
            </button>
          </div>
          {open === o.application_id && <ApplicationDetail appId={o.application_id} onChange={() => { setOpen(null); onChange(); }} />}
        </div>
      ))}
    </div>
  );
}
