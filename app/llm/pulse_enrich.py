"""Optional bucket narrative enrich — metadata only, no DB writes from model."""

from __future__ import annotations

import logging

from services.dev_features import pulse_llm_enrich_enabled
from services.pulse_integrator import BucketScalars
from services.pulse_metrics import RawBucketMetrics

logger = logging.getLogger(__name__)


def build_enrich_prompt(
    scalars: BucketScalars,
    *,
    theme_tags: list[str],
    message_count: int,
    turn_count: int,
    previous: BucketScalars | None = None,
    metrics: RawBucketMetrics | None = None,
) -> str:
    themes = ", ".join(theme_tags[:8]) if theme_tags else "none"
    parts = [
        "Summarize this chat session bucket for leadership in 1-2 generic sentences.",
        "Focus on emotional tone and sentiment trend (tension, confidence, frustration).",
        "Do not quote users. Do not invent tasks.",
        f"messages={message_count} turns={turn_count}",
        f"temperature={scalars.temperature} tension={scalars.tension_index}",
        f"velocity={scalars.velocity_index} frustration={scalars.frustration}",
        f"fear={scalars.fear} confidence={scalars.confidence}",
        f"queue_pressure={scalars.queue_pressure} themes={themes}",
    ]
    if previous is not None:
        parts.append(
            "deltas_vs_prior="
            f"tension={round(scalars.tension_index - previous.tension_index, 3)} "
            f"velocity={round(scalars.velocity_index - previous.velocity_index, 3)} "
            f"temperature={round(scalars.temperature - previous.temperature, 3)}"
        )
    if metrics is not None and metrics.judge_turn_count > 0:
        parts.append(
            "judge_sentiment="
            f"negative={metrics.negative_sentiment_count} "
            f"neutral={metrics.neutral_sentiment_count} "
            f"positive={metrics.positive_sentiment_count} "
            f"changes={metrics.sentiment_changes}"
        )
    return " ".join(parts)


def enrich_bucket_summary(
    scalars: BucketScalars,
    *,
    theme_tags: list[str],
    message_count: int,
    turn_count: int,
    previous: BucketScalars | None = None,
    metrics: RawBucketMetrics | None = None,
) -> str | None:
    if not pulse_llm_enrich_enabled():
        return None
    prompt = build_enrich_prompt(
        scalars,
        theme_tags=theme_tags,
        message_count=message_count,
        turn_count=turn_count,
        previous=previous,
        metrics=metrics,
    )
    try:
        from llm.client import LLMClient, extract_assistant_text
        from llm.config import LLMConfig

        client = LLMClient(LLMConfig.from_env())
        completion = client.chat_completion(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You write generic leadership care summaries about team sentiment. "
                        "No quotes, no secrets, no PII, no task creation."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=120,
        )
        text = extract_assistant_text(completion).strip()
        return text[:400] if text else None
    except Exception:
        logger.debug("pulse LLM enrich skipped", exc_info=True)
        return None
