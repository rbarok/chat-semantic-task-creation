"""Session ref helper tests."""

from __future__ import annotations

from uuid import uuid4

from services.session_ref import resolve_id_from_ref, session_ref


def test_resolve_id_from_ref_matches():
    session_id = uuid4()
    ref = session_ref(session_id)
    assert resolve_id_from_ref(ref, [uuid4(), session_id]) == session_id


def test_resolve_id_from_ref_misses():
    assert resolve_id_from_ref("abc123456789", [uuid4()]) is None
