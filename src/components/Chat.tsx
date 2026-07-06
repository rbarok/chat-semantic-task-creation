import { FormEvent, useId, useRef, useEffect } from "react";

import { useAppSession } from "../context/AppSessionContext";
import { useAppUi } from "../context/AppUiContext";
import { useAppUser } from "../hooks/useAppUser";
import { useChat } from "../hooks/useChat";
import { EvalWorkersTrigger } from "./EvalWorkersTrigger";
import { ChatLoadingState, SessionBanner } from "./SessionBanner";
import { TaskProposal } from "./TaskProposal";

export function Chat() {
  const fallback = import.meta.env.VITE_USER_ID ?? "dev-user";
  const { userId, leadershipEligible } = useAppUser(fallback);
  const { setTab } = useAppUi();
  const {
    confirmStartNewConversation,
    startNewSession,
    restorePhase,
  } = useAppSession();
  const inputId = useId();
  const bottomRef = useRef<HTMLDivElement>(null);
  const {
    messages,
    sendMessage,
    loading,
    error,
    sessionId,
    pendingProposal,
    proposalRestored,
    clearPendingProposal,
  } = useChat(userId);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  function handleStartNew() {
    if (!confirmStartNewConversation()) {
      return;
    }
    startNewSession();
    setTab("chat");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const input = form.elements.namedItem("message") as HTMLInputElement;
    const value = input.value;
    if (!value.trim()) {
      return;
    }
    input.value = "";
    await sendMessage(value);
  }

  const isLoading = loading || restorePhase === "loading";

  return (
    <div className="chat panel">
      <header className="panel__header panel__header--compact">
        <div>
          <h2 className="panel__title">Conversation</h2>
          <p className="panel__subtitle">
            Capture LLM assist with explicit confirmation before tasks are saved.
          </p>
        </div>
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          onClick={handleStartNew}
          disabled={isLoading}
          title="Start a fresh conversation"
        >
          New conversation
        </button>
      </header>

      <SessionBanner onStartNew={handleStartNew} />

      <EvalWorkersTrigger leadershipEligible={leadershipEligible} />

      <div className="chat__messages" aria-live="polite" aria-relevant="additions">
        {restorePhase === "loading" ? <ChatLoadingState /> : null}
        {restorePhase !== "loading" && messages.length === 0 ? (
          <div className="chat__empty-state">
            <p className="chat__empty-title">Start a governed chat turn</p>
            <p className="chat__empty">
              Describe work to track. The assistant may suggest a task — you choose whether to accept.
            </p>
          </div>
        ) : null}
        {restorePhase !== "loading"
          ? messages.map((message) => (
              <article
                key={message.id}
                className={`chat__bubble chat__bubble--${message.role}`}
                aria-label={`${message.role} message`}
              >
                <span className="chat__role">{message.role === "user" ? "You" : "Assistant"}</span>
                <p>{message.content}</p>
              </article>
            ))
          : null}
        {loading && restorePhase !== "loading" ? (
          <p className="chat__status">
            <span className="chat__typing-dot" aria-hidden />
            Assistant is thinking…
          </p>
        ) : null}
        <div ref={bottomRef} />
      </div>

      {pendingProposal && sessionId ? (
        <TaskProposal
          sessionId={sessionId}
          userId={userId}
          proposal={pendingProposal}
          restored={proposalRestored}
          onResolved={clearPendingProposal}
        />
      ) : null}

      {error ? (
        <p className="alert alert--error" role="alert">
          {error}
        </p>
      ) : null}

      <form className="chat__form" onSubmit={handleSubmit}>
        <label htmlFor={inputId} className="visually-hidden">
          Message
        </label>
        <input
          id={inputId}
          name="message"
          type="text"
          className="chat__input"
          placeholder="Describe work you want tracked…"
          disabled={isLoading}
          autoComplete="off"
          maxLength={8000}
        />
        <button type="submit" className="btn btn--primary chat__send" disabled={isLoading}>
          Send
        </button>
      </form>

      <p className="chat__persist-hint">
        Same browser keeps your session. Incognito or cleared site data starts fresh.
      </p>
    </div>
  );
}
