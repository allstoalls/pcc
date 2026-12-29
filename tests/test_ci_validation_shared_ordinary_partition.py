"""Synthetic CI scheduling/ownership models; no native test body is imported."""
from __future__ import annotations

import json

import pytest

from scripts import ci_validation_owners as owners
from scripts import ci_validation_run as run


# Independently transcribed whole-module counts from #54's frozen batch plan.
INCIDENT_MODULES = (
    ("tests/python/test_compact_stackmap_processing_budget.py", 136),
    ("tests/python/test_cross_module_inherited_field_abi.py", 6),
    ("tests/python/test_cross_module_valueclass_abi.py", 5),
    ("tests/python/test_cross_module_valueclass_free_function_abi.py", 4),
    ("tests/python/test_darwin_tls_leaf_protection.py", 35),
    ("tests/python/test_direct_indexed_atomic_memory.py", 33),
    ("tests/python/test_direct_indexed_cmpxchg.py", 9),
    ("tests/python/test_direct_indexed_owned_passes.py", 2),
)
LINUX = "linux-x86_64"


def _row(path, name, *, selected=True, groups=(), gates=(), lane="ordinary"):
    node = path + "::" + name
    return dict(file=path, function=name, canonical_nodeid=node, nodeid=node,
                groups=list(groups), gates=list(gates), lane=lane,
                selected_by_repository=selected, reference_activity="fixture")


def _incident():
    rows = [_row(path, f"test_model_{i}") for path, count in INCIDENT_MODULES for i in range(count)]
    rows[-1]["gates"] = [{"probe": {"type": "function"}}]
    return rows


def _flatten(plan):
    return [row for batch in plan for row in batch]


def _ids(rows):
    return [row["canonical_nodeid"] for row in rows]


def test_linux_shared_ordinary_pressure_partition_preserves_ownership_and_bounds(tmp_path):
    # The counts are the archived inventory counts. Filler rows are authored
    # synthetic metadata rather than names or bodies of unrun real tests.
    incident = _incident()
    before = [_row(f"tests/model/part_{part:02d}.py", f"test_model_{i}")
              for part in range(43) for i in range(250)]
    before[0]["groups"] = before[1]["groups"] = ["ordinary-model-group"]
    after = [_row("tests/python/test_e00_model.py", f"test_model_{i}") for i in range(73)]
    # Preserve the existing exact singleton contracts in the full campaign.
    existing_singleton_ids = [*run.SHARED_SINGLETON_NODES["ordinary"],
                              *run.SHARED_PRESSURE_RESIDUAL_NODES]
    assert len(existing_singleton_ids) == 7
    singleton = [_row(*node.split("::", 1)) for node in existing_singleton_ids]
    runnable = before + incident + after + singleton
    unrun = [_row("tests/model/prerequisites.py", f"test_model_{i}", selected=False,
                  gates=[{"unavailable": "model prerequisite"}]) for i in range(56)]
    transfer = [_row("tests/model/transferred.py", f"test_model_{i}", selected=False)
                for i in range(239)]
    raw = runnable + unrun + transfer
    original = json.dumps(raw, sort_keys=True)
    manifest = dict(schema=1, default_platform=LINUX, overrides=[
        dict(domain="shared", lane="ordinary", nodeid=row["canonical_nodeid"],
             platforms=["macos-arm64"], tools={"macos-arm64": []}) for row in transfer])
    partition = owners.partition(raw, manifest, "shared", "ordinary", LINUX)
    local = set(partition["local_nodeids"])
    planner = [dict(row, selected_by_repository=row["selected_by_repository"]
                    and row["canonical_nodeid"] in local) for row in raw]
    baseline = run.batches(planner, "ordinary")
    assert incident in baseline and len(incident) == 230
    # The isolated helper must change only that complete batch.
    incident_index = baseline.index(incident)
    parts = [incident[:136], incident[136:]]
    expected = baseline[:incident_index] + parts + baseline[incident_index + 1:]
    assert run._split_shared_ordinary_pressure_batch(baseline, planner) == expected
    plan = run.campaign_batches(planner, "shared", "ordinary", platform=LINUX)
    assert plan.count(parts[0]) == plan.count(parts[1]) == 1
    assert plan.index(parts[1]) == plan.index(parts[0]) + 1
    assert incident not in plan
    assert _flatten(plan) == _flatten(baseline)
    for batch in baseline:
        if batch != incident and not set(_ids(batch)).intersection(existing_singleton_ids):
            assert batch in plan
    nodes = _ids(_flatten(plan))
    assert len(nodes) == len(set(nodes)) == 11060
    pending = {row["canonical_nodeid"] for row in raw
               if row["canonical_nodeid"] in local and not row["selected_by_repository"]}
    assert pending == set(_ids(unrun)) and len(pending) == 56
    assert not set(nodes) & pending
    assert set(nodes) | pending == local and len(local) == 11116
    transfers = owners.transfer_records(partition["transfers"])
    assert {item["nodeid"] for item in transfers} == set(_ids(transfer))
    assert len(transfers) == 239 and all(item["status"] == "TRANSFER_PENDING" for item in transfers)
    assert not local & set(_ids(transfer))
    assert local | set(_ids(transfer)) == {item["nodeid"] for item in partition["obligations"]}
    assert len(partition["obligations"]) == 11355
    assert json.dumps(raw, sort_keys=True) == original
    assert owners.partition(raw, manifest, "shared", "ordinary", LINUX) == partition
    # Both sessions keep the prior4-worker max, and existing narrower
    # compiler policy still wins. No guard resource/timeout was changed.
    for batch in parts:
        assert run.campaign_batch_workers(batch, "shared", "ordinary", (), 2, platform=LINUX) == 4
        assert run.campaign_batch_workers(batch, "shared", "ordinary", (batch[0]["file"],),
                                          2, platform=LINUX) == 2
        command = run.pytest_command(tmp_path, sorted({row["file"] for row in batch}), workers=4)
        assert command[command.index("-n") + 1] == "4"
        guarded = run.guarded_command(tmp_path, command)
        assert guarded[guarded.index("--timeout") + 1] == str(run.TIMEOUT)
        assert guarded[guarded.index("--auto-tree-rss-ceiling-bytes") + 1] == "1073741824"
        assert guarded[guarded.index("--min-tree-rss-bytes") + 1] == "1073741824"
        # Row-level success does not admit later batches without a complete
        # ordinary session terminal receipt.
        report = dict(returncode=None, guard_error="guard timed out",
                      pytest_exitstatus=None, pytest_testsfailed=None,
                      evidence_errors=["pytest did not produce one terminal finish report"],
                      session_events=[], outcomes=[dict(status="PASS", terminal_node=True)])
        assert not run.batch_continuation(report)[0]
    assert run.campaign_batches(planner, "shared", "ordinary", platform="macos-arm64") == baseline
    assert run.campaign_batches(planner, "go", "ordinary", platform=LINUX) == baseline


@pytest.mark.parametrize("drift", ["added", "removed", "grouped", "extra-file", "unselected",
                                  "partial-module", "reordered", "duplicate"])
def test_linux_shared_ordinary_pressure_partition_declines_unproved_shape(drift):
    rows = _incident()
    batch = list(rows)
    if drift == "added":
        rows.append(_row(INCIDENT_MODULES[0][0], "test_new_model"))
        batch = list(rows)
    elif drift == "removed":
        rows = rows[:-1]
        batch = list(rows)
    elif drift == "grouped":
        rows[0]["groups"] = rows[-1]["groups"] = ["shared-model-group"]
    elif drift == "extra-file":
        rows.append(_row("tests/model/new.py", "test_new_model"))
        batch = list(rows)
    elif drift == "unselected":
        rows[-1]["selected_by_repository"] = False
    elif drift == "partial-module":
        # An apparently matching batch is not the complete selected module.
        rows.append(_row(INCIDENT_MODULES[0][0], "test_missing_from_batch"))
    elif drift == "reordered":
        batch[0], batch[-1] = batch[-1], batch[0]
    elif drift == "duplicate":
        batch[0] = batch[1]
    plan = [batch]
    original = json.dumps([plan, rows], sort_keys=True)
    assert run._split_shared_ordinary_pressure_batch(plan, rows) is plan
    assert json.dumps([plan, rows], sort_keys=True) == original
