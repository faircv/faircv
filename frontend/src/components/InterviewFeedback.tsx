import type { CandidateEvaluation } from "../api/types";

// Feedback generale del colloquio AI, mostrato al candidato (in fondo alla chat e in "Le mie candidature").
export default function InterviewFeedback({ evaluation }: { evaluation: CandidateEvaluation }) {
  return (
    <div className="feedback-card">
      <p>{evaluation.candidate_feedback}</p>
      {evaluation.strengths.length > 0 && (
        <><b>👍 Punti di forza</b><ul>{evaluation.strengths.map((s) => <li key={s}>{s}</li>)}</ul></>
      )}
      {evaluation.weaknesses.length > 0 && (
        <><b>🎯 Da migliorare</b><ul>{evaluation.weaknesses.map((s) => <li key={s}>{s}</li>)}</ul></>
      )}
    </div>
  );
}
