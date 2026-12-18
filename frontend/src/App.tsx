import { Link, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { getUser, setSession } from "./api/client";
import LoginPage from "./pages/LoginPage";
import JobsPage from "./pages/JobsPage";
import CandidatePage from "./pages/CandidatePage";
import InterviewPage from "./pages/InterviewPage";
import RecruiterPage from "./pages/RecruiterPage";
import AdminPage from "./pages/AdminPage";

export default function App() {
  const user = getUser();
  const navigate = useNavigate();
  return (
    <>
      <nav>
        <strong>FairCV</strong>
        <Link to="/">Annunci</Link>
        {user?.role === "candidate" && <Link to="/candidato">Le mie candidature</Link>}
        {user?.role !== "candidate" && user && <Link to="/recruiter">Area recruiter</Link>}
        {user?.role === "admin" && <Link to="/admin">Pannello demo</Link>}
        <span className="spacer" />
        {user ? (
          <button onClick={() => { setSession(null); navigate("/login"); }}>Esci ({user.full_name})</button>
        ) : (
          <Link to="/login">Accedi</Link>
        )}
      </nav>
      <main>
        <Routes>
          <Route path="/" element={<JobsPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/candidato" element={<CandidatePage />} />
          <Route path="/colloquio/:appId" element={<InterviewPage />} />
          <Route path="/recruiter" element={<RecruiterPage />} />
          <Route path="/admin" element={<AdminPage />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
    </>
  );
}
