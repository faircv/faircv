import { createContext, FormEvent, ReactNode, useCallback, useContext, useEffect, useRef, useState } from "react";
import { INTERVIEW_KEY, interviewSocket } from "../api/client";
import type { Application, Interview, WsClientMsg, WsServerMsg } from "../api/types";
import InterviewFeedback from "./InterviewFeedback";
import Modal from "./Modal";

// Colloquio con l'AI in una finestra a comparsa che resta aperta mentre si naviga nel sito.
// Si puo' ridurre a icona (in basso a destra) e si riapre da sola dopo il ricaricamento della pagina.

type Active = { appId: string; jobTitle: string; minimized: boolean };
type OpenInterview = (app: Pick<Application, "id" | "job_title" | "status">) => void;

const Ctx = createContext<OpenInterview>(() => {});
export const useInterview = () => useContext(Ctx);

function readActive(): Active | null {
  try {
    return JSON.parse(localStorage.getItem(INTERVIEW_KEY) ?? "null");
  } catch {
    return null;
  }
}

export function InterviewProvider({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const [active, setActive] = useState<Active | null>(() => (enabled ? readActive() : null));
  const [intro, setIntro] = useState<Active | null>(null); // regole mostrate prima di far partire il timer

  useEffect(() => {
    if (!enabled) return;
    if (active) localStorage.setItem(INTERVIEW_KEY, JSON.stringify(active));
    else localStorage.removeItem(INTERVIEW_KEY);
  }, [active, enabled]);

  const open = useCallback<OpenInterview>((app) => {
    const next = { appId: app.id, jobTitle: app.job_title, minimized: false };
    if (app.status === "interview_pending") setIntro(next);
    else setActive(next);
  }, []);

  return (
    <Ctx.Provider value={open}>
      {children}
      {intro && (
        <Modal title="Prima di iniziare" icon="💬" onClose={() => setIntro(null)}
          footer={<>
            <button type="button" className="secondary" onClick={() => setIntro(null)}>Più tardi</button>
            <button type="button" onClick={() => { setActive(intro); setIntro(null); }}>Inizia il colloquio</button>
          </>}>
          <p>Colloquio per <b>{intro.jobTitle}</b>:</p>
          <ul>
            <li><b>5 domande</b>, dalla più semplice alla più specifica.</li>
            <li>Ogni domanda ha un <b>tempo massimo</b>, più lungo per quelle difficili. Allo scadere viene inviato quello che hai scritto.</li>
            <li>Il timer <b>non si ferma</b> se riduci la finestra, ricarichi o chiudi la pagina.</li>
            <li>Dopo ogni risposta ricevi un breve commento, alla fine un feedback generale.</li>
          </ul>
        </Modal>
      )}
      {active && (
        <InterviewWindow key={active.appId} active={active}
          setMinimized={(minimized) => setActive({ ...active, minimized })} onClose={() => setActive(null)} />
      )}
    </Ctx.Provider>
  );
}

type Line = { sender: "interviewer" | "candidate"; content: string; feedback?: string | null };
type Question = Extract<WsServerMsg, { type: "question" }> & { deadline: number };
type Phase = "connecting" | "thinking" | "final" | "answer" | "done" | "error";

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const draftKey = (questionId: string) => `faircv_draft_${questionId}`;

function InterviewWindow({ active, setMinimized, onClose }: {
  active: Active; setMinimized: (m: boolean) => void; onClose: () => void;
}) {
  const [lines, setLines] = useState<Line[]>([]);
  const [question, setQuestion] = useState<Question | null>(null);
  const [answer, setAnswer] = useState("");
  const [phase, setPhase] = useState<Phase>("connecting");
  const [error, setError] = useState({ detail: "", retry: false });
  const [result, setResult] = useState<Interview | null>(null);
  const [attempt, setAttempt] = useState(0); // cambia per riconnettersi
  const [now, setNow] = useState(Date.now());
  const ws = useRef<WebSocket | null>(null);
  const pending = useRef<Question | null>(null); // domanda senza risposta, leggibile dentro gli eventi del WebSocket
  const chat = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const { minimized } = active;

  const setPending = (q: Question | null) => { pending.current = q; setQuestion(q); };

  useEffect(() => {
    let live = true; // false dopo la chiusura di questo collegamento: i suoi messaggi vanno ignorati
    let finished = false;
    let timer: number | undefined;
    const sock = interviewSocket(active.appId);
    ws.current = sock;
    sock.onmessage = (ev) => {
      if (!live) return;
      const msg = JSON.parse(ev.data) as WsServerMsg;
      switch (msg.type) {
        case "history":
          setPending(null);
          setLines(msg.messages);
          break;
        case "thinking":
          // Il server ha chiuso la domanda per tempo scaduto prima che il browser inviasse la risposta.
          if (pending.current) setLines((l) => [...l, { sender: "candidate", content: "" }]);
          setPending(null);
          setPhase(msg.final ? "final" : "thinking");
          break;
        case "feedback":
          setLines((l) => l.map((x, i) => (i === l.length - 1 ? { ...x, feedback: msg.content } : x)));
          break;
        case "question":
          setLines((l) => [...l, { sender: "interviewer", content: msg.content }]);
          setNow(Date.now());
          setAnswer(sessionStorage.getItem(draftKey(msg.id)) ?? "");
          setPending({ ...msg, deadline: Date.now() + msg.seconds_left * 1000 });
          setPhase("answer");
          break;
        case "completed":
          finished = true;
          setPending(null);
          setLines((l) => [...l, { sender: "interviewer", content: msg.content }]);
          setResult(msg.interview);
          setPhase("done");
          break;
        case "error":
          finished = true;
          setPending(null);
          setError(msg);
          setPhase("error");
      }
    };
    sock.onclose = () => {
      if (!live || finished) return;
      setPhase("connecting"); // connessione caduta: riprova da solo, il server rimanda tutto
      timer = window.setTimeout(() => setAttempt((n) => n + 1), 2000);
    };
    return () => { live = false; window.clearTimeout(timer); sock.close(); };
  }, [active.appId, attempt]);

  const submit = useCallback((content: string) => {
    const q = pending.current;
    if (!q || ws.current?.readyState !== WebSocket.OPEN) return;
    const msg: WsClientMsg = { type: "answer", question_id: q.id, content };
    ws.current.send(JSON.stringify(msg));
    sessionStorage.removeItem(draftKey(q.id));
    setPending(null);
    setLines((l) => [...l, { sender: "candidate", content }]);
    setAnswer("");
    setPhase(q.number === q.total ? "final" : "thinking");
  }, []);

  // Timer: allo scadere invia quello che e' stato scritto fin li'.
  useEffect(() => {
    if (!question) return;
    const t = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(t);
  }, [question]);
  const left = question ? Math.max(0, Math.ceil((question.deadline - now) / 1000)) : null;
  useEffect(() => { if (left === 0) submit(answer.trim()); }, [left, answer, submit]);

  useEffect(() => { chat.current?.scrollTo({ top: chat.current.scrollHeight, behavior: "smooth" }); }, [lines, phase, minimized]);
  useEffect(() => { if (question && !minimized) input.current?.focus(); }, [question, minimized]);

  const urgent = left !== null && left <= 15;
  return (
    <>
      <section className={`iv-window${minimized ? " minimized" : ""}`} aria-label="Colloquio con l'AI" inert={minimized}>
        <header className="iv-title">
          <span>💬 Colloquio · {active.jobTitle}</span>
          <button type="button" className="icon-btn" title="Riduci a icona" aria-label="Riduci a icona" onClick={() => setMinimized(true)}>–</button>
          {(phase === "done" || phase === "error") && (
            <button type="button" className="icon-btn" title="Chiudi" aria-label="Chiudi" onClick={onClose}>✕</button>
          )}
        </header>
        {question && left !== null && (
          <div className={`iv-timer${urgent ? " urgent" : ""}`}>
            <span>Domanda {question.number} di {question.total} · {question.label}</span>
            <b role="timer">⏱ {mmss(left)}</b>
            <i style={{ width: `${Math.min(100, (100 * left) / question.seconds)}%` }} />
          </div>
        )}
        <div className="chat iv-chat" ref={chat} aria-live="polite">
          {lines.map((l, i) => (
            <div key={i} className={`bubble ${l.sender}`}>
              {l.content || <i>Nessuna risposta entro il tempo</i>}
              {l.feedback && <div className="note">💡 {l.feedback}</div>}
            </div>
          ))}
          {phase === "connecting" && <div className="bubble interviewer typing">Collegamento in corso…</div>}
          {phase === "thinking" && <div className="bubble interviewer typing">L'intervistatore sta leggendo e scrivendo…</div>}
          {phase === "final" && <div className="bubble interviewer typing">Hai finito! Preparo il tuo feedback, ci vuole qualche secondo…</div>}
          {result?.evaluation && <InterviewFeedback evaluation={result.evaluation} />}
          {phase === "done" && <p className="hint">Trovi l'esito e il feedback anche in "Le mie candidature".</p>}
          {phase === "error" && (
            <div className="error">
              {error.detail}{" "}
              {error.retry && (
                <><br />Le tue risposte sono salvate.{" "}
                  <button type="button" onClick={() => { setPhase("connecting"); setAttempt((n) => n + 1); }}>Riprova</button></>
              )}
            </div>
          )}
        </div>
        {phase !== "done" && phase !== "error" && (
          <form className="iv-form" onSubmit={(e: FormEvent) => { e.preventDefault(); if (answer.trim()) submit(answer.trim()); }}>
            <textarea ref={input} rows={3} maxLength={4000} value={answer} disabled={!question} aria-label="La tua risposta"
              placeholder={question ? "Scrivi la tua risposta…" : "Aspetta la prossima domanda…"}
              onChange={(e) => {
                setAnswer(e.target.value);
                if (question) sessionStorage.setItem(draftKey(question.id), e.target.value);
              }} />
            <button type="submit" disabled={!question || !answer.trim()}>Invia</button>
          </form>
        )}
      </section>
      {minimized && (
        <button type="button" className={`iv-fab${urgent ? " urgent" : ""}`} onClick={() => setMinimized(false)}
          aria-label="Riapri il colloquio" title="Riapri il colloquio">
          💬{left !== null && <span className="badge">{mmss(left)}</span>}
          {phase === "done" && <span className="badge">✓</span>}
        </button>
      )}
    </>
  );
}
