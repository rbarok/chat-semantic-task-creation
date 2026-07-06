import { useEffect, useMemo, useState } from "react";

import { useAppSession } from "../context/AppSessionContext";
import { useAppUi } from "../context/AppUiContext";
import { useAppUser } from "../hooks/useAppUser";
import {
  AGGREGATE_SESSION_REF,
  deleteTemperatureSession,
  useCompanySentiment,
  usePulseDimensions,
  useTemperatureDetail,
  useTemperatureSessions,
} from "../hooks/useTemperature";
import { readTempSelectedRef, writeTempSelectedRef } from "../lib/uiStorage";
import { LeadershipPanel } from "./LeadershipPanel";
import { SessionFilterChip } from "./SessionRefChip";
import { CompanySentimentBanner, DimensionGroups } from "./temperature/DimensionGroups";
import { formatEventType, formatTime, pct, pointValue } from "./temperature/format";
import { SessionList } from "./temperature/SessionList";

const PANEL_TITLE = "Temperature";

type TemperatureMonitorProps = {
  enabled: boolean;
  onOpenReview?: () => void;
};

export function TemperatureMonitor({ enabled, onOpenReview }: TemperatureMonitorProps) {
  const fallback = import.meta.env.VITE_USER_ID ?? "dev-user";
  const { userId } = useAppUser(fallback);
  const { sessionRef, clearSessionIfRef } = useAppSession();
  const { filterToCurrentChat, setFilterToCurrentChat } = useAppUi();
  const { sessions, loading: sessionsLoading, error: sessionsError, refresh: refreshSessions } =
    useTemperatureSessions(enabled);
  const { dimensions, loading: dimensionsLoading, error: dimensionsError } = usePulseDimensions(enabled);
  const { sentiment, error: sentimentError, refresh: refreshSentiment } = useCompanySentiment(enabled);
  const [selectedRef, setSelectedRefState] = useState<string | null>(() => readTempSelectedRef(userId));
  const [deletingRef, setDeletingRef] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  useEffect(() => {
    if (filterToCurrentChat && sessionRef) {
      setSelectedRefState(sessionRef);
      writeTempSelectedRef(userId, sessionRef);
    }
  }, [filterToCurrentChat, sessionRef, userId]);

  function setSelectedRef(ref: string) {
    setSelectedRefState(ref);
    writeTempSelectedRef(userId, ref);
  }

  const activeRef = selectedRef ?? sessions[0]?.session_ref ?? AGGREGATE_SESSION_REF;
  const isOrgView = activeRef === AGGREGATE_SESSION_REF;
  const { series, events, currents, loading: detailLoading, error: detailError, refresh: refreshDetail } =
    useTemperatureDetail(enabled, activeRef);

  async function handleDeleteSession(sessionRefToDelete: string) {
    if (sessionRefToDelete === AGGREGATE_SESSION_REF) {
      return;
    }
    const label =
      sessions.find((s) => s.session_ref === sessionRefToDelete)?.session_label ?? "this session";
    if (!window.confirm(`Delete "${label}" and all related chat, pulse, and review data?`)) {
      return;
    }
    setDeleteError(null);
    setDeletingRef(sessionRefToDelete);
    try {
      await deleteTemperatureSession(sessionRefToDelete);
      clearSessionIfRef(sessionRefToDelete);
      if (selectedRef === sessionRefToDelete) {
        setSelectedRef(AGGREGATE_SESSION_REF);
      }
      await Promise.all([refreshSessions(), refreshDetail(), refreshSentiment()]);
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : "Failed to delete session");
    } finally {
      setDeletingRef(null);
    }
  }

  async function handleRefresh() {
    await Promise.all([refreshSessions(), refreshDetail(), refreshSentiment()]);
  }

  const latest = useMemo(() => {
    const points = series?.points ?? [];
    return points.length > 0 ? points[points.length - 1] : null;
  }, [series]);

  const efficiency = series?.efficiency ?? {
    decision_latency: null,
    override_rate: null,
    mood_decision_gap: null,
  };

  const chartKeys = dimensions?.chart_keys ?? ["temperature", "tension_index"];
  const chartLabels = useMemo(() => {
    const labelByKey = new Map(dimensions?.dimensions.map((d) => [d.key, d.label]));
    return chartKeys.map((key) => ({ key, label: labelByKey.get(key) ?? key }));
  }, [chartKeys, dimensions]);

  return (
    <LeadershipPanel
      enabled={enabled}
      title={PANEL_TITLE}
      className="temp-panel temp-panel--disabled"
      message="Leadership access required to gather company sentiment and decision-readiness signals."
    >
      <SessionFilterChip
        sessionRef={sessionRef}
        enabled={filterToCurrentChat && activeRef === sessionRef}
        onClear={() => {
          setFilterToCurrentChat(false);
          setSelectedRef(AGGREGATE_SESSION_REF);
        }}
      />
      {sessionRef && !filterToCurrentChat ? (
        <button
          type="button"
          className="btn btn--ghost btn--sm session-filter-toggle"
          onClick={() => {
            setFilterToCurrentChat(true);
            setSelectedRef(sessionRef);
          }}
        >
          Focus current chat ({sessionRef})
        </button>
      ) : null}

      <div className="temp-layout">
        <aside className="temp-sidebar">
          <div className="temp-sidebar__head">
            <h2>Sessions</h2>
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => void handleRefresh()}>
              Refresh
            </button>
          </div>
          {sessionsLoading ? <p className="temp-muted">Loading…</p> : null}
          {sessionsError ? <p className="temp-error">{sessionsError}</p> : null}
          {deleteError ? <p className="temp-error">{deleteError}</p> : null}
          <SessionList
            sessions={sessions}
            selectedRef={activeRef}
            onSelect={setSelectedRef}
            onDelete={(ref) => void handleDeleteSession(ref)}
            deletingRef={deletingRef}
          />
          <p className="temp-muted temp-sidebar__hint">
            Organization pulse rolls up the latest bucket from every session. Select a session to drill in.
          </p>
        </aside>

        <section className="temp-main">
          <header className="temp-main__head">
            <div>
              <p className="temp-eyebrow">Leadership sentiment · feel reality before you decide</p>
              <h2>{PANEL_TITLE}</h2>
              <p className="temp-main__subtitle">{series?.session_label ?? "Select a session"}</p>
            </div>
            <div className="temp-main__actions">
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void handleRefresh()}>
                Refresh
              </button>
              {onOpenReview ? (
                <button type="button" className="btn btn--primary btn--sm" onClick={onOpenReview}>
                  Open Review
                </button>
              ) : null}
            </div>
          </header>

          {detailLoading || dimensionsLoading ? <p className="temp-muted">Loading sentiment…</p> : null}
          {detailError ? <p className="temp-error">{detailError}</p> : null}
          {dimensionsError ? <p className="temp-error">{dimensionsError}</p> : null}
          {sentimentError ? <p className="temp-error">{sentimentError}</p> : null}

          <CompanySentimentBanner sentiment={sentiment} isOrgView={isOrgView} />

          {dimensions && latest ? (
            <DimensionGroups dimensions={dimensions} point={latest} efficiency={efficiency} />
          ) : dimensions && !latest ? (
            <p className="temp-muted">No temperature buckets yet for this view. Send chat messages or refresh.</p>
          ) : null}

          {series && series.points.length > 0 ? (
            <div className="temp-chart">
              <h3>Time series</h3>
              <div className="temp-chart__rows">
                {series.points.map((p) => (
                  <div key={p.bucket_start} className="temp-chart__row">
                    <span className="temp-chart__time">{formatTime(p.bucket_start)}</span>
                    {chartLabels.map(({ key, label }) => (
                      <span
                        key={key}
                        className={`temp-chart__bar temp-chart__bar--${key.replaceAll("_", "-")}`}
                        style={{ width: pct(pointValue(p, key)) }}
                        title={label}
                      />
                    ))}
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          <div className="temp-columns">
            <div className="temp-events">
              <h3>Event timeline</h3>
              {events.length === 0 ? (
                <p className="temp-muted">No events yet for this session.</p>
              ) : (
                <ul className="temp-event-list">
                  {events.map((e, idx) => (
                    <li key={`${e.event_at}-${idx}`} className="temp-event">
                      <time>{formatTime(e.event_at)}</time>
                      <strong>{formatEventType(e.event_type)}</strong>
                      <p>{e.summary}</p>
                      {e.suggestion_kind ? (
                        <span className="pill pill--accent">{e.suggestion_kind.replaceAll("_", " ")}</span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="temp-currents">
              <h3>Main ideas</h3>
              {currents.length === 0 ? (
                <p className="temp-muted">Themes will appear after integrator runs.</p>
              ) : (
                <ul className="temp-current-list">
                  {currents.map((c) => (
                    <li key={c.title} className="temp-current">
                      <strong>{c.title}</strong>
                      {c.summary ? <p>{c.summary}</p> : null}
                      <span className="pill pill--muted">{c.status}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </section>
      </div>
    </LeadershipPanel>
  );
}
