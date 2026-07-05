"""Shared pytest fixtures."""

from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def lakebase_test_env(monkeypatch, request):
    """Dummy Lakebase path so repository constructors work offline."""
    if request.node.get_closest_marker("live") is not None:
        return
    if not os.environ.get("LAKEBASE_ENDPOINT") and not os.environ.get("LAKEBASE_BRANCH_ID"):
        monkeypatch.setenv("LAKEBASE_BRANCH_ID", "projects/test/branches/production")


@pytest.fixture(autouse=True)
def noop_direct_lane_events(monkeypatch, request):
    """Keep API tests offline — Direct-lane Lakebase writes are covered in repository tests."""
    if request.node.get_closest_marker("live") is not None:
        return
    if request.node.get_closest_marker("direct_lane") is not None:
        return

    def _noop(**kwargs):
        return None

    monkeypatch.setattr("api.tasks.apply_direct_lane_user_action", _noop)
    monkeypatch.setattr("api.task_proposals.apply_direct_lane_user_action", _noop)
