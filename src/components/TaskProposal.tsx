import { useState } from "react";

import type { TaskProposalPreview } from "../hooks/useChat";
import { readError } from "../lib/api";

type TaskProposalProps = {
  sessionId: string;
  userId: string;
  proposal: TaskProposalPreview;
  restored?: boolean;
  onResolved: () => void;
};

type SavedProposal = {
  id: string;
  title: string;
  description: string | null;
};

export function TaskProposal({
  sessionId,
  userId,
  proposal,
  restored = false,
  onResolved,
}: TaskProposalProps) {
  const [title, setTitle] = useState(proposal.title);
  const [description, setDescription] = useState(proposal.description ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedTask, setSavedTask] = useState<{ id: string; title: string } | null>(null);

  async function saveProposal(): Promise<SavedProposal> {
    const response = await fetch("/api/task-proposals", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        title: title.trim(),
        description: description.trim() || null,
      }),
    });
    if (!response.ok) {
      throw new Error(await readError(response, "Failed to save proposal"));
    }
    return (await response.json()) as SavedProposal;
  }

  async function handleAccept() {
    if (busy || !title.trim()) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const saved = await saveProposal();
      const response = await fetch("/api/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          user_id: userId,
          user_confirmed: true,
          proposal_id: saved.id,
          title: title.trim(),
          description: description.trim() || null,
        }),
      });
      if (!response.ok) {
        throw new Error(await readError(response, "Failed to confirm task"));
      }
      const task = (await response.json()) as { id: string; title: string };
      setSavedTask(task);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Confirmation failed");
    } finally {
      setBusy(false);
    }
  }

  function handleReject() {
    if (busy) {
      return;
    }
    onResolved();
  }

  function handleDismiss() {
    onResolved();
  }

  if (savedTask) {
    return (
      <aside className="task-proposal task-proposal--success" aria-label="Task confirmed">
        <strong>Task saved</strong>
        <p>{savedTask.title}</p>
        <button type="button" className="task-proposal__btn" onClick={handleDismiss}>
          Dismiss
        </button>
      </aside>
    );
  }

  return (
    <aside className="task-proposal" aria-label="Review suggested task">
      <div className="task-proposal__head">
        <strong>Review suggested task</strong>
        {restored ? <span className="pill pill--warn">From last turn — not saved</span> : null}
      </div>
      <label className="task-proposal__field">
        Title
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
          rows={3}
        />
      </label>
      {error ? (
        <p className="chat__error" role="alert">
          {error}
        </p>
      ) : null}
      <div className="task-proposal__actions">
        <button
          type="button"
          className="task-proposal__btn task-proposal__btn--accept"
          onClick={handleAccept}
          disabled={busy || !title.trim()}
        >
          Accept
        </button>
        <button
          type="button"
          className="task-proposal__btn task-proposal__btn--reject"
          onClick={handleReject}
          disabled={busy}
        >
          Reject
        </button>
      </div>
    </aside>
  );
}
