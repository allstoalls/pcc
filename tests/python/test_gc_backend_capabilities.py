from __future__ import annotations

from pathlib import Path

import pytest

from pcc.diagnostics.gc_backend_capabilities import (
    LEGACY_BACKEND_LABELS, all_backends, by_id, production_backends,
    validate_capabilities,
)


ROOT = Path(__file__).resolve().parents[2]


def test_gc_backend_capabilities_cover_all_five_backends():
    # The old test ID is kept: all five labels are still represented in
    # historical evidence, but four are explicitly not current capabilities.
    validate_capabilities()
    assert [b.backend_id for b in all_backends()] == [0]
    assert LEGACY_BACKEND_LABELS == (
        (0, "refcount-cycle"),
        (1, "incremental-tricolor"),
        (2, "concurrent-mark-sweep"),
        (3, "generational-minor-major"),
        (4, "colored-relocating"),
    )
    for backend_id, _ in LEGACY_BACKEND_LABELS[1:]:
        with pytest.raises(KeyError):
            by_id(backend_id)


def test_gc_backend_capability_flags_match_design_intent():
    current = by_id(0)
    assert current.production_default
    assert current.concurrent and current.uses_safepoints
    assert not current.moving
    assert not current.uses_read_barrier
    assert not current.uses_write_barrier
    # Real source policy: a single fixed collector and the conditional worker,
    # not an invented claim that the old CMS identifier is supported.
    runtime = ROOT / "pcc/runtime/py"
    collection = (runtime / "freestanding_gc_public_collection.py").read_text()
    state = (runtime / "freestanding_gc_state.py").read_text()
    incremental = (runtime / "freestanding_gc_backend0_incremental.py").read_text()
    assert 'backend: i64 = 0' in collection
    assert 'store_i32(global_addr("pcc_gc_backend_selected"), 0, backend)' in collection
    assert 'define_global_i32("pcc_gc_full_concurrent", 2)' in state
    # A mode below zero ends the collector's thread for good.
    assert 'mode <= 0 or (mode == 2 and pcc_thread_live_count() <= 1)' in incremental
    assert "Source policy only" in current.notes


def test_only_refcount_cycle_is_default_production_backend():
    assert production_backends() == all_backends() == (by_id(0),)
    assert [b.name for b in production_backends()] == ["refcount-cycle"]
