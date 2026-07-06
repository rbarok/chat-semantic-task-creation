import { useAppSession } from "../context/AppSessionContext";

function turnCount(messages: { role: string }[]): number {
  return messages.filter((message) => message.role === "user").length;
}

type SessionBannerProps = {
  onStartNew: () => void;
};

export function SessionBanner({ onStartNew }: SessionBannerProps) {
  const {
    messages,
    pendingProposal,
    proposalRestored,
    restoreNotice,
    bannerVisible,
    dismissRestoreBanner,
  } = useAppSession();

  if (restoreNotice) {
    return (
      <div className="session-banner session-banner--warn" role="status">
        <div className="session-banner__body">
          <strong>Session notice</strong>
          <p>{restoreNotice}</p>
        </div>
      </div>
    );
  }

  if (!bannerVisible) {
    return null;
  }

  const turns = turnCount(messages);
  return (
    <div className="session-banner" role="status">
      <div className="session-banner__body">
        <strong>Continuing your conversation</strong>
        <p>
          {messages.length} message{messages.length === 1 ? "" : "s"}
          {turns > 0 ? ` · ${turns} turn${turns === 1 ? "" : "s"}` : ""}
          {proposalRestored && pendingProposal
            ? " · suggested task waiting for your review"
            : pendingProposal
              ? " · task suggestion open"
              : ""}
        </p>
      </div>
      <div className="session-banner__actions">
        <button type="button" className="btn btn--ghost btn--sm" onClick={onStartNew}>
          New conversation
        </button>
        <button type="button" className="btn btn--secondary btn--sm" onClick={dismissRestoreBanner}>
          Dismiss
        </button>
      </div>
    </div>
  );
}

export function ChatLoadingState() {
  const { restorePhase } = useAppSession();
  if (restorePhase !== "loading") {
    return null;
  }
  return (
    <div className="chat-skeleton" aria-busy="true" aria-label="Loading conversation">
      <div className="chat-skeleton__row chat-skeleton__row--assistant" />
      <div className="chat-skeleton__row chat-skeleton__row--user" />
      <div className="chat-skeleton__row chat-skeleton__row--assistant" />
      <p className="chat-skeleton__label">Loading your conversation…</p>
    </div>
  );
}
