import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, setSession } from "../api/client";

export default function LoginPage() {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState<"candidate" | "recruiter">("candidate");
  const [error, setError] = useState("");
  const navigate = useNavigate();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const t = mode === "login" ? await api.login(email, password) : await api.register(email, password, fullName, role);
      setSession(t);
      navigate(t.user.role === "candidate" ? "/candidato" : "/recruiter");
      location.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form className="card" onSubmit={submit}>
      <h2>{mode === "login" ? "Accedi" : "Registrati"}</h2>
      {mode === "register" && (
        <>
          <input placeholder="Nome e cognome" value={fullName} onChange={(e) => setFullName(e.target.value)} required /><br />
          <select value={role} onChange={(e) => setRole(e.target.value as "candidate" | "recruiter")}>
            <option value="candidate">Candidato</option>
            <option value="recruiter">Recruiter</option>
          </select><br />
        </>
      )}
      <input type="email" placeholder="E-mail" value={email} onChange={(e) => setEmail(e.target.value)} required /><br />
      <input type="password" placeholder="Password (min 8)" value={password} onChange={(e) => setPassword(e.target.value)} required /><br />
      <button type="submit">{mode === "login" ? "Entra" : "Crea account"}</button>{" "}
      <button type="button" onClick={() => setMode(mode === "login" ? "register" : "login")}>
        {mode === "login" ? "Non hai un account?" : "Hai gia' un account?"}
      </button>
      {error && <p className="error">{error}</p>}
    </form>
  );
}
