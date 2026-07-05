import { useExperimentBrowser } from "../hooks/useExperimentBrowser";
import { useEvalHealth } from "../hooks/useEvalHealth";
import { LeadershipPanel } from "./LeadershipPanel";

type ExperimentBrowserProps = {
  enabled: boolean;
  onOpenReview?: () => void;
};

function formatMs(value: number | null): string {
  if (value === null) {
    return "—";
  }
  return `${Math.round(value)} ms`;
}

function statusClass(status: string): string {
  const normalized = status.toUpperCase();
  if (normalized === "FINISHED") {
    return "pill pill--success";
  }
  if (normalized === "FAILED") {
    return "pill pill--danger";
  }
  if (normalized === "RUNNING") {
    return "pill pill--warn";
  }
  return "pill";
}

function routingClass(routing: string | null): string {
  if (!routing) {
    return "pill";
  }
  if (routing.includes("analysis")) {
    return "pill pill--accent";
  }
  return "pill pill--muted";
}

export function ExperimentBrowser({ enabled, onOpenReview }: ExperimentBrowserProps) {
  const { dashboard, loading, error, refresh } = useExperimentBrowser(enabled);
  const {
    health,
    loading: healthLoading,
    error: healthError,
    refresh: refreshHealth,
  } = useEvalHealth(enabled);

  function refreshAll() {
    void refresh();
    void refreshHealth();
  }

  return (
    <LeadershipPanel
      enabled={enabled}
      message="Experiment browser is disabled outside dev or without leadership access."
    >
      <div className="experiment-browser">
      <header className="panel__header">
        <div>
          <h2 className="panel__title">GenAI experiment</h2>
          <p className="panel__subtitle">
            Eval health and recent turn runs — aggregates only, no workspace links in the API.
          </p>
        </div>
        <div className="panel__actions">
          {onOpenReview ? (
            <button type="button" className="btn btn--ghost" onClick={onOpenReview}>
              Open Review
            </button>
          ) : null}
          <button type="button" className="btn btn--secondary" onClick={refreshAll} disabled={loading}>
            Refresh
          </button>
        </div>
      </header>

      {healthError ? (
        <p className="alert alert--error" role="alert">
          {healthError}
        </p>
      ) : null}
      {error ? (
        <p className="alert alert--error" role="alert">
          {error}
        </p>
      ) : null}

      {healthLoading && !health ? <p className="panel__status">Loading eval health…</p> : null}

      {health ? (
        <section className="stat-grid" aria-label="Eval health">
          <article className="stat-card">
            <p className="stat-card__label">Queue backlog</p>
            <p className="stat-card__value">
              {health.queue_pending_judge + health.queue_pending_mlflow}
            </p>
            <p className="stat-card__hint">
              {health.queue_pending_judge} judge · {health.queue_pending_mlflow} mlflow ·{" "}
              {health.queue_failed} failed
            </p>
          </article>
          <article className="stat-card">
            <p className="stat-card__label">Param coverage</p>
            <p className="stat-card__value">
              {health.mlflow_required_param_coverage_pct !== null
                ? `${health.mlflow_required_param_coverage_pct}%`
                : "—"}
            </p>
            <p className="stat-card__hint">
              Sampled {health.mlflow_turn_runs_sampled} recent turn runs
            </p>
          </article>
          <article className="stat-card">
            <p className="stat-card__label">Routing decisions</p>
            <p className="stat-card__value">{health.routing_pending}</p>
            <p className="stat-card__hint">
              pending (awaiting user is normal) · {health.routing_user} user decided
            </p>
          </article>
          <article className="stat-card">
            <p className="stat-card__label">Awaiting user</p>
            <p className="stat-card__value">{health.assignment_awaiting_user}</p>
            <p className="stat-card__hint">
              {health.assignment_judge_flagged_only} judge-only ·{" "}
              {health.assignment_user_confirmed} confirmed tasks
            </p>
          </article>
        </section>
      ) : null}

      {loading && !dashboard ? <p className="panel__status">Loading experiment…</p> : null}

      {dashboard ? (
        <>
          <section className="stat-grid" aria-label="Experiment summary">
            <article className="stat-card">
              <p className="stat-card__label">Experiment</p>
              <p className="stat-card__value stat-card__value--small">{dashboard.experiment_name}</p>
            </article>
            <article className="stat-card">
              <p className="stat-card__label">Recent runs</p>
              <p className="stat-card__value">{dashboard.run_count}</p>
              <p className="stat-card__hint">
                {dashboard.finished_count} finished · {dashboard.failed_count} failed
              </p>
            </article>
            <article className="stat-card">
              <p className="stat-card__label">Avg capture latency</p>
              <p className="stat-card__value">
                {dashboard.avg_capture_latency_ms !== null
                  ? `${Math.round(dashboard.avg_capture_latency_ms)} ms`
                  : "—"}
              </p>
              <p className="stat-card__hint">Last {dashboard.run_count} logged turns</p>
            </article>
          </section>

          <div className="run-list">
            {dashboard.runs.length === 0 ? (
              <p className="panel__status">No turn eval runs yet — chat, judge, then MLflow sidecar.</p>
            ) : (
              dashboard.runs.map((run) => (
                <article key={run.run_name} className="run-card">
                  <header className="run-card__header">
                    <div>
                      <h3 className="run-card__title">{run.run_name}</h3>
                      <p className="run-card__meta">
                        {run.start_time_ms !== null
                          ? new Date(run.start_time_ms).toLocaleString()
                          : "—"}
                      </p>
                    </div>
                    <div className="run-card__badges">
                      <span className={statusClass(run.status)}>{run.status}</span>
                      {run.judge_routing ? (
                        <span className={routingClass(run.judge_routing)}>{run.judge_routing}</span>
                      ) : null}
                      {run.judge_assignable === true ? (
                        <span className="pill pill--success">assignable</span>
                      ) : null}
                      {run.judge_assignable === false ? (
                        <span className="pill pill--muted">not assignable</span>
                      ) : null}
                    </div>
                  </header>

                  <div className="run-card__messages">
                    <div className="message-preview message-preview--user">
                      <span className="message-preview__label">User</span>
                      <p>{run.user_request_preview ?? "—"}</p>
                    </div>
                    <div className="message-preview message-preview--assistant">
                      <span className="message-preview__label">Assistant</span>
                      <p>{run.assistant_response_preview ?? "—"}</p>
                    </div>
                  </div>

                  <footer className="run-card__footer">
                    <span>Capture {formatMs(run.capture_latency_ms)}</span>
                    <span>Judge {formatMs(run.judge_latency_ms)}</span>
                  </footer>
                </article>
              ))
            )}
          </div>
        </>
      ) : null}
    </div>
    </LeadershipPanel>
  );
}
