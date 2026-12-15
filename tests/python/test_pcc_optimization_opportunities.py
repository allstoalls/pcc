"""Offline bootstrap timing contracts. No compiler or runtime provisioning."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import pcc_optimization_opportunities as tool
from tests.python.test_compare_stage1_modules import records


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def change(path, **fields):
    write(path, dict(json.loads(path.read_text()), **fields))


def stage(root, n):
    folder = root / f"stage{n}"
    profile = folder / "profile"
    profile.mkdir(parents=True)
    output = f"/frozen/pcc{n}"
    write(profile / f"stage{n}.result.json", {
        "schema": "pcc.bootstrap_stage_result.v1", "stage": n, "backend": "self",
        "output": output, "returncode": 0, "publish_barrier_returncode": 0,
        "wall_ms": 11000, "compile_wall_ms": 10000, "publish_barrier_ms": 1000,
        "compile_user_ms": 35000, "compile_sys_ms": 1500,
    })
    write(profile / f"stage{n}.json", {
        "schema": "pcc.profile.v1", "metadata": {"output_path": output, "backend": "self"},
        "total_ms": 9500, "counters": {"multi_files": 1, "multi_frontend_jobs": 6,
                                      "multi_frontend_action_cache_hits": 0},
        "phase_totals_ms": {
            "compile_python_total": 9500, "multi_frontend_codegen_parallel": 8000,
            tool.WORKERS: 6000, tool.EXPORT: 2000, tool.SUMMARY: 400,
            tool.PRELOAD: 100, tool.LINKS[0]: 1200,
        },
    })
    (folder / "stdout").write_text(
        "runtime: PCC_PYTHON_IR_PASSES=off PCC_SELF_BACKEND_JOBS=6 PCC_MACHO_LINK_JOBS=8\n"
        f"PCC_BOOTSTRAP_STAGE_RESULT stage={n} elapsed_ms=11000 output={output} rc=0\n"
    )
    (folder / "stderr").write_text("".join(records("example", codegen=100*n)))
    return folder


@pytest.fixture
def pair(tmp_path):
    write(tmp_path / "manifest.json", {
        "source": "a"*40, "compiler_commit": "b"*40, "runtime_sha256": "c"*64,
        "host": "aarch64-unknown-linux-gnu", "backend": "self",
        "stages": [{"stage": n, "image": f"pcc{n}", "sha256": "d"*64, "seconds": 11}
                   for n in (1, 2)],
    })
    return stage(tmp_path, 1), stage(tmp_path, 2)


def test_nested_costs_worker_sum_and_cpu_are_not_additive(pair):
    report = tool.analyze(*pair, target_seconds=6)
    first, second = report["stages"]
    assert first["wall_ms"] == 11000 and first["gap_ms"] == 5000
    assert first["compile_cpu_ms"] == 36500
    assert first["unranked_compile_ms"] == 800
    costs = second["ranked_windows"]
    assert [row["wall_ceiling_ms"] for row in costs] == [6000, 1500, 1200, 400, 100]
    assert costs[0]["saving_if_window_halved_ms"] == 3000
    assert costs[0]["remaining_gap_if_halved_ms"] == 2000
    assert costs[0]["remaining_gap_if_eliminated_ms"] == 0
    assert second["codegen_worker_sum_ms"] == 200
    assert report["comparison"]["largest_codegen_deltas"][0]["delta_ms"] == 100
    assert report["comparison"]["status"] == "observation_only"
    assert second["evidence_sha256"]["stderr"] == hashlib.sha256((pair[1] / "stderr").read_bytes()).hexdigest()


def event(action, pid, phase, stamp):
    return (f"pcc frontend admission event={action} task=1 pid={pid} phase='{phase}' "
            f"indices=[] modules=[] mapping_offset=0 peak_bytes=0 monotonic_s={stamp} input_count=1\n")


def deferred(folder):
    path = folder / "profile/stage2.json"
    change(path, total_ms=2000, phase_totals_ms={tool.EXPORT: 1200},
           counters=dict(json.loads(path.read_text())["counters"], multi_frontend_codegen_deferred=1))
    lines = [
        "pcc pipeline phase pid=99 name=compile_python_total start_ms=8000 end_ms=10000 elapsed_ms=2000\n",
        event("start", 3, "codegen", 10), event("start", 4, "unknown", 11),
        event("retire", 3, "codegen", 13), event("retire", 4, "unknown", 15),
        event("start", 5, "unknown", 16), event("retire", 5, "unknown", 17),
    ]
    (folder / "stderr").write_text("".join(lines + records("example")))
    stem = "/frozen/pcc2.pcc-pco.99/module_7.direct"
    (folder / "samples.tsv").write_text(
        "elapsed_s\ttree_rss_bytes\tprocess_count\tlargest_pid\tlargest_rss_bytes\tlargest_command\n"
        f"4\t100\t2\t4\t60\tpcc1 --pcc-self-backend-indexed-emit-worker {stem}.pidx {stem}.pco PCO\n"
    )


def test_deferred_overlap_bound_and_partial_pid_evidence(pair):
    deferred(pair[1])
    second = tool.analyze(*pair)["stages"][1]
    window = second["worker_window"]
    assert window["span_ms"] == 7000
    assert window["worker_elapsed_sum_ms"] == 8000
    assert window["wall_ms_by_active_workers"] == {"0": 1000, "1": 4000, "2": 2000}
    assert second["ranked_windows"][0]["wall_ceiling_ms"] == 7000
    assert second["outside_profile_and_worker_window_ms"] == 1000
    emission = second["sampled_emission"]
    assert emission["worker_tail_after_frontend_ms"] == 4000
    assert emission["tail_with_sampled_emit_task_ms"] == 2000
    assert emission["longest_in_tail"][0]["module"] == "example"
    assert second["gap_ms"] == 0


def test_unanchored_trace_is_observed_but_never_ranked(pair):
    deferred(pair[1])
    trace = pair[1] / "stderr"
    trace.write_text(trace.read_text().split("\n", 1)[1])
    second = tool.analyze(*pair)["stages"][1]
    assert not second["worker_window"]["anchored_after_profile"]
    assert second["outside_profile_and_worker_window_ms"] == 8000
    assert [r["window"] for r in second["ranked_windows"]] == ["exports_other"]
    assert not second["sampled_emission"]


def test_missing_profiles_and_settings_do_not_imply_zero_or_parity(pair):
    a, b = pair
    (b / "profile/stage2.json").unlink()
    (b / "stdout").unlink()
    (b / "stderr").unlink()
    report = tool.analyze(a / "profile", b / "profile/stage2.result.json")
    second = report["stages"][1]
    assert second["ranked_windows"] == []
    assert second["fallback_records"] is None and second["codegen_worker_sum_ms"] is None
    assert "python_ir_passes" in report["comparison"]["missing_identity"]
    assert "stage2_minus_stage1_wall_ms" not in report["comparison"]


@pytest.mark.parametrize("fields", [
    {"stage": 1}, {"returncode": 1}, {"publish_barrier_returncode": 1},
    {"compile_wall_ms": -1}, {"wall_ms": 15000}, {"compile_user_ms": True},
])
def test_invalid_results_refused(pair, fields):
    change(pair[1] / "profile/stage2.result.json", **fields)
    with pytest.raises(ValueError):
        tool.analyze(*pair)


@pytest.mark.parametrize("damage,reason", [
    ("policy", "python_ir_passes"), ("output", "output"), ("target", "target"),
    ("worker", "unfinished"), ("clock", "overlaps"), ("partial", "incomplete or mixed"),
    ("budget", "phase bounds"), ("duplicate", "ambiguous sampled worker PID"),
])
def test_mixed_or_incomplete_evidence_refused(pair, damage, reason):
    b = pair[1]
    deferred(b)
    trace = b / "stderr"
    if damage == "policy":
        log = b / "stdout"
        log.write_text(log.read_text().replace("PASSES=off", "PASSES=default"))
    elif damage == "output":
        change(b / "profile/stage2.json", metadata={"backend": "self", "output_path": "/other"})
    elif damage == "target":
        trace.write_text(trace.read_text().replace("aarch64-unknown-linux-gnu", "arm64-apple-darwin"))
    elif damage == "worker":
        trace.write_text(trace.read_text() + event("start", 8, "unknown", 17))
    elif damage == "clock":
        trace.write_text(trace.read_text().replace("monotonic_s=10 ", "monotonic_s=9 "))
    elif damage == "partial":
        trace.write_text(trace.read_text().replace("pcc direct indexed capture", "missing"))
    elif damage == "budget":
        change(b / "profile/stage2.json", phase_totals_ms={tool.EXPORT: 300, tool.SUMMARY: 600})
    else:
        trace.write_text(trace.read_text().replace("pid=5 ", "pid=4 "))
    with pytest.raises(ValueError, match=reason):
        tool.analyze(*pair)


def test_changed_worker_settings_hide_module_comparison(pair):
    change(pair[1] / "profile/stage2.json", counters={
        "multi_files": 1, "multi_frontend_jobs": 10, "multi_frontend_action_cache_hits": 0,
    })
    result = tool.analyze(*pair)["comparison"]
    assert result["different_settings"] == ["multi_frontend_jobs"]
    assert "largest_codegen_deltas" not in result


def test_other_source_cannot_supply_one_stage(pair, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    write(other / "manifest.json", dict(manifest, source="0" * 40))
    with pytest.raises(ValueError, match="stage identity mismatch: source"):
        tool.analyze(pair[0], stage(other, 2))


def test_mismatched_sample_stem_cannot_name_an_unknown_task(pair):
    deferred(pair[1])
    samples = pair[1] / "samples.tsv"
    samples.write_text(samples.read_text().replace("pcc2.pcc-pco.99", "pcc2.pcc-pco.98"))
    second = tool.analyze(*pair)["stages"][1]
    assert second["sampled_emission"] == {}
    assert second["worker_window"]["wall_ms_with_only_one_phase_active"]["unknown"] == 3000


def test_cancelled_attempts_are_in_the_span_but_not_sampled_completions(pair):
    deferred(pair[1])
    trace = pair[1] / "stderr"
    trace.write_text(trace.read_text() + event("start", 6, "codegen", 10)
                     + event("cancel", 6, "codegen", 16))
    second = tool.analyze(*pair)["stages"][1]
    assert second["worker_window"]["attempts"] == {"cancel": 1, "retire": 3}
    assert second["worker_window"]["span_ms"] == 7000
    assert second["worker_window"]["worker_elapsed_sum_ms"] == 14000
    assert second["sampled_emission"]["worker_tail_after_frontend_ms"] == 4000


def test_incomplete_sampler_result_disables_attribution(pair):
    deferred(pair[1])
    write(pair[1] / "result.json", {
        "schema": "pcc.process_tree_sample.v1", "status": "COMPLETE", "returncode": 0,
        "sample_count": 2, "elapsed_s": 12.5,
    })
    with pytest.raises(ValueError, match="incomplete process samples"):
        tool.analyze(*pair)


def test_cli_json_with_external_cwd(pair, tmp_path):
    cmd = [sys.executable, str(Path(tool.__file__).resolve()), "--stage1", str(pair[0]),
           "--stage2", str(pair[1]), "--format", "json", "--target-seconds", "7.5"]
    result = subprocess.run(cmd, check=True, cwd=tmp_path, text=True, capture_output=True, timeout=10)
    assert json.loads(result.stdout) == tool.analyze(*pair, target_seconds=7.5)
    assert str(tmp_path) not in result.stdout
