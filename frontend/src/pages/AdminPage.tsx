import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Clock, Notification, SchedulerReport } from "../api/types";

// Pannello per la demo: orologio simulato, regola dei 30 giorni, e-mail simulate.
export default function AdminPage() {
  const [clock, setClock] = useState<Clock | null>(null);
  const [report, setReport] = useState<SchedulerReport | null>(null);
  const [outbox, setOutbox] = useState<Notification[]>([]);
  const [error, setError] = useState("");

  const load = () => {
    api.clock().then(setClock).catch((e) => setError(e.message));
    api.outbox().then(setOutbox).catch((e) => setError(e.message));
  };
  useEffect(load, []);

  const run = (p: Promise<unknown>) => p.then(load).catch((e) => setError(e.message));

  return (
    <>
      <h2>Pannello demo</h2>
      {error && <p className="error">{error}</p>}
      <div className="card">
        <h3>Orologio simulato</h3>
        <p>Data simulata: <b>{clock ? new Date(clock.now).toLocaleString("it-IT") : "-"}</b> (+{clock?.offset_days.toFixed(0)} giorni)</p>
        <button onClick={() => run(api.advanceClock(1))}>+1 giorno</button>{" "}
        <button onClick={() => run(api.advanceClock(31))}>+31 giorni</button>{" "}
        <button onClick={() => run(api.runScheduler().then(setReport))}>Applica regola dei 30 giorni</button>
        {report && (
          <p>Annunci sospesi: {report.suspended_jobs.length} · candidature scadute: {report.expired_applications.length} · notifiche inviate: {report.notifications_sent}</p>
        )}
      </div>
      <div className="card">
        <h3>E-mail simulate ({outbox.length})</h3>
        <table>
          <thead><tr><th>Data</th><th>Tipo</th><th>Oggetto</th><th>Testo</th></tr></thead>
          <tbody>
            {outbox.map((n) => (
              <tr key={n.id}><td>{new Date(n.sent_at).toLocaleString("it-IT")}</td><td>{n.kind}</td><td>{n.subject}</td><td>{n.body}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
