import { useEvalWorkers } from "../hooks/useEvalWorkers";

type EvalWorkersTriggerProps = {
  leadershipEligible: boolean | null;
};

export function EvalWorkersTrigger({ leadershipEligible }: EvalWorkersTriggerProps) {
  const {
    runJudge,
    runMlflowSidecar,
    judgeRunning,
    mlflowRunning,
    error,
    judgeStatus,
    mlflowStatus,
  } = useEvalWorkers();

  const blocked = leadershipEligible === false;

  return (
    <section className="eval-workers" aria-label="Eval workers">
      <p className="eval-workers__hint">
        After chat turns enqueue, run the judge worker first, then the MLflow sidecar. Refresh the
        inbox below to act on flagged turns.
        {blocked ? (
          <span className="eval-workers__warn">
            {" "}
            Your account is not on the leadership allowlist for eval job triggers.
          </span>
        ) : null}
      </p>
      <div className="eval-workers__row">
        <button
          type="button"
          className="eval-workers__btn eval-workers__btn--primary"
          onClick={runJudge}
          disabled={judgeRunning || blocked}
          aria-busy={judgeRunning}
        >
          {judgeRunning ? "Running judge…" : "Run judge worker"}
        </button>
        <button
          type="button"
          className="eval-workers__btn"
          onClick={runMlflowSidecar}
          disabled={mlflowRunning || blocked}
          aria-busy={mlflowRunning}
        >
          {mlflowRunning ? "Running MLflow…" : "Run MLflow sidecar"}
        </button>
      </div>
      {judgeStatus ? (
        <p className="eval-workers__status eval-workers__status--success" role="status">
          {judgeStatus}
        </p>
      ) : null}
      {mlflowStatus ? (
        <p className="eval-workers__status eval-workers__status--success" role="status">
          {mlflowStatus}
        </p>
      ) : null}
      {error ? (
        <p className="chat__error" role="alert">
          {error}
        </p>
      ) : null}
    </section>
  );
}
