"""MLflow LLM logger tests — redaction and workspace turn logging (mocked mlflow)."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from llm.judge_parser import JudgeResult
from llm.mlflow_logger import (
    CaptureTurnData,
    JudgeTurnData,
    build_llm_turn_params,
    build_redacted_turn_artifact,
    compute_agreement,
    log_chat_turn,
    redact_text,
    sha256_hex,
)
from llm.parser import ParseResult, TaskProposalDraft
from llm.persist_policy import ROUTE_CONVERSATION_ANALYSIS


def test_redact_text_truncates_and_scrubs_secrets():
    long_text = "x" * 600
    assert len(redact_text(long_text)) == 500
    assert "[REDACTED]" in redact_text("token dapiabc123 here")
    assert "[REDACTED]" in redact_text("LAKEBASE_DATABASE_URL=postgres://host/db")


def test_sha256_hex_is_stable():
    assert sha256_hex("hello") == sha256_hex("hello")
    assert sha256_hex("hello") != sha256_hex("world")


def test_compute_agreement():
    assert compute_agreement(True, True) == 1.0
    assert compute_agreement(False, True) == 0.0
    assert compute_agreement(True, None) is None


def test_build_llm_turn_params_includes_request_response_and_task_input():
    session_id = uuid4()
    user_id = uuid4()
    assistant_id = uuid4()
    parsed = ParseResult(
        assistant_message="Got it.",
        task_proposal=TaskProposalDraft(title="Follow up", description="Call them tomorrow"),
    )
    params = build_llm_turn_params(
        session_id=session_id,
        turn_index=1,
        user_message="Please follow up tomorrow",
        assistant_message="Got it.",
        capture=CaptureTurnData("cap", 1, 1, 1, 1.0),
        parsed=parsed,
        judge=JudgeTurnData("judge", 1, 1, 1, 1.0, _judge(True)),
        judge_routing=ROUTE_CONVERSATION_ANALYSIS,
        lakebase_messages_logged=True,
        lakebase_analysis_persisted=True,
        user_message_id=user_id,
        assistant_message_id=assistant_id,
    )
    assert params["user_request"] == "Please follow up tomorrow"
    assert params["assistant_response"] == "Got it."
    assert params["task_input_title"] == "Follow up"
    assert params["task_input_description"] == "Call them tomorrow"
    assert params["judge_routing"] == ROUTE_CONVERSATION_ANALYSIS
    assert params["lakebase_user_message_id"] == str(user_id)


def _judge(assignable: bool) -> JudgeResult:
    return JudgeResult(
        is_assignable_task=assignable,
        confidence=0.88,
        sentiment_polarity="positive",
        themes=["follow-up"],
        rationale="Clear follow-up task.",
        suggested_title="Follow up",
    )


def test_build_redacted_turn_artifact_includes_sentiment():
    parsed = ParseResult(
        assistant_message="Sure.",
        task_proposal=TaskProposalDraft(title="Call customer", description=None),
    )
    artifact = build_redacted_turn_artifact(
        user_message="Remind me to call",
        assistant_message="Sure.",
        capture=CaptureTurnData(
            endpoint="cap-endpoint",
            raw_len=100,
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=50.0,
        ),
        parsed=parsed,
        judge=JudgeTurnData(
            endpoint="judge-endpoint",
            raw_len=80,
            prompt_tokens=8,
            completion_tokens=4,
            latency_ms=30.0,
            result=_judge(True),
        ),
        lakebase_persisted=True,
    )
    assert artifact["lakebase"]["analysis_routed"] is True
    assert artifact["judge"]["sentiment_polarity"] == "positive"


class _FakeMlflowRun:
    def __init__(self) -> None:
        self.info = SimpleNamespace(run_id="run-123")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeMlflow:
    params: dict[str, str] = {}
    metrics: dict[str, float] = {}
    artifacts: dict[str, object] = {}
    texts: dict[str, str] = {}
    tracking_uri: str | None = None
    _active_run: _FakeMlflowRun | None = None
    trace_updates: list[dict] = []

    @classmethod
    def set_tracking_uri(cls, uri: str) -> None:
        cls.tracking_uri = uri

    @classmethod
    def get_tracking_uri(cls) -> str:
        return cls.tracking_uri or "databricks"

    @classmethod
    def set_experiment(cls, name: str | None = None, experiment_id: str | None = None, **_kwargs):
        cls.experiment = name or experiment_id or ""

    @classmethod
    def get_experiment_by_name(cls, name: str):
        return SimpleNamespace(experiment_id="exp-test")

    @classmethod
    def start_run(cls, run_name: str):
        cls.run_name = run_name
        cls._active_run = _FakeMlflowRun()
        return cls._active_run

    @classmethod
    def active_run(cls):
        return cls._active_run

    @classmethod
    def log_params(cls, params: dict[str, str]) -> None:
        cls.params = params

    @classmethod
    def log_metrics(cls, metrics: dict[str, float]) -> None:
        cls.metrics = metrics

    @classmethod
    def log_dict(cls, payload: dict, filename: str) -> None:
        cls.artifacts[filename] = payload

    @classmethod
    def log_text(cls, text: str, filename: str) -> None:
        cls.texts[filename] = text

    @classmethod
    def set_tag(cls, key: str, value: str) -> None:
        pass

    @staticmethod
    def trace(*args, **kwargs):
        def decorator(func):
            return func

        if args and callable(args[0]):
            return args[0]
        return decorator

    @staticmethod
    def update_current_trace(**kwargs) -> None:
        _FakeMlflow.trace_updates.append(kwargs)
        return None

    tracking = SimpleNamespace(MlflowClient=lambda: SimpleNamespace(
        get_experiment=lambda _id: SimpleNamespace(tags={"mlflow.experimentKind": "genai_development"}),
        set_experiment_tag=lambda *args, **kwargs: None,
    ))


def test_log_chat_turn_mocked_mlflow(monkeypatch):
    monkeypatch.delenv("MLFLOW_EXPERIMENT_ID", raising=False)
    monkeypatch.setitem(__import__("sys").modules, "mlflow", _FakeMlflow)
    _FakeMlflow.params = {}
    _FakeMlflow.metrics = {}
    _FakeMlflow.artifacts = {}
    _FakeMlflow.texts = {}
    _FakeMlflow.trace_updates = []

    session_id = uuid4()
    parsed = ParseResult(
        assistant_message="Got it.",
        task_proposal=TaskProposalDraft(title="Follow up", description="Call them"),
    )
    run_id = log_chat_turn(
        experiment_name="/Shared/llm_task_chat_eval",
        session_id=session_id,
        turn_index=1,
        user_message="Please follow up tomorrow",
        assistant_message="Got it.",
        capture=CaptureTurnData(
            endpoint="capture-endpoint",
            raw_len=120,
            prompt_tokens=20,
            completion_tokens=10,
            latency_ms=100.0,
        ),
        parsed=parsed,
        judge=JudgeTurnData(
            endpoint="judge-endpoint",
            raw_len=90,
            prompt_tokens=15,
            completion_tokens=8,
            latency_ms=60.0,
            result=_judge(True),
        ),
        lakebase_analysis_persisted=True,
    )

    assert run_id == "run-123"
    assert _FakeMlflow.tracking_uri == "databricks"
    assert _FakeMlflow.params["user_request"] == "Please follow up tomorrow"
    assert _FakeMlflow.params["assistant_response"] == "Got it."
    assert _FakeMlflow.params["task_input_title"] == "Follow up"
    assert _FakeMlflow.params["judge_routing"] == ROUTE_CONVERSATION_ANALYSIS
    assert _FakeMlflow.metrics["llm.capture_latency_ms"] == 100.0
    assert "llm/user_request.txt" in _FakeMlflow.texts
    assert "llm/turn_eval.json" in _FakeMlflow.artifacts
    assert _FakeMlflow.trace_updates
    last_trace = _FakeMlflow.trace_updates[-1]
    assert last_trace["response_preview"] == "Got it."
    assert last_trace["request_preview"] == "Please follow up tomorrow"


def test_log_chat_turn_returns_none_on_mlflow_failure(monkeypatch):
    class _BrokenMlflow:
        @staticmethod
        def set_tracking_uri(uri: str) -> None:
            pass

        @staticmethod
        def get_tracking_uri() -> str:
            return "databricks"

        @staticmethod
        def set_experiment(name: str | None = None, experiment_id: str | None = None, **_kwargs):
            raise RuntimeError("mlflow unavailable")

    monkeypatch.setitem(__import__("sys").modules, "mlflow", _BrokenMlflow())

    result = log_chat_turn(
        experiment_name="/Shared/llm_task_chat_eval",
        session_id=uuid4(),
        turn_index=0,
        user_message="hi",
        assistant_message="hello",
        capture=CaptureTurnData(
            endpoint="e", raw_len=1, prompt_tokens=None, completion_tokens=None, latency_ms=1.0
        ),
        parsed=ParseResult(assistant_message="hello", task_proposal=None),
    )
    assert result is None


def test_eval_config_from_env(monkeypatch):
    from llm.config import EvalConfig

    monkeypatch.delenv("MLFLOW_ENABLED", raising=False)
    monkeypatch.delenv("JUDGE_ENABLED", raising=False)
    cfg = EvalConfig.from_env(capture_endpoint="capture-model")
    assert cfg.mlflow_enabled is False
    assert cfg.judge_enabled is False
    assert cfg.judge_endpoint_name == "capture-model"
    assert cfg.mlflow_experiment_name == "/Shared/llm_task_chat_eval"

    monkeypatch.setenv("MLFLOW_ENABLED", "1")
    monkeypatch.setenv("MLFLOW_EXPERIMENT_NAME", "/Shared/custom")
    monkeypatch.setenv("JUDGE_SERVING_ENDPOINT_NAME", "judge-model")
    cfg2 = EvalConfig.from_env(capture_endpoint="capture-model")
    assert cfg2.mlflow_enabled is True
    assert cfg2.judge_enabled is True
    assert cfg2.mlflow_experiment_name == "/Shared/custom"
    assert cfg2.judge_endpoint_name == "judge-model"
