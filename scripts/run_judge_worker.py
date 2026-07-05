#!/usr/bin/env python3
"""Async judge worker — poll turn_eval_queue, run LLM-as-a-judge, write routing."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import replace
from pathlib import Path

if "__file__" in globals():
    _scripts = Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))

from bundle_paths import setup_script

setup_script()

from turn_utils import history_before_turn, message_by_id  # noqa: E402

from llm.client import LLMClient, extract_assistant_text  # noqa: E402
from llm.config import EvalConfig, LLMConfig  # noqa: E402
from llm.judge_parser import ParseError as JudgeParseError  # noqa: E402
from llm.judge_parser import parse_judge_response  # noqa: E402
from llm.judge_prompts import build_judge_messages  # noqa: E402
from llm.mlflow_logger import log_judge_eval_trace  # noqa: E402
from llm.persist_policy import resolve_judge_routing, should_persist_analysis  # noqa: E402
from repositories.conversation_analysis import ConversationAnalysisRepository  # noqa: E402
from repositories.messages import MessageRepository  # noqa: E402
from repositories.turn_eval_queue import TurnEvalQueueRepository  # noqa: E402
from repositories.turn_routing import TurnRoutingRepository  # noqa: E402

logger = logging.getLogger(__name__)


def build_judge_client(eval_config: EvalConfig) -> LLMClient:
    if not eval_config.judge_enabled:
        raise RuntimeError("JUDGE_ENABLED must be set for judge worker")
    base = LLMConfig.from_env()
    return LLMClient(
        replace(base, endpoint_name=eval_config.judge_endpoint_name or base.endpoint_name)
    )


def process_queue_row(
    *,
    queue_row,
    message_repo: MessageRepository,
    routing_repo: TurnRoutingRepository,
    analysis_repo: ConversationAnalysisRepository,
    queue_repo: TurnEvalQueueRepository,
    judge_client: LLMClient,
    eval_config: EvalConfig,
) -> None:
    messages = message_repo.list_messages(queue_row.session_id)
    user_row = message_by_id(messages, queue_row.user_message_id)
    assistant_row = message_by_id(messages, queue_row.assistant_message_id)
    if user_row is None or assistant_row is None:
        raise RuntimeError("turn messages missing from Lakebase")

    judge_start = time.perf_counter()
    judge_completion = judge_client.chat_completion(
        build_judge_messages(
            user_row.content,
            assistant_row.content,
            history=history_before_turn(messages, user_message_id=queue_row.user_message_id),
        )
    )
    judge_latency_ms = (time.perf_counter() - judge_start) * 1000.0
    judge_result = parse_judge_response(extract_assistant_text(judge_completion))

    analysis_id = None
    lakebase_analysis_persisted = False
    if should_persist_analysis(judge_result):
        analysis_id = analysis_repo.insert_flagged_turn(
            session_id=queue_row.session_id,
            user_message_id=queue_row.user_message_id,
            assistant_message_id=queue_row.assistant_message_id,
            user_content=user_row.content,
            assistant_content=assistant_row.content,
            judge_result=judge_result,
            mlflow_run_id=None,
        ).id
        lakebase_analysis_persisted = True

    judge_routing = resolve_judge_routing(
        judge_enabled=eval_config.judge_enabled,
        judge_result=judge_result,
        lakebase_analysis_persisted=lakebase_analysis_persisted,
    )
    routing_repo.upsert_from_judge(
        session_id=queue_row.session_id,
        user_message_id=queue_row.user_message_id,
        assistant_message_id=queue_row.assistant_message_id,
        turn_index=queue_row.turn_index,
        capture_proposed_task=queue_row.capture_proposed_task,
        capture_task_title=queue_row.capture_task_title,
        capture_task_description=queue_row.capture_task_description,
        judge_result=judge_result,
        judge_routing=judge_routing,
        judge_endpoint=judge_client.config.endpoint_name,
        judge_latency_ms=judge_latency_ms,
        analysis_id=analysis_id,
    )
    queue_repo.mark_pending_mlflow(queue_id=queue_row.id, judge_routing=judge_routing)
    log_judge_eval_trace(
        session_id=queue_row.session_id,
        turn_index=queue_row.turn_index,
        user_message_id=queue_row.user_message_id,
        user_message=user_row.content,
        assistant_message=assistant_row.content,
        judge_routing=judge_routing,
        judge_assignable=judge_result.is_assignable_task,
        judge_confidence=judge_result.confidence,
        judge_rationale=judge_result.rationale,
    )
    logger.info(
        "judge complete queue_id=%s session_id=%s routing=%s",
        queue_row.id,
        queue_row.session_id,
        judge_routing,
    )


def run_once(*, limit: int = 1, dry_run: bool = False) -> int:
    setup_script(bootstrap_env=True)
    eval_config = EvalConfig.from_env(capture_endpoint=LLMConfig.from_env().endpoint_name)
    if not eval_config.judge_enabled:
        logger.error("JUDGE_ENABLED is off; nothing to do")
        return 0

    queue_repo = TurnEvalQueueRepository()
    claimed = queue_repo.claim_pending_judge(limit=limit)
    if not claimed:
        logger.info("no pending_judge rows")
        return 0
    if dry_run:
        logger.info("dry-run: would judge %d row(s)", len(claimed))
        return len(claimed)

    judge_client = build_judge_client(eval_config)
    message_repo = MessageRepository()
    routing_repo = TurnRoutingRepository()
    analysis_repo = ConversationAnalysisRepository()
    processed = 0

    for row in claimed:
        try:
            process_queue_row(
                queue_row=row,
                message_repo=message_repo,
                routing_repo=routing_repo,
                analysis_repo=analysis_repo,
                queue_repo=queue_repo,
                judge_client=judge_client,
                eval_config=eval_config,
            )
            processed += 1
        except (JudgeParseError, RuntimeError, ValueError) as exc:
            logger.warning("judge failed queue_id=%s: %s", row.id, exc)
            queue_repo.mark_failed(queue_id=row.id, error_message=str(exc))
        except Exception as exc:
            logger.exception("unexpected judge failure queue_id=%s", row.id)
            queue_repo.mark_failed(queue_id=row.id, error_message=str(exc))

    return processed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lakebase turn judge worker")
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s %(message)s",
    )
    run_once(limit=max(1, args.limit), dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    rc = main()
    if rc:
        sys.exit(rc)
