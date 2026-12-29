"""Scheduling contracts only. None of these synthetic rows execute C++ tests."""
from __future__ import annotations

import json

import pytest

from scripts import ci_validation_run as run


MAC, RESOURCE = "macos-arm64", "cpp-darwin-owned"


def _row(name, index=0, *, grouped=True):
    path = f"tests/cpp/test_cpp_{name}.py"
    node = f"{path}::test_model[{index}]"
    return dict(file=path, function="test_model", nodeid=node, canonical_nodeid=node,
                groups=[RESOURCE] if grouped else [], gates=[{"model": index}],
                reference_activity="none", lane="ordinary", selected_by_repository=True)


def _incident():
    # Independently transcribed component order and size from #55 batch 020.
    counts = (("thread_objects", 12), ("three_way_comparison", 6),
              ("trivial_destructors", 7), ("tuple_header", 3), ("tuple_language_forms", 4),
              ("type_traits", 7), ("union_functions", 15), ("unique_ptr", 3),
              ("unit_local_classes", 9), ("unordered_containers", 11))
    return [_row(name, i, grouped=name != "unique_ptr") for name, n in counts for i in range(n)]


def test_darwin_cpp_ordinary_splits_only_the_measured_serial_pack(tmp_path):
    before = [_row(f"aaa_model_{i}") for i in range(10)]
    incident, after = _incident(), [_row("zzz_model")]
    unmet = dict(_row("unordered_containers", 99), selected_by_repository=False)
    other = dict(_row("tuple_header", 99), lane="reference")
    raw = before + incident + after + [unmet, other]
    frozen = json.dumps(raw, sort_keys=True)
    baseline = run.batches(raw, "ordinary", resource_groups=(RESOURCE,))
    assert baseline == [before, incident, after]
    plan = run.campaign_batches(raw, "cpp", "ordinary", resource_groups=(RESOURCE,), platform=MAC)
    assert plan == [before, incident[:28], incident[28:], after]
    assert [len(b) for b in plan[1:3]] == [28, 49]
    assert not {r["file"] for r in plan[1]} & {r["file"] for r in plan[2]}
    assert [id(r) for b in plan for r in b] == [id(r) for b in baseline for r in b]
    assert json.dumps(raw, sort_keys=True) == frozen
    for batch in plan[1:3]:
        workers = run.campaign_batch_workers(batch, "cpp", "ordinary", (), 2, platform=MAC)
        assert workers == 4
        command = run.pytest_command(tmp_path, sorted({r["file"] for r in batch}), workers=workers)
        assert command[command.index("-n") + 1] == "4"
        guard = run.guarded_command(tmp_path, command)
        assert guard[guard.index("--timeout") + 1] == str(run.TIMEOUT)
        assert guard[guard.index("--auto-tree-rss-ceiling-bytes") + 1] == "1073741824"
        assert guard[guard.index("--min-tree-rss-bytes") + 1] == "1073741824"
    # A timeout in either new session still stops admission; no inferred green.
    assert run.batch_continuation({"guard_error": "model timeout"})[0] is False


@pytest.mark.parametrize("drift", ("removed-node", "added-node", "new-affinity", "ungrouped",
                                   "resource-not-declared", "linux", "other-domain", "integration"))
def test_darwin_cpp_serial_partition_does_not_guess(drift):
    rows = _incident()
    platform, domain, lane, resources = MAC, "cpp", "ordinary", (RESOURCE,)
    if drift == "removed-node":
        rows.pop()
    elif drift == "added-node":
        rows.append(_row("unordered_containers", 100))
    elif drift == "new-affinity":
        # A true fixture group links the two sides of the candidate cut.
        rows[0]["groups"] = rows[-1]["groups"] = ["cross-module-fixture"]
    elif drift == "ungrouped":
        rows[0]["groups"] = []
    elif drift == "resource-not-declared":
        resources = ()
    elif drift == "linux":
        platform = "linux-x86_64"
    elif drift == "other-domain":
        domain = "rust"
    elif drift == "integration":
        lane = "integration"
        rows = [dict(row, lane=lane) for row in rows]
    baseline = run.batches(rows, lane, resource_groups=resources)
    assert run.campaign_batches(rows, domain, lane, resource_groups=resources,
                                platform=platform) == baseline
