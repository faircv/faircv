import { useEffect } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useInterview } from "../components/InterviewWidget";

// Il colloquio ora e' una finestra a comparsa (components/InterviewWidget.tsx).
// Questa pagina serve solo ai vecchi link /colloquio/<id>: apre la finestra e torna alle candidature.
export default function InterviewPage() {
  const { appId } = useParams();
  const open = useInterview();
  const navigate = useNavigate();
  useEffect(() => {
    api.myApplications()
      .then((apps) => {
        const app = apps.find((a) => a.id === appId);
        if (app && ["interview_pending", "interview_in_progress"].includes(app.status)) open(app);
      })
      .catch(() => {})
      .finally(() => navigate("/candidato", { replace: true }));
  }, [appId, navigate, open]);
  return <p>Apro il colloquio…</p>;
}
