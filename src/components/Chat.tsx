import { FormEvent, useId, useRef, useEffect } from "react";

import { useAppUser } from "../hooks/useAppUser";
import { useChat } from "../hooks/useChat";
import { TaskProposal } from "./TaskProposal";

export function Chat() {
  const fallback = import.meta.env.VITE_USER_ID ?? "dev-user";
  const { userId } = useAppUser(fallback);
  const inputId = useId();
  const bottomRef = useRef<HTMLDivElement>(null);
  const { messages, sendMessage, loading, error, sessionId, pendingProposal, clearPendingProposal, startNewSession } =
    useChat(userId);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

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

  return (
    <div className="chat panel">
      <header className="panel__header panel__header--compact">
        <div>
          <h2 className="panel__title">Conversation</h2>
          <p className="panel__subtitle">Capture LLM assist with human confirmation before tasks persist.</p>
        </div>
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          onClick={startNewSession}
          disabled={loading}
          title="Start a fresh chat session for all tabs"
        >
          New session
        </button>
      </header>

      <div className="chat__messages" aria-live="polite" aria-relevant="additions">
        {messages.length === 0 ? (
          <p className="chat__empty">Send a message to start the conversation.</p>
        ) : (
          messages.map((message) => (
            <article
              key={message.id}
              className={`chat__bubble chat__bubble--${message.role}`}
              aria-label={`${message.role} message`}
            >
              <span className="chat__role">{message.role === "user" ? "You" : "Assistant"}</span>
              <p>{message.content}</p>
            </article>
          ))
        )}
        {loading ? <p className="chat__status">Assistant is typing…</p> : null}
        <div ref={bottomRef} />
      </div>

      {pendingProposal && sessionId ? (
        <TaskProposal
          sessionId={sessionId}
          userId={userId}
          proposal={pendingProposal}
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
          disabled={loading}
          autoComplete="off"
          maxLength={8000}
        />
        <button type="submit" className="btn btn--primary chat__send" disabled={loading}>
          Send
        </button>
      </form>
    </div>
  );
}
