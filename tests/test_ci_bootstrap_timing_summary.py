"""Synthetic ordinary timing formats and host wrapper outcome controls only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

import pytest

from scripts import ci_bootstrap_timing_summary as timing

pytestmark = pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux"))

_PLATFORM = "linux-x86_64"
_TARGET = "x86_64-unknown-linux-gnu"
_SOURCE = {"commit": "a" * 40, "source_sha256": "b" * 64, "clean_commit": True}
_PRODUCER = {"repository": "allstoalls/pcc", "sha": "a" * 40, "run_id": 123, "run_attempt": 1}
_MANIFEST = "c" * 64
_COMMAND = ["python", "-m", "pytest", "synthetic-test"]


def _guard(tmp_path, **changes):
    g = {"schema": "pcc.process_tree_sample.v1", "status": "TIMEOUT", "returncode": -15,
         "command": _COMMAND, "cwd": str(tmp_path), "timeout_s": 3600,
         "max_tree_rss_bytes": 17179869184, "elapsed_s": 3600.13, "peak_tree_rss_bytes": 123456}
    g.update(changes)
    path = tmp_path / "result.json"
    path.write_text(json.dumps(g), encoding="utf-8")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def _out(tmp_path):
    return tmp_path / "stage-timing-summary.json"


def _stage(tmp_path, stage=2):
    path = tmp_path / "build" / "platform-bootstrap" / "gc0" / f"stage{stage}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _pipeline(pid, start, end, name="multi_frontend_codegen_parallel"):
    return (f"pcc pipeline phase pid={pid} name={name} start_ms={start} "
            f"end_ms={end} elapsed_ms={end-start}\n")


def _worker(module="private_module", *, complete=1, clock=1, route="indexed-native-sections"):
    fields = " ".join(f"{key}=7" for key in timing._BUCKETS)
    return (f"pcc indexed phase totals module={module} target={_TARGET} route={route} "
            f"codegen_complete={complete} clock_ok={clock} {fields}\n")


def _coarse(event, *, clock=1, extra=""):
    duration = " duration_ns=13" if event == "complete" and clock else ""
    return ("pcc coarse phase scope=backend_finalize phase=typed_publish parent=prepare "
            f"event={event} clock_ok={clock} module=private_module{duration}{extra}\n")


def _retain(tmp_path, fresh, *, guard=None, guard_sha=None, source=None, producer=None):
    if guard is None:
        guard, h = _guard(tmp_path)
        if guard_sha is None:
            guard_sha = h
    timing.retain(tmp_path, tmp_path, _SOURCE if source is None else source,
                  _PRODUCER if producer is None else producer, _MANIFEST,
                  guard, guard_sha, _COMMAND, 3600, _PLATFORM, fresh)


def test_observed_overlap_nested_worker_buckets_and_timeout_never_green(tmp_path):
    fresh = timing.fresh_stages(tmp_path, _PLATFORM)
    log = _stage(tmp_path)
    log.write_text(_pipeline(918272, 1, 11) + _pipeline(918272, 5, 15)
                   + _pipeline(918273, 20, 25)
                   + _pipeline(918272, 5, 8, "multi_frontend_codegen_safe_workers")
                   + _worker() + _worker(complete=0) + _worker(clock=0)
                   + _worker() + _coarse("begin") * 2 + _coarse("complete")
                   + "Unrelated ordinary text private_path/keep_this_out\n")
    _retain(tmp_path, fresh)
    raw = _out(tmp_path).read_text()
    s = json.loads(raw)
    assert s["outer_guard"]["status"] == "TIMEOUT"
    assert s["outer_guard"]["returncode"] == -15 and s["qualification"] == "NOT_EVALUATED"
    stage = s["stages"]["2"]
    assert stage["stage_completion"] == "NOT_ESTABLISHED" and stage["scan_complete"]
    assert stage["ambiguous_or_partial"]
    row = stage["pipeline_completed_interval_observations"]["multi_frontend_codegen_parallel"]
    assert row == dict(completed_records=3, observed_processes=2,
                       sum_process_interval_union_ms=19, max_single_process_interval_union_ms=14)
    assert stage["pipeline_completed_interval_observations"]["multi_frontend_codegen_safe_workers"]["sum_process_interval_union_ms"] == 3
    assert stage["worker_first_observed_top_level_ns"]["backend_call_inclusive_ns"] == 7
    assert stage["worker_first_observed_inclusive_children_ns"]["function_emit_inclusive_ns"] == {
        "parent": "backend_call_inclusive_ns", "ns": 7}
    assert stage["worker_incomplete_or_invalid_clock_reports"] == 2
    assert stage["worker_duplicate_identity_reports"] == 1
    assert stage["coarse_observed"]["backend_finalize.typed_publish"] == {
        "parent": "prepare", "begin_records": 2, "valid_completed_records": 1,
        "clock_invalid_records": 0, "sum_completed_inclusive_ns": 13}
    assert s["stages"]["3"]["status"] == "MISSING"
    for private in ("private_module", "private_path", "918272", "918273", str(tmp_path), "synthetic-test"):
        assert private not in raw


def test_rejects_unknown_wrong_clock_grammar_and_drops_raw_text(tmp_path):
    fresh = timing.fresh_stages(tmp_path, _PLATFORM)
    _stage(tmp_path).write_text(_pipeline(8, 1, 9, "unapproved_name")
        + _pipeline(8, 1, 9).replace("elapsed_ms=8", "elapsed_ms=1")
        + _pipeline(8, 1, 9).replace("end_ms=9", "end_ms=9 end_ms=9")
        + _worker("private/path") + _worker(route="private_route")
        + _coarse("complete", extra=" arbitrary=private_content")
        + "pcc coarse phase scope=coordinator phase=artifact_link parent=none event=complete clock_ok=0 gc_available=0\n")
    _retain(tmp_path, fresh)
    raw = _out(tmp_path).read_text()
    stage = json.loads(raw)["stages"]["2"]
    assert stage["rejected_known_prefix_records"] == 6
    assert not stage["pipeline_completed_interval_observations"]
    assert not stage["worker_first_observed_complete_by_route"]
    assert stage["coarse_observed"]["coordinator.artifact_link"]["clock_invalid_records"] == 1
    assert stage["coarse_observed"]["coordinator.artifact_link"]["sum_completed_inclusive_ns"] == 0
    assert stage["ambiguous_or_partial"]
    for private in ("unapproved_name", "private/path", "private_route", "private_content"):
        assert private not in raw


def test_oversize_partial_line_and_scan_caps(tmp_path, monkeypatch):
    fresh = timing.fresh_stages(tmp_path, _PLATFORM)
    monkeypatch.setattr(timing, "_LINE_BYTES", 256)
    log = _stage(tmp_path)
    log.write_bytes(_pipeline(1, 1, 11).encode() + b"x" * 500 + b"\n"
                    + _pipeline(1, 21, 31).encode()[:-1])
    _retain(tmp_path, fresh)
    s = json.loads(_out(tmp_path).read_text())["stages"]["2"]
    assert s["oversize_lines"] == 1 and s["trailing_partial_or_truncated"]
    assert not s["scan_complete"] and s["ambiguous_or_partial"]
    assert s["recognized_records"] == 1
    _out(tmp_path).unlink()
    monkeypatch.setattr(timing, "_SCAN_BYTES", 130)
    _retain(tmp_path, fresh)
    s = json.loads(_out(tmp_path).read_text())["stages"]["2"]
    assert not s["scan_complete"] and s["scan_bytes"] <= 130


@pytest.mark.parametrize("form", ["symlink", "fifo", "parent_symlink", "preexisting"])
def test_nonregular_or_preexisting_stage_is_not_read(tmp_path, form):
    import os
    if form == "preexisting":
        _stage(tmp_path).write_text(_pipeline(1, 1, 11))
    fresh = timing.fresh_stages(tmp_path, _PLATFORM)
    log = _stage(tmp_path)
    if form == "symlink":
        other = tmp_path / "private.txt"
        other.write_text("must_not_read")
        log.symlink_to(other)
    elif form == "fifo":
        os.mkfifo(log)
    elif form == "parent_symlink":
        log.parent.rmdir()
        other = tmp_path / "private_dir"
        other.mkdir()
        (other / "stage2.log").write_text("must_not_read")
        log.parent.symlink_to(other, target_is_directory=True)
    _retain(tmp_path, fresh)
    raw = _out(tmp_path).read_text()
    record = json.loads(raw)["stages"]["2"]
    assert record["status"] == ("PREEXISTING_OR_UNVERIFIED" if form == "preexisting" else "UNAVAILABLE")
    assert "must_not_read" not in raw and str(tmp_path) not in raw


@pytest.mark.parametrize("changes", [
    {"status": "RUNNING"}, {"command": ["different"]}, {"cwd": "/other"},
    {"max_tree_rss_bytes": 1}, {"timeout_s": 10}, {"elapsed_s": float("nan")},
])
def test_wrong_or_nonterminal_guard_creates_no_summary(tmp_path, changes):
    fresh = timing.fresh_stages(tmp_path, _PLATFORM)
    _stage(tmp_path).write_text(_pipeline(1, 1, 11))
    path, digest = _guard(tmp_path, **changes)
    _retain(tmp_path, fresh, guard=path, guard_sha=digest)
    assert not _out(tmp_path).exists()


def test_wrong_guard_hash_and_source_attempt_have_no_summary(tmp_path):
    fresh = timing.fresh_stages(tmp_path, _PLATFORM)
    _stage(tmp_path).write_text(_pipeline(1, 1, 11))
    path, digest = _guard(tmp_path)
    _retain(tmp_path, fresh, guard=path, guard_sha="e" * 64)
    assert not _out(tmp_path).exists()
    _retain(tmp_path, fresh, guard=path, guard_sha=digest, source=dict(_SOURCE, commit="f" * 40))
    assert not _out(tmp_path).exists()
    _retain(tmp_path, fresh, guard=path, guard_sha=digest, producer=dict(_PRODUCER, run_attempt=0))
    assert not _out(tmp_path).exists()


def test_failed_optional_sidecar_preserves_original_exception_and_guard(tmp_path, monkeypatch):
    fresh = timing.fresh_stages(tmp_path, _PLATFORM)
    _stage(tmp_path).write_text(_pipeline(1, 1, 11))
    path, digest = _guard(tmp_path)
    def blocked(*_):
        raise PermissionError("private message not persisted")
    monkeypatch.setattr(timing, "_atomic_write", blocked)
    original = TimeoutError("synthetic outer timeout")
    with pytest.raises(TimeoutError) as raised:
        try:
            raise original
        finally:
            _retain(tmp_path, fresh, guard=path, guard_sha=digest)
    assert raised.value is original and not _out(tmp_path).exists()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_deferred_phase_receipt_distinguishes_terminated_link(tmp_path):
    fresh = timing.fresh_stages(tmp_path, _PLATFORM)
    begin = "pcc coarse phase scope=coordinator phase={} parent={} event=begin clock_ok=1 gc_available=0\n"
    complete = "pcc coarse phase scope=coordinator phase={} parent={} event=complete clock_ok=1 duration_ns=13 gc_available=0\n"
    finished = ("deferred_workers", "deferred_result_validate", "deferred_manifest_write")
    text = "".join(begin.format(phase,"none") + complete.format(phase,"none") for phase in finished)
    text += begin.format("deferred_link_call","none")
    text += begin.format("artifact_link","none")
    text += begin.format("macho_stage_inputs","artifact_link") + complete.format("macho_stage_inputs","artifact_link")
    text += begin.format("macho_sign","macho_link_image")
    _stage(tmp_path).write_text(text)
    _retain(tmp_path, fresh)
    stage = json.loads(_out(tmp_path).read_text())["stages"]["2"]
    assert stage["rejected_known_prefix_records"] == 0
    rows = stage["coarse_observed"]
    for phase in finished + ("macho_stage_inputs",):
        assert rows["coordinator."+phase]["valid_completed_records"] == 1
    for phase in ("deferred_link_call","artifact_link","macho_sign"):
        row = rows["coordinator."+phase]
        assert (row["begin_records"], row["valid_completed_records"]) == (1,0)
    assert stage["ambiguous_or_partial"]
