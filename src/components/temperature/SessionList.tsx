import { AGGREGATE_SESSION_REF, type TemperatureSession } from "../../hooks/useTemperature";
import { pct } from "./format";

type SessionListProps = {
  sessions: TemperatureSession[];
  selectedRef: string | null;
  onSelect: (ref: string) => void;
  onDelete: (ref: string) => void;
  deletingRef: string | null;
};

export function SessionList({
  sessions,
  selectedRef,
  onSelect,
  onDelete,
  deletingRef,
}: SessionListProps) {
  if (sessions.length === 0) {
    return (
      <p className="temp-empty">
        No sessions with temperature data yet. Chat or refresh to integrate.
      </p>
    );
  }
  return (
    <ul className="temp-session-list">
      {sessions.map((s) => (
        <li key={s.session_ref} className="temp-session-item">
          <button
            type="button"
            className={`temp-session-btn${
              selectedRef === s.session_ref ? " temp-session-btn--active" : ""
            }${s.session_ref === AGGREGATE_SESSION_REF ? " temp-session-btn--aggregate" : ""}`}
            onClick={() => onSelect(s.session_ref)}
          >
            <span className="temp-session-btn__label">{s.session_label}</span>
            <span className="temp-session-btn__meta">
              temp {pct(s.temperature)} · tension {pct(s.tension_index)}
            </span>
          </button>
          {s.session_ref !== AGGREGATE_SESSION_REF ? (
            <button
              type="button"
              className="btn btn--ghost btn--sm temp-session-delete"
              disabled={deletingRef === s.session_ref}
              onClick={() => onDelete(s.session_ref)}
              title={`Delete ${s.session_label}`}
              aria-label={`Delete ${s.session_label}`}
            >
              {deletingRef === s.session_ref ? "…" : "Delete"}
            </button>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
