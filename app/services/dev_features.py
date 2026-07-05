"""Dev-only feature gates — env flag plus bundle target check."""

from __future__ import annotations

import os


def env_bool(name: str, *, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def bundle_target_is_dev() -> bool:
    target = os.environ.get("BUNDLE_TARGET", "dev").strip().lower()
    return target in {"", "dev"}


def dev_feature_enabled(env_var: str, *, default: bool = False) -> bool:
    """True when env flag is on and bundle target is dev (or unset)."""
    if not env_bool(env_var, default=default):
        return False
    return bundle_target_is_dev()


def review_tab_enabled() -> bool:
    return dev_feature_enabled("REVIEW_TAB_ENABLED")


def temperature_tab_enabled() -> bool:
    return dev_feature_enabled("TEMPERATURE_TAB_ENABLED")


def lakebase_browser_enabled() -> bool:
    return dev_feature_enabled("LAKEBASE_BROWSER_ENABLED")


def eval_health_enabled() -> bool:
    return dev_feature_enabled("EVAL_HEALTH_ENABLED")


def mlflow_browser_enabled() -> bool:
    return dev_feature_enabled("MLFLOW_BROWSER_ENABLED")


def eval_trigger_enabled() -> bool:
    return dev_feature_enabled("EVAL_TRIGGER_ENABLED")


def pulse_llm_enrich_enabled() -> bool:
    return env_bool("PULSE_LLM_ENRICH_ENABLED")
