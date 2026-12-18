import { FormEvent, useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { interviewSocket } from "../api/client";
import type { WsServerMsg } from "../api/types";

type Line = { sender: "interviewer" | "candidate"; content: string };

export default function InterviewPage() {
  const { appId } = useParams();
  const [lines, setLines] = useState<Line[]>([]);
  const [answer, setAnswer] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(true); // l'Interviewer sta preparando la domanda
  const ws = useRef<WebSocket | null>(null);

  useEffect(() => {
    const sock = interviewSocket(appId!);
    sock.onmessage = (ev) => {
      const msg = JSON.parse(ev.data) as WsServerMsg;
      setWaiting(false);
      if (msg.type === "error") setError(msg.detail);
      else {
        setLines((l) => [...l, { sender: "interviewer", content: msg.content }]);
        if (msg.type === "completed") setDone(true);
      }
    };
    ws.current = sock;
    return () => sock.close();
  }, [appId]);

  function send(e: FormEvent) {
    e.preventDefault();
    if (!answer.trim()) return;
    ws.current?.send(JSON.stringify({ type: "answer", content: answer }));
    setLines((l) => [...l, { sender: "candidate", content: answer }]);
    setAnswer("");
    setWaiting(true);
  }

  return (
    <div className="card">
      <h2>Colloquio con l'Interviewer AI</h2>
      <div className="chat">
        {lines.map((l, i) => <div key={i} className={`bubble ${l.sender}`}>{l.content}</div>)}
        {waiting && !error && <div className="bubble interviewer typing">L'intervistatore sta scrivendo…</div>}
      </div>
      {error && <p className="error">{error}</p>}
      {!done && !error && (
        <form onSubmit={send}>
          <textarea rows={3} style={{ width: "100%" }} value={answer} onChange={(e) => setAnswer(e.target.value)} />
          <button type="submit" disabled={waiting}>Invia risposta</button>
        </form>
      )}
      {done && <p>Colloquio concluso. Riceverai l'esito via e-mail.</p>}
    </div>
  );
}
