"""Session bucket metrics from all governed datapoints — SQL only, no LLM."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from repositories.lakebase_connect import default_connection_factory

ANALYZER_VERSION = "v1"


@dataclass(frozen=True)
class RawBucketMetrics:
    message_count: int
    user_message_count: int
    turn_count: int
    msgs_per_minute: float
    burst_max_per_minute: float
    negative_sentiment_count: int
    neutral_sentiment_count: int
    positive_sentiment_count: int
    sentiment_changes: int
    disagreement_count: int
    override_count: int
    judge_turn_count: int
    avg_judge_confidence: float | None
    queue_pending_judge: int
    queue_pending_mlflow: int
    proposals_pending: int
    tasks_confirmed: int
    user_actions_count: int
    avg_decision_latency_seconds: float | None
    eval_events_count: int
    theme_tags: list[str]


def bucket_minutes() -> int:
    raw = os.environ.get("PULSE_BUCKET_MINUTES", "10").strip()
    try:
        return max(1, min(int(raw), 60))
    except ValueError:
        return 10


def min_turns_per_bucket() -> int:
    raw = os.environ.get("PULSE_MIN_TURNS", "3").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 3


def collect_bucket_metrics(
    session_id: UUID,
    bucket_start: datetime,
    bucket_end: datetime,
) -> RawBucketMetrics:
    window_seconds = max((bucket_end - bucket_start).total_seconds(), 60.0)
    with default_connection_factory()() as conn:
        msg_row = conn.execute(
            """
            SELECT
              COUNT(*)::int AS total,
              COUNT(*) FILTER (WHERE role = 'user')::int AS user_msgs
            FROM app.messages
            WHERE session_id = %s
              AND created_at >= %s
              AND created_at < %s
            """,
            (session_id, bucket_start, bucket_end),
        ).fetchone()

        turn_row = conn.execute(
            """
            SELECT
              COUNT(*)::int AS turn_count,
              COUNT(*) FILTER (WHERE judge_sentiment = 'negative')::int AS neg,
              COUNT(*) FILTER (WHERE judge_sentiment = 'neutral')::int AS neu,
              COUNT(*) FILTER (WHERE judge_sentiment = 'positive')::int AS pos,
              COUNT(*) FILTER (WHERE capture_judge_agreement IS FALSE)::int AS disagree,
              COUNT(*) FILTER (WHERE user_overrides_judge IS TRUE)::int AS overrides,
              COUNT(*) FILTER (WHERE judge_assignable IS NOT NULL)::int AS judge_turns,
              AVG(judge_confidence) FILTER (WHERE judge_confidence IS NOT NULL) AS avg_conf,
              COUNT(*) FILTER (WHERE user_action IS NOT NULL)::int AS user_actions,
              AVG(
                EXTRACT(EPOCH FROM (updated_at - created_at))
              ) FILTER (WHERE user_action IS NOT NULL) AS avg_latency
            FROM app.turn_routing
            WHERE session_id = %s
              AND created_at >= %s
              AND created_at < %s
            """,
            (session_id, bucket_start, bucket_end),
        ).fetchone()

        sentiment_changes = conn.execute(
            """
            WITH ordered AS (
              SELECT judge_sentiment,
                     LAG(judge_sentiment) OVER (ORDER BY turn_index) AS prev_sent
              FROM app.turn_routing
              WHERE session_id = %s
                AND created_at >= %s
                AND created_at < %s
                AND judge_sentiment IS NOT NULL
            )
            SELECT COUNT(*)::int AS changes
            FROM ordered
            WHERE prev_sent IS NOT NULL AND judge_sentiment <> prev_sent
            """,
            (session_id, bucket_start, bucket_end),
        ).fetchone()

        queue_row = conn.execute(
            """
            SELECT
              COUNT(*) FILTER (WHERE status IN ('pending_judge', 'processing_judge'))::int AS pj,
              COUNT(*) FILTER (WHERE status IN ('pending_mlflow', 'processing_mlflow'))::int AS pm
            FROM app.turn_eval_queue
            WHERE session_id = %s
            """,
            (session_id,),
        ).fetchone()

        proposal_row = conn.execute(
            """
            SELECT COUNT(*)::int AS pending
            FROM app.task_proposals
            WHERE session_id = %s AND status = 'pending'
            """,
            (session_id,),
        ).fetchone()

        tasks_row = conn.execute(
            """
            SELECT COUNT(*)::int AS confirmed
            FROM app.tasks t
            JOIN app.task_proposals p ON p.id = t.proposal_id
            WHERE p.session_id = %s
              AND t.confirmed_at >= %s
              AND t.confirmed_at < %s
            """,
            (session_id, bucket_start, bucket_end),
        ).fetchone()

        events_row = conn.execute(
            """
            SELECT COUNT(*)::int AS n
            FROM app.turn_eval_events
            WHERE session_id = %s
              AND created_at >= %s
              AND created_at < %s
            """,
            (session_id, bucket_start, bucket_end),
        ).fetchone()

        theme_rows = conn.execute(
            """
            SELECT DISTINCT jsonb_array_elements_text(judge_themes) AS tag
            FROM app.turn_routing
            WHERE session_id = %s
              AND created_at >= %s
              AND created_at < %s
              AND jsonb_array_length(judge_themes) > 0
            LIMIT 20
            """,
            (session_id, bucket_start, bucket_end),
        ).fetchall()

        analysis_row = conn.execute(
            """
            SELECT
              COUNT(*) FILTER (WHERE sentiment_polarity = 'negative')::int AS neg,
              COUNT(*) FILTER (WHERE sentiment_polarity = 'positive')::int AS pos,
              AVG(confidence) AS avg_conf
            FROM app.conversation_analysis
            WHERE session_id = %s
              AND created_at >= %s
              AND created_at < %s
            """,
            (session_id, bucket_start, bucket_end),
        ).fetchone()

        burst_row = conn.execute(
            """
            WITH minute_bins AS (
              SELECT date_trunc('minute', created_at) AS bin, COUNT(*)::int AS n
              FROM app.messages
              WHERE session_id = %s
                AND created_at >= %s
                AND created_at < %s
              GROUP BY 1
            )
            SELECT COALESCE(MAX(n), 0)::int AS burst
            FROM minute_bins
            """,
            (session_id, bucket_start, bucket_end),
        ).fetchone()

    message_count = int(msg_row["total"] or 0) if msg_row else 0
    user_msgs = int(msg_row["user_msgs"] or 0) if msg_row else 0
    turn_count = int(turn_row["turn_count"] or 0) if turn_row else 0
    msgs_per_min = message_count / (window_seconds / 60.0)
    burst = float(burst_row["burst"] or 0) if burst_row else 0.0

    avg_conf = turn_row["avg_conf"] if turn_row else None
    if analysis_row and analysis_row["avg_conf"] is not None:
        tr_conf = float(avg_conf) if avg_conf is not None else None
        ca_conf = float(analysis_row["avg_conf"])
        avg_conf = ca_conf if tr_conf is None else (tr_conf + ca_conf) / 2.0

    # Blend conversation_analysis sentiment into turn counts when present
    neg = int(turn_row["neg"] or 0) if turn_row else 0
    pos = int(turn_row["pos"] or 0) if turn_row else 0
    if analysis_row:
        neg += int(analysis_row["neg"] or 0)
        pos += int(analysis_row["pos"] or 0)

    avg_latency = turn_row["avg_latency"] if turn_row else None

    themes = [str(r["tag"]) for r in theme_rows if r.get("tag")][:15]

    return RawBucketMetrics(
        message_count=message_count,
        user_message_count=user_msgs,
        turn_count=turn_count,
        msgs_per_minute=msgs_per_min,
        burst_max_per_minute=burst,
        negative_sentiment_count=neg,
        neutral_sentiment_count=int(turn_row["neu"] or 0) if turn_row else 0,
        positive_sentiment_count=pos,
        sentiment_changes=int(sentiment_changes["changes"] or 0) if sentiment_changes else 0,
        disagreement_count=int(turn_row["disagree"] or 0) if turn_row else 0,
        override_count=int(turn_row["overrides"] or 0) if turn_row else 0,
        judge_turn_count=int(turn_row["judge_turns"] or 0) if turn_row else 0,
        avg_judge_confidence=float(avg_conf) if avg_conf is not None else None,
        queue_pending_judge=int(queue_row["pj"] or 0) if queue_row else 0,
        queue_pending_mlflow=int(queue_row["pm"] or 0) if queue_row else 0,
        proposals_pending=int(proposal_row["pending"] or 0) if proposal_row else 0,
        tasks_confirmed=int(tasks_row["confirmed"] or 0) if tasks_row else 0,
        user_actions_count=int(turn_row["user_actions"] or 0) if turn_row else 0,
        avg_decision_latency_seconds=float(avg_latency) if avg_latency is not None else None,
        eval_events_count=int(events_row["n"] or 0) if events_row else 0,
        theme_tags=themes,
    )
