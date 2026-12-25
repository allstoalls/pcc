"""Benign controller observations and actual harmless dummy xdist only."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

from scripts import ci_pytest_markers as markers
from scripts import ci_pytest_shards as shards
from scripts import pytest_live_report as live

_BINDING = dict(source_commit="a" * 40, manifest_sha256="b" * 64, run_id=123,
                run_attempt=1, marker="not integration", partition="all", shard="1/24", workers=2)


def _worker(name):
    return NS(gateway=NS(id=name))


def _report(nodeid, phase, outcome="passed"):
    return NS(nodeid=nodeid, when=phase, outcome=outcome, duration=0.125)


def test_partial_prefix_and_roster_relative_wall_counts(tmp_path, monkeypatch):
    now = [0.]
    monkeypatch.setattr(live.time, "monotonic", lambda: now[0])
    path = tmp_path / "numeric-progress.json"
    p = live._MarkerProgress(path, _BINDING)
    ids = ["private_path/test_one.py::private_test", "private_test_two"]
    a, b = _worker("gw9181"), _worker("gw9182")
    now[0] = 1; p.worker(a)
    now[0] = 2; p.worker(b)
    now[0] = 4; p.worker(a, ids)
    assert not json.loads(path.read_text())["roster"]["complete_equal_roster_observed"]
    now[0] = 6; p.worker(b, ids, True)
    roster = json.loads(path.read_text())["roster"]
    assert roster["complete_equal_roster_observed"] and roster["selected_count_first_observed"] == 2
    assert roster["first_ready_ms"] == 1000 and roster["last_collection_ms"] == 6000
    assert roster["ready_to_collection_min_ms"] == 3000 and roster["ready_to_collection_max_ms"] == 4000
    now[0] = 10; p.report(_report(ids[0], "setup"))
    p.report(_report(ids[0], "call")); p.report(_report(ids[0], "teardown"))
    now[0] = 16; p.report(_report(ids[1], "setup"))
    raw = path.read_text(); row = json.loads(raw)
    assert row["observed_prefix_only"] and row["session_exitstatus"] is None and row["qualification"] == "NOT_EVALUATED"
    reports = row["reports"]
    assert reports["distinct_nodes_all_three_phases_observed"] == reports["distinct_nodes_teardown_observed"] == 1
    assert reports["sum_unique_first_report_duration_ns_by_phase"] == {"setup":250000000,"call":125000000,"teardown":125000000}
    assert not any(text in raw for text in ("private_path", "private_test", "gw9181", "gw9182", str(tmp_path)))


def test_duplicate_out_of_order_mismatched_roster_and_cap(tmp_path, monkeypatch):
    path = tmp_path / "numeric-progress.json"
    a, b = _worker("gw0"), _worker("gw1")
    p = live._MarkerProgress(path, _BINDING)
    p.worker(a); p.worker(b); p.worker(a, ["one"]); p.worker(b, ["other"], False)
    p.report(_report("one", "setup")); p.report(_report("one", "setup"))
    p.report(_report("other", "teardown")); p.report(_report("one", "teardown", "failed"))
    p.report(_report("one", "call"))
    monkeypatch.setattr(live._MarkerProgress, "REPORT_LIMIT", 5)
    p.report(_report("one", "call")); p.finish(1)
    row = json.loads(path.read_text())
    assert not row["roster"]["complete_equal_roster_observed"] and row["ambiguous"] and row["truncated"]
    assert row["session_exitstatus"] == 1 and row["qualification"] == "NOT_EVALUATED"
    r = row["reports"]
    assert r["duplicate_phase_events"] == r["unexpected_events"] == r["out_of_order_phase_events"] == 1
    assert r["distinct_nodes_teardown_observed"] == 1 and r["distinct_nodes_all_three_phases_observed"] == 0
    assert r["unique_first_phase_outcomes"]["teardown"]["failed"] == 1
    monkeypatch.setattr(live._MarkerProgress, "LIMIT", 1)
    p2 = live._MarkerProgress(tmp_path / "other.json", _BINDING)
    p2.worker(a); p2.worker(a, ["one", "two"])
    assert json.loads(p2.path.read_text())["roster"]["truncated"]


def test_optional_failure_and_exact_checkpoint_binding(tmp_path, monkeypatch):
    path = tmp_path / "numeric-progress.json"
    p = live._MarkerProgress(path, _BINDING)
    args = (tmp_path, {"commit":"a"*40}, {"run_id":123,"run_attempt":1}, "b"*64, "not integration", "all", "1/24", 2)
    assert markers._numeric_progress_hash(*args) == hashlib.sha256(path.read_bytes()).hexdigest()
    assert markers._numeric_progress_hash(*args[:-1], 3) is None
    assert markers._numeric_progress_hash(tmp_path, args[1], {"run_id":123,"run_attempt":2}, *args[3:]) is None
    before = path.read_bytes()
    owner = object.__new__(live.LiveReport)
    owner.progress = p
    def refuse(*_):
        raise PermissionError("private failure never persisted")
    monkeypatch.setattr(markers, "_save_inventory", refuse)
    original = TimeoutError("synthetic original")
    with pytest.raises(TimeoutError) as error:
        try:
            raise original
        finally:
            owner._progress("finish", 1)
    assert error.value is original and path.read_bytes() == before and p.observer_error
    path.write_bytes(b"x" * 32769)
    assert markers._numeric_progress_hash(*args) is None


@pytest.mark.xdist_group(name="ci_marker_pytest_fixtures")
@pytest.mark.parametrize("enabled", [True, False])
def test_real_harmless_xdist_uses_same_selection_with_or_without_checkpoint(tmp_path, enabled):
    corpus = tmp_path / "corpus"
    tests = corpus / "tests"
    tests.mkdir(parents=True)
    for i in range(48):
        (tests / f"test_dummy_{i:02d}.py").write_text("def test_dummy_one(): pass\ndef test_dummy_two(): pass\n")
    (corpus / "pyproject.toml").write_text('[tool.pytest.ini_options]\naddopts = "-n 2 --dist=loadgroup"\n')
    out = corpus / "reports"; out.mkdir()
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]),
               PCC_MARKER_REPORT_DIR=str(out), PCC_MARKER_PARTITION="all", PCC_MARKER_SHARD="1/24",
               GITHUB_REPOSITORY="allstoalls/pcc",
               GITHUB_WORKFLOW_REF="allstoalls/pcc/.github/workflows/pcc1-package-parity.yml@refs/heads/main",
               GITHUB_SHA="a"*40, GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="1")
    env.pop("PCC_CI_STAGE1_MANIFEST_SHA256", None)
    if enabled:
        env["PCC_CI_STAGE1_MANIFEST_SHA256"] = "b"*64
    expected = shards.shard_files(corpus, "1/24", "not integration")
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "scripts.pytest_live_report",
        "--pcc-live-report", str(out/"live.jsonl"), "-p", "scripts.ci_pytest_markers",
        "-m", "not integration", "tests"], cwd=corpus, env=env, capture_output=True, text=True, timeout=30)
    assert run.returncode == 0
    inventories = [json.loads((out/f"inventory-gw{i}.json").read_text()) for i in range(2)]
    assert inventories[0] == inventories[1] and inventories[0]["files"] == expected
    count = len(inventories[0]["selected"])
    assert count == 2 * len(expected)
    path = out / "numeric-progress.json"
    if enabled:
        raw = path.read_text(); row = json.loads(raw)
        assert row["roster"]["complete_equal_roster_observed"] and row["roster"]["selected_count_first_observed"] == count
        assert row["reports"]["distinct_nodes_all_three_phases_observed"] == row["reports"]["distinct_nodes_teardown_observed"] == count
        assert row["session_exitstatus"] == 0 and row["qualification"] == "NOT_EVALUATED"
        assert not any(text in raw for text in ("test_dummy_", "gw0", str(corpus)))
    else:
        assert not path.exists()


def test_inactive_reporter_does_not_import_marker_or_consult_config(tmp_path, monkeypatch):
    import builtins
    monkeypatch.delenv("PCC_MARKER_REPORT_DIR", raising=False)
    monkeypatch.delenv("PCC_MARKER_SHARD", raising=False)
    actual_import = builtins.__import__
    consulted = []
    def guarded_import(name, *args, **kwargs):
        if name in ("scripts.ci_stage1_bundle", "scripts.ci_pytest_shards"):
            consulted.append(name)
        return actual_import(name, *args, **kwargs)
    def getoption(*args, **kwargs):
        consulted.append("config")
        return None
    monkeypatch.setattr(builtins, "__import__", guarded_import)
    assert live._MarkerProgress.create(tmp_path / "live.jsonl", NS(getoption=getoption)) is None
    assert not consulted


@pytest.mark.parametrize("control", [KeyboardInterrupt, SystemExit])
def test_optional_progress_control_signals_propagate(tmp_path, monkeypatch, control):
    original = control("synthetic user control")
    owner = object.__new__(live.LiveReport)
    def cancel(*_):
        raise original
    owner.progress = NS(finish=cancel, observer_error=False)
    with pytest.raises(control) as error:
        owner._progress("finish", 0)
    assert error.value is original and not owner.progress.observer_error
    monkeypatch.setattr(live._MarkerProgress, "create", cancel)
    config = NS(invocation_params=NS(args=[]), rootpath=tmp_path, inipath=None,
                getoption=lambda name, default=None: default)
    with pytest.raises(control) as error:
        live.LiveReport(tmp_path / "live.jsonl", config)
    assert error.value is original


@pytest.mark.parametrize("control", [KeyboardInterrupt, SystemExit])
def test_numeric_binding_propagates_control_but_skips_active_guard_cancellation(tmp_path, monkeypatch, control):
    path = tmp_path / "numeric-progress.json"
    live._MarkerProgress(path, _BINDING)
    args = (tmp_path, {"commit":"a"*40}, {"run_id":123,"run_attempt":1}, "b"*64, "not integration","all","1/24",2)
    original = control("synthetic user control")
    actual_open, attempted = Path.open, []
    def cancel(path_arg, *args, **kwargs):
        if path_arg == path:
            attempted.append(True)
            raise original
        return actual_open(path_arg, *args, **kwargs)
    monkeypatch.setattr(Path, "open", cancel)
    with pytest.raises(control) as error:
        markers._numeric_progress_hash(*args)
    assert error.value is original and attempted
    attempted.clear()
    with pytest.raises(control) as error:
        try:
            raise original
        finally:
            assert markers._numeric_progress_hash(*args) is None
    assert error.value is original and not attempted
