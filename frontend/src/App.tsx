import { useCallback, useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, getUser, setSession, SUSPENDED_EVENT } from "./api/client";
import type { Overdue } from "./api/types";
import { InterviewProvider } from "./components/InterviewWidget";
import Modal from "./components/Modal";
import OverdueGate from "./components/OverdueGate";
import LoginPage from "./pages/LoginPage";
import JobsPage from "./pages/JobsPage";
import CandidatePage from "./pages/CandidatePage";
import InterviewPage from "./pages/InterviewPage";
import RecruiterPage from "./pages/RecruiterPage";
import AdminPage from "./pages/AdminPage";

// Esiti in ritardo del recruiter: null = non ancora noti. Si ricontrollano a ogni cambio pagina e ogni minuto.
function useOverdue(isRecruiter: boolean) {
  const [overdue, setOverdue] = useState<Overdue[] | null>(null);
  const [unlocked, setUnlocked] = useState(false); // appena sbloccato: mostra il popup
  const { pathname } = useLocation();
  const refresh = useCallback(() => {
    if (!isRecruiter) return;
    api.overdue()
      .then((list) => setOverdue((prev) => {
        if (prev?.length && !list.length) setUnlocked(true);
        return list;
      }))
      .catch(() => setOverdue((prev) => prev ?? [])); // in caso di errore decide comunque il backend
  }, [isRecruiter]);
  useEffect(refresh, [refresh, pathname]);
  useEffect(() => {
    const t = window.setInterval(refresh, 60_000);
    window.addEventListener(SUSPENDED_EVENT, refresh);
    return () => { window.clearInterval(t); window.removeEventListener(SUSPENDED_EVENT, refresh); };
  }, [refresh]);
  return { overdue, refresh, unlocked, dismiss: () => setUnlocked(false) };
}

export default function App() {
  const user = getUser();
  const navigate = useNavigate();
  const isRecruiter = user?.role === "recruiter";
  const { overdue, refresh, unlocked, dismiss } = useOverdue(isRecruiter);
  const checking = isRecruiter && overdue === null;
  const blocked = isRecruiter && Boolean(overdue?.length);

  return (
    <InterviewProvider key={user?.id ?? "ospite"} enabled={user?.role === "candidate"}>
      <nav>
        <strong>FairCV</strong>
        {!blocked && !checking && (
          <>
            <Link to="/">Annunci</Link>
            {user?.role === "candidate" && <Link to="/candidato">Le mie candidature</Link>}
            {user?.role !== "candidate" && user && <Link to="/recruiter">Area recruiter</Link>}
            {user?.role === "admin" && <Link to="/admin">Pannello demo</Link>}
          </>
        )}
        <span className="spacer" />
        {user ? (
          <button onClick={() => { setSession(null); navigate("/login"); }}>Esci ({user.full_name})</button>
        ) : (
          <Link to="/login">Accedi</Link>
        )}
      </nav>
      <main>
        {checking ? <p>Caricamento…</p> : blocked ? <OverdueGate overdue={overdue!} onChange={refresh} /> : (
          <Routes>
            <Route path="/" element={<JobsPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/candidato" element={<CandidatePage />} />
            <Route path="/colloquio/:appId" element={<InterviewPage />} />
            <Route path="/recruiter" element={<RecruiterPage />} />
            <Route path="/admin" element={<AdminPage />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        )}
      </main>
      {unlocked && !blocked && (
        <Modal title="Account riattivato" icon="✅" onClose={dismiss} footer={<button type="button" onClick={dismiss}>Continua</button>}>
          <p>Hai risposto a tutti i candidati in attesa: puoi tornare a usare il sito.</p>
        </Modal>
      )}
    </InterviewProvider>
  );
}
