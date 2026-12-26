"""Guarded codegen uses the existing measured pool, not a static serial prefix."""
import pytest
from pcc.frontends.python import pipeline_frontend_parallel as parallel


@pytest.mark.parametrize("native,budget,state,expected", [
    (True, "17179869184", "/private/guard", 0),
    (True, "17179869184", "", 2),
    (True, "0", "/private/guard", 2),
    (False, "17179869184", "/private/guard", 2),
])
def test_codegen_pool_preserves_inventory_and_guarded_width(monkeypatch, native, budget, state, expected):
    monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", budget)
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", state)
    commands=["oversized-0", "oversized-1", "safe-2", "safe-3"]
    monkeypatch.setattr(parallel, "_unguarded_codegen_overlaps", lambda jobs: False)
    serial=parallel._serial_codegen_prefix_count(2,native,4)
    assert serial==expected
    calls=[]
    phases=[]
    parallel._run_regular_codegen_worker_pools(
        commands,2,serial,4,
        lambda batch,max_parallel:calls.append((list(batch),max_parallel)),
        {}, lambda profile:1, lambda profile,phase,started:phases.append(phase),
    )
    if expected:
        assert calls==[(commands[:2],1),(commands[2:],4)]
        assert phases==["multi_frontend_codegen_oversized_workers","multi_frontend_codegen_safe_workers"]
    else:
        assert calls==[(commands,4)]
        assert phases==["multi_frontend_codegen_guarded_workers"]
    assert [command for batch,width in calls for command in batch]==commands


@pytest.mark.parametrize("native,budget,expected", [(True, "", 0), (True, "17179869184", 2), (False, "", 2)])
def test_an_ordinary_run_with_free_memory_has_no_serial_prefix(monkeypatch, native, budget, expected):
    monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", budget)
    monkeypatch.delenv("PCC_WORKER_TREE_STATE_PATH", raising=False)
    asked = []
    monkeypatch.setattr(parallel, "_unguarded_codegen_overlaps", lambda jobs: asked.append(jobs) or True)
    assert parallel._serial_codegen_prefix_count(2, native, 4) == expected
    assert asked == ([4] if expected == 0 else [])


@pytest.mark.parametrize("native,oversized,budget,state,emit,packed,expected", [
    (True, 2, "17179869184", "/private/guard", "1", "1", False),
    (True, 2, "17179869184", "", "1", "1", True),
    (True, 2, "0", "/private/guard", "1", "1", True),
    (True, 2, "invalid", "/private/guard", "1", "1", True),
    (False, 2, "17179869184", "", "1", "1", False),
    (True, 0, "17179869184", "", "1", "1", False),
    (True, 2, "17179869184", "", "0", "1", False),
    (True, 2, "17179869184", "", "1", "0", False),
])
def test_oversized_packed_route_respects_guard_and_explicit_outputs(
    monkeypatch, native, oversized, budget, state, emit, packed, expected,
):
    monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", budget)
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", state)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", emit)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_NATIVE_OBJECT", packed)
    assert parallel._oversized_assembly_handoff_required(native, oversized) == expected
