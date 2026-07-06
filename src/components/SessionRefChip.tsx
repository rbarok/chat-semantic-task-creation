import { useState } from "react";

type SessionRefChipProps = {
  sessionRef: string | null;
};

export function SessionRefChip({ sessionRef }: SessionRefChipProps) {
  const [copied, setCopied] = useState(false);

  if (!sessionRef) {
    return null;
  }

  async function copyRef() {
    if (!sessionRef) {
      return;
    }
    try {
      await navigator.clipboard.writeText(sessionRef);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="session-ref">
      <span className="session-ref__label">Session</span>
      <code className="session-ref__code">{sessionRef}</code>
      <button type="button" className="btn btn--ghost btn--xs" onClick={() => void copyRef()}>
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

type SessionFilterChipProps = {
  sessionRef: string | null;
  enabled: boolean;
  onClear: () => void;
};

export function SessionFilterChip({ sessionRef, enabled, onClear }: SessionFilterChipProps) {
  if (!enabled || !sessionRef) {
    return null;
  }
  return (
    <div className="session-filter-chip">
      <span className="session-filter-chip__dot" aria-hidden />
      <span>
        Filtered to current chat <code>{sessionRef}</code>
      </span>
      <button type="button" className="btn btn--ghost btn--xs" onClick={onClear}>
        Clear filter
      </button>
    </div>
  );
}
