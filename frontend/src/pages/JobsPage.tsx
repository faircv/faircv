import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError, getUser } from "../api/client";
import type { Job } from "../api/types";
import Modal from "../components/Modal";

type Popup =
  | { kind: "consent"; job: Job; file: File }
  | { kind: "duplicate"; job: Job }
  | { kind: "error"; message: string };

const MAX_MB = 5;

export default function JobsPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [applied, setApplied] = useState<Set<string>>(new Set()); // annunci a cui il candidato ha gia' inviato il CV
  const [popup, setPopup] = useState<Popup | null>(null);
  const [consent, setConsent] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const isCandidate = getUser()?.role === "candidate";
  const navigate = useNavigate();
  const close = () => setPopup(null);

  useEffect(() => {
    api.jobs().then(setJobs).catch((e) => setError(e.message));
    if (isCandidate) api.myApplications().then((a) => setApplied(new Set(a.map((x) => x.job_id)))).catch(() => {});
  }, [isCandidate]);

  function choose(job: Job, input: HTMLInputElement) {
    const file = input.files?.[0];
    input.value = ""; // cosi' si puo' scegliere di nuovo lo stesso file
    if (!file) return;
    if (applied.has(job.id)) return setPopup({ kind: "duplicate", job });
    if (file.type !== "application/pdf" || file.size > MAX_MB * 1024 * 1024)
      return setPopup({ kind: "error", message: `Il CV deve essere un file PDF di massimo ${MAX_MB} MB.` });
    setConsent(false);
    setPopup({ kind: "consent", job, file });
  }

  async function send(job: Job, file: File) {
    setSending(true);
    try {
      await api.apply(job.id, file);
      navigate("/candidato");
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setApplied((s) => new Set(s).add(job.id));
        setPopup({ kind: "duplicate", job });
      } else setPopup({ kind: "error", message: (e as Error).message });
    } finally {
      setSending(false);
    }
  }

  return (
    <>
      <h2>Annunci aperti</h2>
      {error && <p className="error">{error}</p>}
      {jobs.map((j) => (
        <div className="card" key={j.id}>
          <div className="row">
            <h3>{j.title}</h3>
            {applied.has(j.id) && <span className="pill">Già candidato</span>}
          </div>
          <p>{j.description}</p>
          <p className="chips">{j.requirements.map((r) => <span key={r}>{r}</span>)}</p>
          {isCandidate && (
            <label className="upload">
              📄 Candidati con il tuo CV (PDF)
              <input type="file" accept="application/pdf" onChange={(e) => choose(j, e.target)} />
            </label>
          )}
        </div>
      ))}

      {popup?.kind === "consent" && (
        <Modal title="Come useremo il tuo CV" icon="🛡️" onClose={sending ? undefined : close}
          footer={<>
            <button type="button" className="secondary" disabled={sending} onClick={close}>Annulla</button>
            <button type="button" disabled={!consent || sending} onClick={() => send(popup.job, popup.file)}>
              {sending ? "Invio in corso…" : "Invia candidatura"}
            </button>
          </>}>
          <p>Stai inviando <b>{popup.file.name}</b> per <b>{popup.job.title}</b>.</p>
          <ul>
            <li><b>Anonimizzazione:</b> prima della valutazione togliamo nome, contatti, data di nascita e altri dati personali.</li>
            <li><b>Valutazione con l'AI:</b> un sistema di intelligenza artificiale (Google Gemini) confronta il CV anonimo con
              i requisiti. Sotto il punteggio minimo dell'annuncio la candidatura viene scartata in automatico, con un feedback.</li>
            <li><b>Colloquio in chat:</b> se superi la valutazione, l'AI ti fa 5 domande a tempo.</li>
            <li><b>Chi vede i tuoi dati:</b> il recruiter vede nome e CV originale solo da 1 ora prima del colloquio dal vivo.
              Il PDF è conservato cifrato e viene cancellato se vieni scartato in automatico.</li>
          </ul>
          <label className="check">
            <input type="checkbox" checked={consent} disabled={sending} onChange={(e) => setConsent(e.target.checked)} />
            Ho letto l'informativa e accetto la valutazione con l'AI.
          </label>
        </Modal>
      )}
      {popup?.kind === "duplicate" && (
        <Modal title="Ti sei già candidato" icon="📌" onClose={close}
          footer={<>
            <button type="button" className="secondary" onClick={close}>Chiudi</button>
            <button type="button" onClick={() => navigate("/candidato")}>Vai alle mie candidature</button>
          </>}>
          <p>Hai già inviato il tuo CV per <b>{popup.job.title}</b>. Si può inviare una sola candidatura per annuncio,
            quindi il nuovo file non è stato caricato.</p>
        </Modal>
      )}
      {popup?.kind === "error" && (
        <Modal title="CV non inviato" icon="⚠️" onClose={close} footer={<button type="button" onClick={close}>Ho capito</button>}>
          <p>{popup.message}</p>
        </Modal>
      )}
    </>
  );
}
