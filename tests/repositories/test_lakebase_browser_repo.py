"""Lakebase browser repository security tests."""

from __future__ import annotations

from repositories.lakebase_browser import BROWSE_TABLES


def test_browse_tables_use_explicit_column_allowlists():
    assert len(BROWSE_TABLES) >= 10
    for meta in BROWSE_TABLES.values():
        assert meta.columns
        assert meta.order_column in meta.columns or meta.order_column in {
            "updated_at",
            "event_at",
            "bucket_start",
            "last_seen_at",
        }


def test_sensitive_columns_excluded_from_allowlists():
    blocked = {
        "mlflow_run_id",
        "payload",
        "user_content",
        "assistant_content",
        "error_message",
    }
    for meta in BROWSE_TABLES.values():
        assert blocked.isdisjoint(set(meta.columns)), meta.key
