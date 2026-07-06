import { useEffect, useState } from "react";

import { useAppSession } from "../context/AppSessionContext";
import { useAppUi } from "../context/AppUiContext";
import { useAppUser } from "../hooks/useAppUser";
import {
  acceptReviewTurn,
  dismissReviewTurn,
  rejectReviewTurn,
  useReviewTurns,
  type ReviewTurn,
} from "../hooks/useReviewTurns";
import { readReviewAwaitingOnly, writeReviewAwaitingOnly } from "../lib/uiStorage";
import { EvalWorkersTrigger } from "./EvalWorkersTrigger";
import { LeadershipPanel } from "./LeadershipPanel";
import { SessionFilterChip } from "./SessionRefChip";

type ReviewInboxProps = {
  enabled: boolean;
};

function assignmentLabel(source: string): string {
  return source.replaceAll("_", " ");
}

function sentimentClass(sentiment: string | null): string {
  if (sentiment === "positive") {
    return "pill pill--success";
  }
  if (sentiment === "negative") {
    return "pill pill--danger";
  }
  if (sentiment === "neutral") {
    return "pill pill--muted";
  }
  return "pill";
}

function defaultTaskTitle(turn: ReviewTurn): string {
  return turn.capture_task_title ?? turn.judge_suggested_title ?? "Task from leadership review";
}

function TurnCard({
  turn,
  onAction,
  onDirtyChange,
}: {
  turn: ReviewTurn;
  onAction: () => void;
  onDirtyChange: (dirty: boolean) => void;
}) {
  const initialTitle = defaultTaskTitle(turn);
  const initialDescription = turn.capture_task_description ?? "";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [title, setTitle] = useState(initialTitle);
  const [description, setDescription] = useState(initialDescription);

  const canDecide =
    turn.user_action === null &&
    !turn.confirmed_task_title &&
    (turn.capture_proposed_task || turn.judge_assignable === true);
  const canDismiss = turn.user_action === null && turn.decision_status !== "no_proposal";

  useEffect(() => {
    if (!canDecide) {
      onDirtyChange(false);
      return;
    }
    const dirty = title.trim() !== initialTitle.trim() || description.trim() !== initialDescription.trim();
    onDirtyChange(dirty);
  }, [canDecide, description, initialDescription, initialTitle, onDirtyChange, title]);

  async function runAction(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onDirtyChange(false);
      onAction();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className={`review-card${turn.assignment_source === "awaiting_user" ? " review-card--highlight" : ""}`}>
      <header className="review-card__header">
        <div>
          <h3 className="review-card__title">Turn {turn.turn_index + 1}</h3>
          <p className="review-card__meta">{assignmentLabel(turn.assignment_source)}</p>
        </div>
        <div className="review-card__badges">
          {turn.judge_sentiment ? (
            <span className={sentimentClass(turn.judge_sentiment)}>{turn.judge_sentiment}</span>
          ) : null}
          {turn.judge_assignable === true ? (
            <span className="pill pill--accent">judge flagged</span>
          ) : null}
          {turn.capture_proposed_task ? (
            <span className="pill pill--warn">capture proposal</span>
          ) : null}
          {turn.confirmed_task_title ? (
            <span className="pill pill--success">user task</span>
          ) : null}
          {turn.user_overrides_judge === true ? (
            <span className="pill pill--danger">user overrides judge</span>
          ) : null}
        </div>
      </header>

      <dl className="review-card__grid">
        <div>
          <dt>Decision</dt>
          <dd>{turn.decision_status.replaceAll("_", " ")}</dd>
        </div>
        <div>
          <dt>Authoritative</dt>
          <dd>{turn.authoritative_decision}</dd>
        </div>
        <div>
          <dt>Judge assignable</dt>
          <dd>{turn.judge_assignable === null ? "—" : turn.judge_assignable ? "yes" : "no"}</dd>
        </div>
        <div>
          <dt>Capture proposal</dt>
          <dd>{turn.capture_proposed_task ? "yes" : "no"}</dd>
        </div>
      </dl>

      {turn.judge_themes.length > 0 ? (
        <p className="review-card__themes">
          <strong>Themes:</strong> {turn.judge_themes.join(", ")}
        </p>
      ) : null}

      {turn.judge_rationale ? (
        <p className="review-card__rationale">{turn.judge_rationale}</p>
      ) : null}

      <div className="run-card__messages">
        <div className="message-preview message-preview--user">
          <span className="message-preview__label">User</span>
          <p>{turn.user_message_preview ?? "—"}</p>
        </div>
        <div className="message-preview message-preview--assistant">
          <span className="message-preview__label">Assistant</span>
          <p>{turn.assistant_message_preview ?? "—"}</p>
        </div>
      </div>

      {canDecide ? (
        <div className="review-card__form">
          <p className="review-card__draft-note">Edits are drafts until you Accept or Reject.</p>
          <label className="task-proposal__field">
            Task title
            <input
              type="text"
              className="chat__input"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              disabled={busy}
              maxLength={500}
            />
          </label>
          <label className="task-proposal__field">
            Description
            <textarea
              className="task-proposal__textarea"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              disabled={busy}
              maxLength={4000}
              rows={2}
            />
          </label>
        </div>
      ) : null}

      {turn.confirmed_task_title ? (
        <p className="review-card__task">
          <strong>Confirmed task:</strong> {turn.confirmed_task_title}
        </p>
      ) : null}

      {error ? (
        <p className="alert alert--error" role="alert">
          {error}
        </p>
      ) : null}

      <footer className="review-card__actions">
        {canDecide ? (
          <>
            <button
              type="button"
              className="btn btn--primary"
              disabled={busy || !title.trim()}
              onClick={() =>
                void runAction(() =>
                  acceptReviewTurn(turn.turn_ref, {
                    title: title.trim(),
                    description: description.trim() || null,
                  }),
                )
              }
            >
              Accept
            </button>
            <button
              type="button"
              className="btn btn--secondary"
              disabled={busy}
              onClick={() => void runAction(() => rejectReviewTurn(turn.turn_ref))}
            >
              Reject
            </button>
          </>
        ) : null}
        {canDismiss ? (
          <button
            type="button"
            className="btn btn--ghost"
            disabled={busy}
            onClick={() => void runAction(() => dismissReviewTurn(turn.turn_ref))}
          >
            Dismiss
          </button>
        ) : null}
      </footer>
    </article>
  );
}

export function ReviewInbox({ enabled }: ReviewInboxProps) {
  const fallback = import.meta.env.VITE_USER_ID ?? "dev-user";
  const { userId, leadershipEligible } = useAppUser(fallback);
  const { sessionRef, setReviewFormDirty } = useAppSession();
  const { filterToCurrentChat, setFilterToCurrentChat } = useAppUi();
  const [awaitingOnly, setAwaitingOnly] = useState(
    () => readReviewAwaitingOnly(userId) ?? true,
  );
  const [dirtyCard, setDirtyCard] = useState(false);

  useEffect(() => {
    setReviewFormDirty(dirtyCard);
  }, [dirtyCard, setReviewFormDirty]);

  useEffect(() => {
    writeReviewAwaitingOnly(userId, awaitingOnly);
  }, [awaitingOnly, userId]);

  const sessionFilter = filterToCurrentChat && sessionRef ? sessionRef : undefined;
  const { page, loading, error, refresh } = useReviewTurns(enabled, {
    awaiting_user: awaitingOnly ? true : undefined,
    session_ref: sessionFilter,
  });

  return (
    <LeadershipPanel
      enabled={enabled}
      message="Review tab is disabled outside dev or without leadership access."
    >
      <div className="review-inbox">
        <header className="panel__header">
          <div>
            <h2 className="panel__title">Review</h2>
            <p className="panel__subtitle">
              Run judge and MLflow, then Accept, Reject, or Dismiss — aligned with your active chat when filtered.
            </p>
          </div>
          <div className="panel__actions">
            <label className="review-filter">
              <input
                type="checkbox"
                checked={awaitingOnly}
                onChange={(event) => setAwaitingOnly(event.target.checked)}
              />
              Awaiting user only
            </label>
            <button type="button" className="btn btn--secondary" onClick={refresh} disabled={loading}>
              Refresh
            </button>
          </div>
        </header>

        <SessionFilterChip
          sessionRef={sessionRef}
          enabled={filterToCurrentChat}
          onClear={() => setFilterToCurrentChat(false)}
        />
        {sessionRef && !filterToCurrentChat ? (
          <button
            type="button"
            className="btn btn--ghost btn--sm session-filter-toggle"
            onClick={() => setFilterToCurrentChat(true)}
          >
            Filter to current chat ({sessionRef})
          </button>
        ) : null}

        <EvalWorkersTrigger leadershipEligible={leadershipEligible} />

        {error ? (
          <p className="alert alert--error" role="alert">
            {error}
          </p>
        ) : null}

        {loading && !page ? <p className="panel__status">Loading review turns…</p> : null}

        {page ? (
          <>
            <p className="panel__status">
              {page.total} turn{page.total === 1 ? "" : "s"}
              {awaitingOnly ? " awaiting user" : ""}
              {sessionFilter ? " in current chat" : ""}
            </p>
            <div className="review-list">
              {page.turns.length === 0 ? (
                <p className="panel__status">No turns match the current filter.</p>
              ) : (
                page.turns.map((turn) => (
                  <TurnCard
                    key={turn.turn_ref}
                    turn={turn}
                    onAction={refresh}
                    onDirtyChange={setDirtyCard}
                  />
                ))
              )}
            </div>
          </>
        ) : null}
      </div>
    </LeadershipPanel>
  );
}
