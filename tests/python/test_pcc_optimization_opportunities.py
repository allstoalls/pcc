"""Offline bootstrap timing contracts. No compiler or runtime provisioning."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import pcc_optimization_opportunities as tool
from scripts.research import compare_bootstrap_workers as workers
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
            tool.LINKS[0]: 1200,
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


@pytest.mark.parametrize("number", [1, 2])
def test_whole_stage_rss_uses_guarded_tree_and_checks_raw_samples(pair, tmp_path, number):
    folder = pair[number - 1]
    path = folder / "result.json"
    write(path, {
        "schema": "pcc.process_tree_sample.v1", "status": "COMPLETE",
        "returncode": 0, "elapsed_s": 11.5, "interval_s": 0.25, "sample_count": 2,
        "peak_tree_rss_bytes": 150, "max_tree_rss_bytes": 200,
        "command": ["python", "scripts/bootstrap.py", "--stage", str(number),
                    "--from-stage", str(number), "--out-dir", "/frozen"],
        "environment": {},
    })
    samples = folder / "samples.tsv"
    samples.write_text(
        "elapsed_s\ttree_rss_bytes\tprocess_count\tlargest_pid\tlargest_rss_bytes\tlargest_command\n"
        "0.1\t100\t1\t4\t100\tcompiler\n"
        "11.1\t150\t2\t5\t80\tsmoke\n"
    )
    info = tool.analyze(*pair)["stages"][number - 1]
    assert info["process_tree"] == dict(peak_tree_rss_bytes=150, max_tree_rss_bytes=200,
                                        interval_s=0.25)
    assert info["evidence_sha256"]["samples"] == hashlib.sha256(samples.read_bytes()).hexdigest()
    change(path, peak_tree_rss_bytes=100)
    with pytest.raises(ValueError, match="tree RSS"):
        tool.analyze(*pair)
    change(path, peak_tree_rss_bytes=150)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    manifest["stages"][number - 1]["peak_tree_rss_bytes"] = 149
    write(tmp_path / "manifest.json", manifest)
    with pytest.raises(ValueError, match="tree RSS"):
        tool.analyze(*pair)


def test_nested_costs_worker_sum_and_cpu_are_not_additive(pair):
    report = tool.analyze(*pair, target_seconds=6)
    first, second = report["stages"]
    assert first["wall_ms"] == 11000 and first["gap_ms"] == 5000
    assert first["compile_cpu_ms"] == 36500
    assert first["unranked_compile_ms"] == 800
    costs = second["ranked_windows"]
    assert [row["wall_ceiling_ms"] for row in costs] == [6000, 1600, 1200, 400]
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


def test_unused_capacity_conserves_worker_time_including_retries():
    log = [
        event("start", 3, "codegen", 10), event("calibrate", 4, "unknown", 11),
        event("cancel", 3, "codegen", 13), event("retire", 4, "unknown", 15),
        event("start", 5, "codegen", 16), event("retire", 5, "codegen", 17),
    ]
    row, _ = tool.worker_window(log, None, False, None, width=2)
    capacity = row["capacity"]
    assert capacity["launches"] == 3
    assert capacity["unused_worker_ms_by_period"] == dict(initial=1000, interior=4000, drain=1000)
    assert capacity["unused_worker_ms"] == 6000 == 2 * row["span_ms"] - row["worker_elapsed_sum_ms"]
    with pytest.raises(ValueError, match="exceeds supplied width"):
        tool.worker_window(log, None, False, None, width=1)
    with pytest.raises(ValueError, match="invalid worker width"):
        tool.worker_window([], None, False, None, width=0)


def test_capacity_uses_a_shared_timestamp_for_simultaneous_launches(tmp_path):
    path = tmp_path / "log"
    path.write_text("".join(records()))
    assert "worker_window" not in workers.read_workers(path, 1, width=6)[0]
    log = [event("start", 3, "codegen", 2), event("retire", 3, "codegen", 4)]
    with path.open("a") as stream:
        stream.writelines(log)
    report = workers.compare(path, path, 1, width=6)
    assert report["stage1"]["worker_window"]["capacity"]["unused_worker_ms_by_period"] == dict(
        initial=0, interior=0, drain=10000,
    )
    log.extend([event("start", 4, "codegen", 2), event("retire", 4, "codegen", 4)])
    row, _ = tool.worker_window(log, None, False, None, width=2)
    assert row["capacity"]["unused_worker_ms"] == 0
    with path.open("a") as stream:
        stream.writelines(log[2:])
    with pytest.raises(ValueError, match="complete singleton admissions"):
        workers.read_workers(path, 1, width=6)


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


def chain_files(root, folder):
    import struct

    (root / "pcc2.pcc-codegen-plan").write_text(
        "pcc.frontend-codegen-plan.v2\n/frozen/pcc1\n/frozen/pcc2\nrt\nprofile\n"
        "/frozen/pcc2.pcc-codegen-plan.internal-inputs\n/frozen/pcc2.pcc-pco.99\n1\n")
    manifest = json.loads((root / "manifest.json").read_text())
    for row in manifest["stages"]:
        (root / row["image"]).write_bytes(b"compiler")
        row["sha256"] = hashlib.sha256(b"compiler").hexdigest()
    write(root / "manifest.json", manifest)
    path = folder / "profile/stage2.json"
    change(path, total_ms=2000, phase_totals_ms={tool.EXPORT: 1000},
           counters=dict(json.loads(path.read_text())["counters"], multi_frontend_codegen_deferred=1))
    records_fe = "".join(records()).replace("index=7", "index=0").replace(
        "indexed-native-sections", "indexed-sidecar")
    be = records("module_0.direct.pidx")[-1].strip().replace(
        "indexed-native-sections", "indexed-deferred-sidecar")
    lines = [
        "pcc pipeline phase pid=99 name=compile_python_total start_ms=8000 end_ms=10000\n",
        records_fe, be + " backend_finalize_ns=25000000\n",
        "pcc indexed deferred decode artifact=module_0.direct.pidx "
        "target=aarch64-unknown-linux-gnu clock_ok=1 duration_ns=12300000\n",
    ]
    trace = ["backoff\t-1\t0\t1\t0\t0\t9.8\n"]
    for action, task, pid, phase, stamp in [
        ("start", 0, 8, "codegen", 10), ("retire", 0, 8, "codegen", 11),
        ("start", 1, 9, "unknown", 12), ("retire", 1, 9, "unknown", 15),
    ]:
        trace.append(f"{action}\t{task}\t{pid}\t0\t0\t0\t{stamp}\n")
        row = event(action, pid, phase, stamp).replace("task=1", f"task={task}")
        if task == 0:
            row = row.replace("indices=[] modules=[]", "indices=[0] modules=['example'] module_count=1")
        lines.append(row.rstrip() + " inputs=[3] \n")
    link = "pcc coarse phase scope=coordinator phase=artifact_link parent=none event="
    lines += [link + "begin clock_ok=1\n", link + "complete clock_ok=1 duration_ns=2000000000 "
              "gc_scope=process gc_available=1 gc_wide_delta_ok=1 gc_event_delta_ok=1 gc_allocations_delta=17\n"]
    (folder / "stderr").write_text("".join(lines))
    state = root / "pcc2.pcc-codegen-plan.state.99"
    (state / "manifests").mkdir(parents=True)
    (state / "results").mkdir()
    (state / "manifests/worker_0.manifest.chained-admission.tsv").write_text("".join(trace))
    stem = "pcc2.pcc-pco.99/module_0.direct"
    (state / "results/worker_0.tsv").write_text(
        "OK\t0\texample\t0\t0\t0\tmodule_0.ll\t0\t3\t100\tPIDX\t/frozen/" + stem + ".pidx\n")
    (root / "pcc2.pcc-codegen-plan.internal-inputs").write_text(
        "pcc.macho-internal-inputs.v1\n1\nPCO\t/frozen/" + stem + ".pco\n")
    (root / stem).parent.mkdir()
    (root / (stem + ".pidx")).write_bytes(b"abc")
    (root / (stem + ".pco")).write_bytes(
        struct.pack("<8sII", b"PCCNOBJ\x01", 1, 0) + struct.pack("<I6sI6s", 6, b"__TEXT", 6, b"__text")
        + struct.pack("<IIQQII", 0, 2, 0, 4, 0, 0) + b"abcd")


def _retry_chain(root, folder, task=0, attempts=1):
    chain_files(root, folder)
    log = folder / "stderr"
    trace = root / "pcc2.pcc-codegen-plan.state.99/manifests/worker_0.manifest.chained-admission.tsv"
    pid, phase, start = (8, "codegen", 10) if task == 0 else (9, "unknown", 12)
    begin = next(line for line in log.read_text().splitlines(True) if f"event=start task={task} " in line)
    trace_start = next(line for line in trace.read_text().splitlines(True) if line.startswith(f"start\t{task}\t"))
    final_start = start + attempts * .2
    messages, events = [], []
    for index in range(attempts):
        for action, stamp in [("start", start + .2 * index), ("cancel", start + .2 * index + .1)]:
            retry_pid = pid + (index + 1) * 10
            messages.append(begin.replace(f"pid={pid} ", f"pid={retry_pid} ").replace(
                "event=start", "event=" + action).replace(f"monotonic_s={start} ", f"monotonic_s={stamp} "))
            events.append(f"{action}\t{task}\t{retry_pid}\t0\t0\t0\t{stamp}\n")
    messages.append(begin.replace(f"monotonic_s={start} ", f"monotonic_s={final_start} "))
    events.append(trace_start.replace(f"\t{start}\n", f"\t{final_start}\n"))
    log.write_text(log.read_text().replace(begin, "".join(messages)))
    trace.write_text(trace.read_text().replace(trace_start, "".join(events)))
    return log, trace


@pytest.mark.parametrize("task,side", [(0, "frontend"), (1, "backend")])
def test_chain_counts_cancelled_attempts_only_in_the_window(pair, tmp_path, task, side):
    _retry_chain(tmp_path, pair[1], task, attempts=2)
    stage = tool.analyze(*pair, stage2_compiler_dir=tmp_path)["stages"][1]
    assert stage["worker_window"]["attempts"] == {"cancel": 2, "retire": 2}
    assert stage["worker_window"]["span_ms"] == 5000
    module, = stage["chained_emission"]["modules"]
    assert module["backend_start_ms"] == (2000 if task == 0 else 2400)
    assert module[side + "_task_ms"] == (600 if task == 0 else 2600)
    assert module[side + "_cancellations"] == 2
    assert module[side + "_cancelled_ms"] == 200
    assert stage["chained_emission"]["worker_sums_ms"][side + "_cancelled_ms"] == 200
    assert module["pidx_sha256"] == hashlib.sha256(b"abc").hexdigest()


@pytest.mark.parametrize("case", ["renamed", "pid", "no-retirement", "trace", "overlap", "too-many"])
def test_a_retry_must_match_its_cancelled_task_and_finish(pair, tmp_path, case):
    log, trace = _retry_chain(tmp_path, pair[1], attempts=3 if case == "too-many" else 1)
    lines = log.read_text()
    if case == "renamed":
        lines = "".join(line.replace("['example']", "['other']") if "pid=18 " in line else line
                        for line in lines.splitlines(True))
    if case == "pid":
        lines = lines.replace("pid=18 ", "pid=8 ")
        trace.write_text(trace.read_text().replace("\t18\t", "\t8\t"))
    if case == "no-retirement":
        lines = lines.replace("event=retire task=0", "event=cancel task=0")
        trace.write_text(trace.read_text().replace("retire\t0\t", "cancel\t0\t"))
    if case == "trace":
        trace.write_text(trace.read_text().replace("cancel\t0\t", "retire\t0\t"))
    if case == "overlap":
        lines = lines.replace("monotonic_s=10.2 ", "monotonic_s=10.05 ")
    log.write_text(lines)
    with pytest.raises(ValueError):
        tool.analyze(*pair, stage2_compiler_dir=tmp_path)


def test_complete_chain_binds_artifacts_without_sampling(pair, tmp_path):
    chain_files(tmp_path, pair[1])
    stage2 = tool.analyze(*pair, stage2_compiler_dir=tmp_path)["stages"][1]
    module, = stage2["chained_emission"]["modules"]
    assert module["frontend_task_ms"] == 1000 and module["backend_task_ms"] == 3000
    assert module["after_frontend_ms"] == 3000 and module["decode_ms"] == 12.3
    assert module["backend_finalize_ms"] == 25 and module["observed_passes"] is None
    assert module["pidx_sha256"] == hashlib.sha256(b"abc").hexdigest()
    assert module["text_bytes"] == 4 and module["relocations"] == 0
    assert stage2["deferred_link"] == {"wall_ms": 2000, "allocations": 17}
    assert stage2["unranked_compile_ms"] == 2000
    assert stage2["sampled_emission"] == {}


@pytest.mark.parametrize("before,after", [
    ("module_0.direct.pidx", "module_1.direct.pidx"), ("inputs=[3]", "inputs=[6]"),
    ("backend_finalize_ns=25000000", "backend_finalize_ns=-1"),
    ("duration_ns=2000000000", "duration_ns=8000000000"),
    ("codegen_complete=1", "codegen_complete=0"), ("task=0", "task=1"),
    ("pid=9", "pid=10"), ("module_count=1", "module_count=2"),
    ("event=begin", "event=complete"), ("indices=[0]", "indices=[1]"),
])
def test_chain_rejects_stale_or_incomplete_records(pair, tmp_path, before, after):
    chain_files(tmp_path, pair[1])
    trace = pair[1] / "stderr"
    assert before in trace.read_text()
    trace.write_text(trace.read_text().replace(before, after))
    with pytest.raises(ValueError):
        tool.analyze(*pair, stage2_compiler_dir=tmp_path)


def test_chain_rejects_different_link_object_set(pair, tmp_path):
    chain_files(tmp_path, pair[1])
    manifest = tmp_path / "pcc2.pcc-codegen-plan.internal-inputs"
    manifest.write_text(manifest.read_text().replace("module_0", "module_1"))
    with pytest.raises(ValueError, match="object set"):
        tool.analyze(*pair, stage2_compiler_dir=tmp_path)


@pytest.mark.parametrize("image", ["pcc1", "pcc2"])
def test_chain_verifies_binaries_against_manifest(pair, tmp_path, image):
    chain_files(tmp_path, pair[1])
    (tmp_path / image).write_bytes(b"stale")
    with pytest.raises(ValueError, match="binary"):
        tool.analyze(*pair, stage2_compiler_dir=tmp_path)


def host_files(directory):
    stem = directory / "module_0.direct"
    request = Path(str(stem) + ".pidx.request.json")
    write(request, {
        "schema": "pcc.indexed-handoff.request.v1", "module": "example",
        "index": 0, "target": "aarch64-unknown-linux-gnu", "passes": [],
        "output_path": "/frozen/pcc1.pcc-pco.88/module_0.direct.pco",
    })
    write(Path(str(stem) + ".pco.receipt.json"), {
        "schema": "pcc.indexed-handoff.receipt.v1",
        "request_sha256": hashlib.sha256(request.read_bytes()).hexdigest(),
        "backend_token": "a" * 64, "pidx_sha256": hashlib.sha256(b"abc").hexdigest(),
        "output_sha256": "e" * 64,
    })
    Path(str(stem) + ".pco.rss").write_text("pcc.worker-resource.v2\n21\ncomplete\n10\n14\n" + "a"*64 + "\n")
    (directory / "worker_0.manifest.indexed-stages.tsv").write_text(
        "start\t0\t20\t100\t900\t0\t10\nretire\t0\t20\t100\t0\t12\t12\n"
        "backoff\t-1\t0\t0\t900\t0\t12.5\n"
        "calibrate\t1\t21\t800\t900\t0\t13\nretire\t1\t21\t800\t0\t14\t15\n")


def split_records(name="example"):
    worker, kernel, capture, _, _, phase = records(name)
    worker = worker.replace("index=7", "index=0").rstrip() + " artifact=PIDX\n"
    front = phase.replace("indexed-native-sections", "indexed-sidecar").replace(
        "backend_call_inclusive_ns=1000", "backend_call_inclusive_ns=0")
    back = phase.replace("indexed-native-sections", "indexed-sidecar-backend").replace(
        "frontend_generate_ns=100", "frontend_generate_ns=0").rstrip() + " backend_finalize_ns=500\n"
    return [kernel, capture, front, worker, back]


def test_paired_worker_costs_attribute_deferred_emission(tmp_path):
    first, second = tmp_path / "one", tmp_path / "two"
    native = "".join(records()).rstrip() + " object_write_ns=1000\n"
    first.write_text(native)
    front = native.replace("indexed-native-sections", "indexed-sidecar")
    emission = records("module_7.direct.pidx")[-1].replace("indexed-native-sections", "indexed-deferred-sidecar")
    second.write_text(front + emission.rstrip() + " backend_finalize_ns=500 object_write_ns=3000\n"
                      "pcc indexed deferred decode artifact=module_7.direct.pidx "
                      "target=aarch64-unknown-linux-gnu clock_ok=1 duration_ns=12500000\n")
    result = workers.compare(first, second, 1)
    assert result["matching_ir_counts"] == 1
    times = result["cumulative_worker_ms"]
    assert times["object_write_ms"] == dict(stage1=0.001, stage2=0.003, delta=0.002)
    assert times["decode_ms"] == dict(stage1=None, stage2=12.5, delta=None)
    assert times["export_view_ms"] == dict(stage1=None, stage2=None, delta=None)
    assert times["backend_finalize_ms"] == dict(stage1=None, stage2=0.0005, delta=None)
    with pytest.raises(ValueError, match="partial worker"):
        workers.compare(first, second, 2)
    second.write_text(front)
    with pytest.raises(ValueError, match="missing indexed backend"):
        workers.compare(first, second, 1)
    second.write_text(native.replace("example", "another"))
    with pytest.raises(ValueError, match="module names differ"):
        workers.compare(first, second, 1)


def test_setup_costs_count_only_complete_singleton_measurements(tmp_path):
    first, second = tmp_path / "host", tmp_path / "native"
    rows = "".join(records("a") + records("b"))
    rows = rows.replace("module=b index=7", "module=b index=8")
    left = rows.replace("infer_ms=", "manifest_read_ns=125000 export_view_ns=3500000 parse_ms=2 infer_ms=")
    first.write_text(left)
    second.write_text(left.replace("manifest_read_ns=125000 ", "", 1)
                      .replace("export_view_ns=3500000", "export_view_ns=5250000", 1))
    times = workers.compare(first, second, 2)["cumulative_worker_ms"]
    assert times["manifest_read_ms"] == dict(stage1=0.25, stage2=None, delta=None)
    assert times["export_view_ms"] == dict(stage1=7, stage2=8.75, delta=1.75)
    assert times["parse_ms"] == dict(stage1=4, stage2=4, delta=0)


def test_split_host_keeps_both_phases_and_binds_the_receipt(pair, tmp_path):
    host_files(tmp_path)
    trace = pair[0] / "stderr"
    trace.write_text("".join(split_records()))
    first = tool.analyze(*pair, stage1_handoffs=tmp_path)["stages"][0]
    row, = first["hot_modules"]
    assert row["route"] == "indexed-sidecar" and row["backend_route"] == "indexed-sidecar-backend"
    assert row["frontend_generate_ms"] == 0.0001 and row["backend_inclusive_ms"] == 0.001
    assert row["backend_finalize_ms"] == 0.0005 and first["codegen_worker_sum_ms"] == 100
    trace.write_text(trace.read_text().replace("index=0", "index=1"))
    with pytest.raises(ValueError, match="receipt and worker"):
        tool.analyze(*pair, stage1_handoffs=tmp_path)
    (pair[1] / "stderr").write_text("".join(split_records()))
    with pytest.raises(ValueError, match="outside Stage1"):
        tool.analyze(*pair)


@pytest.mark.parametrize("line,old,new", [
    (3, " artifact=PIDX", ""), (3, "artifact=PIDX", "artifact=PCO"),
    (3, "artifact=PIDX", "artifact=1"), (3, "artifact=PIDX", "artifact=PIDX artifact=PIDX"),
    (3, "infer_ms=3", "infer_ms=PIDX"), (0, "blocks=10", "blocks=10 artifact=PIDX"),
    (2, "indexed-sidecar", "indexed-native-sections"), (2, "inclusive_ns=0", "inclusive_ns=1"),
    (4, "clock_ok=1", "clock_ok=0"), (4, "generate_ns=0", "generate_ns=1"),
    (4, "aarch64", "x86_64"), (4, "example", "another"),
])
def test_split_host_malformed_marker_or_phase_fails(line, old, new):
    rows = split_records()
    assert old in rows[line]
    rows[line] = rows[line].replace(old, new)
    with pytest.raises(ValueError):
        tool.module_metrics(rows, {}, 1)


def test_split_host_missing_duplicate_and_mixed_records_fail():
    rows = split_records()
    for invalid, count in ((rows[:-1], 1), (rows + rows[-1:], 1), (rows + records("other"), 2)):
        with pytest.raises(ValueError):
            tool.module_metrics(invalid, {}, count)


def test_host_and_deferred_artifact_identity_is_separate_from_timing(pair, tmp_path):
    host_files(tmp_path)
    chain_files(tmp_path, pair[1])
    report = tool.analyze(*pair, stage1_handoffs=tmp_path, stage2_compiler_dir=tmp_path)
    host = report["stages"][0]["host_handoffs"]
    assert host["backoff_events"] == 1
    assert host["wall_ms_by_active_workers"] == {"0": 1000, "1": 4000}
    assert host["modules"][0]["reserved_at_start_bytes"] == 800
    assert host["modules"][0]["peak_bytes"] == 14
    assert report["comparison"]["matching_artifacts"] == {"pidx_sha256": 1, "pco_sha256": 0}
    assert report["comparison"]["matched_backend_tasks"]["count"] == 0
    change(tmp_path / "module_0.direct.pco.receipt.json",
           output_sha256=hashlib.sha256((tmp_path / "pcc2.pcc-pco.99/module_0.direct.pco").read_bytes()).hexdigest())
    matched = tool.analyze(*pair, stage1_handoffs=tmp_path, stage2_compiler_dir=tmp_path)
    assert matched["comparison"]["matched_backend_tasks"]["largest_deltas"][0]["delta_ms"] == 1000


@pytest.mark.parametrize("file,before,after", [
    ("module_0.direct.pidx.request.json", "example", "changed"),
    ("module_0.direct.pco.rss", "a"*64, "b"*64),
    ("module_0.direct.pco.rss", "21\n", "22\n"),
    ("module_0.direct.pco.rss", "14\n", "15\n"),
    ("worker_0.manifest.indexed-stages.tsv", "calibrate", "cancel"),
    ("worker_0.manifest.indexed-stages.tsv", "14\t15", "14\t18"),
])
def test_host_unmatched_tasks_are_refused(pair, tmp_path, file, before, after):
    host_files(tmp_path)
    damaged = tmp_path / file
    damaged.write_text(damaged.read_text().replace(before, after))
    with pytest.raises(ValueError):
        tool.analyze(*pair, stage1_handoffs=tmp_path)


def test_host_prior_reconstructs_before_screening_an_alternative(tmp_path):
    from pcc.backend.self_backend_indexed_codec import _ARENA_FIELDS
    from pcc.frontends.python import worker_resource_plan as policy

    arenas = [[name, 0] for name, _, _ in _ARENA_FIELDS]
    arenas[0][1] = 1
    target = "arm64-apple-darwin"
    header = json.dumps({
        "schema": "pcc.self-backend.indexed-module.v1", "triple": target, "scalar_width": 8,
        "functions": [{"arenas": arenas}], "globals": [], "total_scalars": 1,
    }).encode()
    raw = b"PCCIDXMOD1\n%d\n" % len(header) + header + bytes(8)
    digest = hashlib.sha256(raw).hexdigest()
    modules = []
    native = {}
    for index in range(3):
        name = f"m{index}"
        (tmp_path / f"module_{index}.direct.pidx").write_bytes(raw)
        modules.append({"module": name, "admission_order": 2*index, "retirement_order": 2*index+1,
                        "requested_passes": ["mem2reg"] if index < 2 else [],
                        "peak_bytes": 100_000_000, "pidx_sha256": digest,
                        "reserved_at_start_bytes": (policy.peak_reservation(100_000_000)
                                                    if index == 1 else policy.peak_reservation(64*2**20 + 6*88))})
        native[name] = {"index": index, "pidx_sha256": digest, "pidx_bytes": len(raw)}
    host = {"target": target, "modules": list(reversed(modules))}
    result = tool.replay_host_prior(host, native, tmp_path)
    assert result["modules"][0]["module"] == "m1"
    assert result["below_padded_peak"] == {"v3": 2, "v4": 2}
    modules[1]["reserved_at_start_bytes"] += 1
    with pytest.raises(ValueError, match="v3 forecast differs"):
        tool.replay_host_prior(host, native, tmp_path)
    native["m2"]["pidx_sha256"] = "a"*64
    with pytest.raises(ValueError, match="PIDX differ"):
        tool.replay_host_prior(host, native, tmp_path)


@pytest.mark.parametrize("env,disabled", [({}, False), ({"PYTHONDONTWRITEBYTECODE": "1"}, True)])
def test_host_guard_identifies_cache_settings_without_exposing_paths(pair, env, disabled):
    path = pair[0] / "result.json"
    write(path, {
        "schema": "pcc.process_tree_sample.v1", "status": "COMPLETE",
        "returncode": 0, "elapsed_s": 12.5,
        "command": ["python", "scripts/bootstrap.py", "--stage", "1", "--out-dir", "/frozen"],
        "environment": dict(env, PYTHONPYCACHEPREFIX="/private/cache"),
    })
    report = tool.analyze(*pair)
    first = report["stages"][0]
    assert first["identity"]["guard_disables_bytecode_writes"] is disabled
    assert first["identity"]["guard_sets_pycache_prefix"] is True
    assert "/private/cache" not in json.dumps(report)
    assert ("PYTHONDONTWRITEBYTECODE" in tool.format_report(report)) is disabled
    change(path, command=["python", "bootstrap.py", "--stage", "1", "--out-dir", "/other"])
    with pytest.raises(ValueError, match="stale Stage1"):
        tool.analyze(*pair)


@pytest.mark.parametrize("prefix,disabled,cache", [
    (["-u", "PYTHONDONTWRITEBYTECODE", "-u", "OTHER", "PYTHONPYCACHEPREFIX=/cache/actual"], False, True),
    (["-i", "--", "LANG=C"], False, False),
    (["--unset=PYTHONPYCACHEPREFIX", "PYTHONDONTWRITEBYTECODE="], False, False),
    (["-u", "PYTHONDONTWRITEBYTECODE", "PYTHONDONTWRITEBYTECODE=1"], True, True),
    (["-S", "python"], None, None),
])
def test_guard_applies_env_prefix_only(pair, prefix, disabled, cache):
    path = pair[0] / "result.json"
    write(path, {
        "schema": "pcc.process_tree_sample.v1", "status": "COMPLETE",
        "returncode": 0, "elapsed_s": 12.5,
        "command": ["/usr/bin/env", *prefix, "python", "scripts/bootstrap.py",
                    "--stage", "1", "--out-dir", "/frozen", "PYTHONPYCACHEPREFIX="],
        "environment": {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONPYCACHEPREFIX": "/cache/parent"},
    })
    report = tool.analyze(*pair)
    identity = report["stages"][0]["identity"]
    assert identity.get("guard_disables_bytecode_writes") is disabled
    assert identity.get("guard_sets_pycache_prefix") is cache
    assert "/cache/" not in json.dumps(report)
