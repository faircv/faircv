import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, getUser } from "../api/client";
import type { Job } from "../api/types";

export default function JobsPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [error, setError] = useState("");
  const user = getUser();
  const navigate = useNavigate();

  useEffect(() => { api.jobs().then(setJobs).catch((e) => setError(e.message)); }, []);

  async function apply(job: Job, file: File | undefined) {
    if (!file) return;
    // TODO Felice: mostrare l'informativa AI completa e chiedere il consenso esplicito prima dell'invio.
    if (!confirm("Il tuo CV sara' anonimizzato e valutato da un sistema di AI. Accetti l'informativa?")) return;
    try {
      await api.apply(job.id, file);
      navigate("/candidato");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <>
      <h2>Annunci aperti</h2>
      {error && <p className="error">{error}</p>}
      {jobs.map((j) => (
        <div className="card" key={j.id}>
          <h3>{j.title}</h3>
          <p>{j.description}</p>
          <p><b>Requisiti:</b> {j.requirements.join(", ")}</p>
          {user?.role === "candidate" && (
            <label>Candidati con il tuo CV (PDF):{" "}
              <input type="file" accept="application/pdf" onChange={(e) => apply(j, e.target.files?.[0])} />
            </label>
          )}
        </div>
      ))}
    </>
  );
}
