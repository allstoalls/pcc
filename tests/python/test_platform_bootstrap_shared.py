"""Qualification scheduling and immutable common-input contracts."""

import json
from pathlib import Path
import threading

import pytest

from scripts import bootstrap_platform as platform


def _fake_platform(tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline_targets

    monkeypatch.setattr(platform, "ROOT", tmp_path)
    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "x86_64-unknown-linux-gnu")
    monkeypatch.setattr(platform, "source_identity", lambda _dirty=False: {"commit": "frozen", "source_sha256": "a" * 64, "clean_commit": True})
    monkeypatch.setattr(platform, "build_configuration", lambda target: {"target": target, "threads": False})
    monkeypatch.setattr(platform, "dependency_receipt", lambda _path: {"format": "ELF"})
    events = []
    lock = threading.Lock()

    def run(command, *, cwd, env, log_path, timeout, rss_limit, native=False, cancel=None,
            observe_stage1=False, publish_worker_tree=False):
        with lock:
            events.append((list(command), dict(env), rss_limit, native, timeout))
        assert observe_stage1 == (Path(log_path).name == "stage1.log" and not native)
        log_path = Path(log_path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if "pcc.frontends.python.owned_runtime_build" in command:
            output = Path(command[command.index("--output") + 1])
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"immutable runtime")
            Path(str(output) + ".provenance.json").write_text('{}')
        elif "-o" in command:
            output = Path(command[command.index("-o") + 1])
            # Host pcc0 and native compilers write different images here, so
            # the chain runs on to stage3 and its pcc2/pcc3 fixed point.
            output.write_bytes(b"\x7fELF host-built compiler" if "-m" in command
                               else b"\x7fELF immutable compiler")
        elif "scripts.bootstrap_parity" in command:
            log_path.write_text("modeled parity output\n")
        elif log_path.name.startswith("canary"):
            assert "PCC_GC_BACKEND" not in env
            log_path.write_text("0\n" + str(2 ** 80 + 42) + "\n")
        return {"seconds": 1, "peak_tree_rss": 10, "command": list(command), "log": str(log_path)}

    monkeypatch.setattr(platform, "run", run)
    return events


def test_build_runtime_and_stage1_once_and_verify_current_collector(tmp_path, monkeypatch):
    events = _fake_platform(tmp_path, monkeypatch)
    monkeypatch.setenv("PCC_GC_BACKEND", "4")
    with pytest.raises(ValueError, match="single collector"):
        platform.run_matrix(("0", "1"), tmp_path / "matrix")
    assert not events
    receipt = platform.run_matrix(("0",), tmp_path / "matrix")
    runtime = [event for event in events if "pcc.frontends.python.owned_runtime_build" in event[0]]
    host_stage = [event for event in events if "pcc" in event[0] and "-m" in event[0] and "--ir-scaffold=on" in event[0]]
    assert len(runtime) == len(host_stage) == 1
    assert receipt["parallel_chains"] * receipt["jobs_per_chain"] <= 4
    assert receipt["qualified"]
    for chain in receipt["chains"]:
        assert [stage["stage"] for stage in chain["stages"]] == [1, 2, 3]
        assert chain["stages"][0]["reused"]
        assert chain["stages"][0]["sha256"] == receipt["shared"]["stages"][0]["sha256"]
        assert chain["worker_jobs"] * receipt["parallel_chains"] <= 4
        assert chain["tree_rss_limit"] * receipt["parallel_chains"] <= receipt["aggregate_rss_limit"]
        assert chain["stages"][0]["canary"]["run"]["command"]
        log = Path(chain["stages"][0]["canary"]["run"]["log"])
        assert log.read_text().splitlines()[0] == chain["gc"]
    saved = json.loads((tmp_path / "matrix" / "matrix-receipt.json").read_text())
    assert saved["source"] == receipt["source"]


def _stage_compile_events(events):
    return [event for event in events if "--ir-scaffold=on" in event[0]]


def _assert_stage_worker_budget(events, jobs, rss_limit, timeout):
    assert [event[3] for event in events] == [False, True, True]
    for _command, env, actual_rss, native, actual_timeout in events:
        assert env["PCC_PY_FRONTEND_JOBS"] == str(jobs)
        assert env["PCC_SELF_BACKEND_JOBS"] == str(jobs)
        assert env["PCC_WORKER_TREE_BUDGET_BYTES"] == str(rss_limit)
        assert actual_rss == rss_limit
        assert actual_timeout == timeout
        assert env["PCC_PY_FRONTEND_IR_CACHE"] == env["PCC_SELF_BACKEND_OBJECT_CACHE"] == "0"
        if native:
            assert env["PCC_HOST_PYTHON"].endswith("forbidden-host-python")


@pytest.mark.parametrize("cpu_budget,host_cpus,expected", [(4, 8, 4), (8, 3, 3), (1, 8, 1)])
def test_single_chain_matrix_inherits_stage1_worker_budget(
    tmp_path, monkeypatch, cpu_budget, host_cpus, expected,
):
    events = _fake_platform(tmp_path, monkeypatch)
    monkeypatch.setattr(platform.os, "cpu_count", lambda: host_cpus)
    receipt = platform.run_matrix(("0",), tmp_path / "matrix",
                                  cpu_budget=cpu_budget, timeout=1800)
    assert receipt["parallel_chains"] == 1
    assert receipt["shared"]["worker_jobs"] == expected
    assert receipt["jobs_per_chain"] == receipt["chains"][0]["worker_jobs"] == expected
    assert receipt["aggregate_rss_limit"] == receipt["chains"][0]["tree_rss_limit"] == 17179869184
    _assert_stage_worker_budget(_stage_compile_events(events), expected, 17179869184, 1800)


@pytest.mark.parametrize("jobs", [1, 3, 4])
def test_admitted_stage1_worker_budget_is_reused_for_later_stages(tmp_path, monkeypatch, jobs):
    events = _fake_platform(tmp_path, monkeypatch)
    rss_limit = 17179869184
    shared = platform.run_chain("0", tmp_path / "shared", stage_limit=1,
                                jobs=jobs, timeout=1800, rss_limit=rss_limit)
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "1")
    receipt = platform.run_from_shared("0", tmp_path / "gc0",
                                      timeout=1800, rss_limit=rss_limit)
    stages = _stage_compile_events(events)
    assert receipt["worker_jobs"] == shared["worker_jobs"] == jobs
    assert stages[1][0][0] == shared["compiler_path"]
    stage2_command = stages[1][0]
    assert stages[2][0][0] == stage2_command[stage2_command.index("-o") + 1]
    _assert_stage_worker_budget(stages, jobs, rss_limit, 1800)


@pytest.mark.parametrize("invalid_budget", [None, True, 0, -1, "4"])
def test_invalid_admitted_stage1_worker_budget_never_executes_native_chain(
    tmp_path, monkeypatch, invalid_budget,
):
    events = _fake_platform(tmp_path, monkeypatch)
    shared = platform.run_chain("0", tmp_path / "shared", stage_limit=1, jobs=4)
    if invalid_budget is None:
        del shared["worker_jobs"]
    else:
        shared["worker_jobs"] = invalid_budget
    (tmp_path / "shared" / "receipt.json").write_text(json.dumps(shared))
    events.clear()
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "1")
    with pytest.raises(RuntimeError, match="shared Stage1 worker budget"):
        platform.run_from_shared("0", tmp_path / "gc0")
    assert events == []


def test_separate_gates_reuse_one_shared_preparation(tmp_path, monkeypatch):
    events = _fake_platform(tmp_path, monkeypatch)
    # Exercise mocked provisioning only after replacing platform.run.
    # The real guard and the enclosing launcher environment remain unchanged.
    monkeypatch.delenv("PCC_TEST_NO_NATIVE_PROVISIONING", raising=False)
    for index in range(2):
        assert platform.run_from_shared("0", tmp_path / f"run{index}")["qualified"]
    assert sum("pcc.frontends.python.owned_runtime_build" in event[0] for event in events) == 1


@pytest.mark.parametrize("stage_limit", (1, 2, 3))
@pytest.mark.parametrize("stage1_timeout", (None, 7200))
def test_stage1_deadline_does_not_extend_runtime_later_stages_or_canaries(
    tmp_path, monkeypatch, stage_limit, stage1_timeout,
):
    events = _fake_platform(tmp_path, monkeypatch)
    receipt = platform.run_matrix(
        ("0",), tmp_path / "matrix",
        stage_limit=stage_limit, timeout=6000, stage1_timeout=stage1_timeout,
    )
    assert receipt["gc_backends"] == ["0"]
    assert receipt["aggregate_rss_limit"] == 17179869184
    assert receipt["parallel_chains"] == 1
    host_builds = canary_runs = 0
    for command, _environment, _rss, native, deadline in events:
        if "--ir-scaffold=on" in command and "-m" in command:
            host_builds += 1
            assert not native
            assert deadline == (6000 if stage1_timeout is None else stage1_timeout)
        elif "-o" in command or "pcc.frontends.python.owned_runtime_build" in command:
            assert deadline == 6000
        elif "scripts.bootstrap_parity" in command:
            assert not native and deadline == 6000
        else:
            canary_runs += 1
            assert native and deadline == 60
    assert host_builds == 1
    assert canary_runs == 1 + stage_limit


def test_reused_compiler_must_repeat_host_parity_before_stage2(tmp_path, monkeypatch):
    events = _fake_platform(tmp_path, monkeypatch)
    common = platform.run_chain("0", tmp_path / "shared", stage_limit=1, jobs=4)
    first = common["stages"][0]
    assert first["parity"]["command"][-3] == common["compiler_path"]
    assert first["peak_command_tree_rss"] == 10
    assert first["stage_wall_seconds"] >= 0
    original = platform.run
    events.clear()

    def reject(command, **options):
        if "scripts.bootstrap_parity" in command:
            assert command[-3:] == [common["compiler_path"], str(tmp_path / "peer"), "1"]
            raise RuntimeError("pcc0 and pcc1 differ")
        return original(command, **options)

    monkeypatch.setattr(platform, "run", reject)
    with pytest.raises(RuntimeError, match="pcc0 and pcc1 differ"):
        platform.run_chain("0", tmp_path / "peer", shared=common, jobs=4)
    assert not _stage_compile_events(events)
    failure = json.loads((tmp_path / "peer/failure.json").read_text())
    assert "parity" not in failure["incomplete_stage"]
    assert failure["stages"] == []
    assert "parity" in first


def test_stage1_deadline_survives_run_chain_lock_recursion(tmp_path, monkeypatch):
    events = _fake_platform(tmp_path, monkeypatch)
    platform.run_chain("0", tmp_path / "chain", stage_limit=1,
                       timeout=6000, stage1_timeout=7200)
    assert [event[4] for event in events] == [6000, 7200, 6000, 60, 6000]
    assert "scripts.bootstrap_parity" in events[-1][0]


def test_same_integration_run_peers_wait_and_reuse_the_common_build(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import contextmanager

    events = _fake_platform(tmp_path, monkeypatch)
    modeled_run = platform.run
    # The model is installed first. Keep real subprocess execution forbidden
    # while locally allowing this test's modeled shared preparation only.
    external_calls = []

    def forbidden_execution(*args, **kwargs):
        external_calls.append((args, kwargs))
        raise AssertionError("shared-queue model must not execute a real child")

    for name in ("Popen", "run", "check_output"):
        monkeypatch.setattr(platform.subprocess, name, forbidden_execution)
    monkeypatch.delenv("PCC_TEST_NO_NATIVE_PROVISIONING", raising=False)
    started = threading.Event()
    second_queued = threading.Event()
    release = threading.Event()
    original = platform.run_chain
    original_admission = platform._same_run_admission
    admissions = []
    admission_lock = threading.Lock()

    @contextmanager
    def admission(*args, **kwargs):
        with admission_lock:
            admissions.append((args, kwargs))
            if len(admissions) == 2:
                second_queued.set()
        with original_admission(*args, **kwargs):
            yield

    def run_chain(*args, **kwargs):
        assert platform.run is modeled_run
        if kwargs.get("shared") is not None and args[0] == "0":
            started.set()
            assert release.wait(3)
        return original(*args, **kwargs)

    monkeypatch.setattr(platform, "_same_run_admission", admission)
    monkeypatch.setattr(platform, "run_chain", run_chain)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(platform.run_from_shared, "0", tmp_path / "gc0", run_id="same-session")
        try:
            assert started.wait(3)
            second = pool.submit(platform.run_from_shared, "0", tmp_path / "peer", run_id="same-session")
            assert second_queued.wait(3)
            assert not second.done()
        finally:
            release.set()
        assert first.result()["qualified"] and second.result()["qualified"]
    assert len(admissions) == 2 and platform.run is modeled_run
    assert sum("pcc.frontends.python.owned_runtime_build" in event[0] for event in events) == 1
    assert sum("--ir-scaffold=on" in event[0] and "-m" in event[0] for event in events) == 1
    assert external_calls == []


def test_same_run_guard_still_rejects_unadmitted_inputs_with_a_mocked_runner(tmp_path, monkeypatch):
    events = _fake_platform(tmp_path, monkeypatch)
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "1")

    def forbidden_execution(*args, **kwargs):
        raise AssertionError("no-provision guard must reject before real execution")

    monkeypatch.setattr(platform.subprocess, "Popen", forbidden_execution)
    with pytest.raises(RuntimeError, match="automatic rebuild is disabled"):
        platform.run_from_shared("0", tmp_path / "gc0", run_id="same-session")
    assert events == []
    assert not (tmp_path / "shared" / "receipt.json").exists()
    assert not (tmp_path / "gc0" / "receipt.json").exists()


def test_peer_queue_preserves_external_build_contention_rejection(tmp_path, monkeypatch):
    _fake_platform(tmp_path, monkeypatch)
    with platform.performance_lock():
        with pytest.raises(OSError):
            platform.run_from_shared("0", tmp_path / "gc0", run_id="a-different-session")
    assert not (tmp_path / "gc0" / "receipt.json").exists()


def test_shared_input_drift_is_rejected_before_native_stage(tmp_path, monkeypatch):
    events = _fake_platform(tmp_path, monkeypatch)
    shared = platform.run_chain("0", tmp_path / "shared", stage_limit=1)
    Path(shared["compiler_path"]).write_bytes(b"tampered")
    count = len(events)
    with pytest.raises(RuntimeError, match="shared Stage1 identity changed"):
        platform.run_chain("0", tmp_path / "peer", shared=shared)
    assert len(events) == count


def test_pe_fixed_point_does_not_ignore_metadata_bytes():
    import struct

    image = bytearray(512)
    image[:2] = b"MZ"
    struct.pack_into("<I", image, 60, 64)
    image[64:68] = b"PE\0\0"
    other = bytearray(image)
    other[64 + 8] = 1
    assert platform.normalized_image(bytes(image)) != platform.normalized_image(bytes(other))


@pytest.mark.parametrize("capture", [None, "0", "1"])
@pytest.mark.parametrize("gc_backend", (0,))
def test_stage_environment_enables_capture_for_direct_output(monkeypatch, capture, gc_backend):
    if capture is None:
        monkeypatch.delenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", raising=False)
    else:
        monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", capture)
    environment = platform._stage_environment(gc_backend)
    assert environment["PCC_DIRECT_INDEXED_KERNEL_EMIT"] == "1"
    assert environment.get("PCC_DIRECT_INDEXED_KERNEL_CAPTURE") == "1"


@pytest.mark.parametrize("target", [
    "aarch64-unknown-linux-gnu",
    "x86_64-unknown-linux-gnu",
    "x86_64-pc-windows-msvc",
])
def test_stage_environment_drives_real_indexed_worker(tmp_path, monkeypatch, target):
    from pcc.frontends.python import pipeline, pipeline_targets

    # Start from the clean CI environment, rather than a developer shell that
    # already enables capture. Keep the harness's actual stage settings.
    for name in tuple(platform.os.environ):
        if name.startswith(("PCC_DIRECT_INDEXED_", "PCC_TEXT_INDEXED_")):
            monkeypatch.delenv(name)
    for name, value in platform._stage_environment(0).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: target)
    source = tmp_path / "probe.py"
    source.write_text("def answer(value: int) -> int:\n    return value + 2\nprint(answer(40))\n")
    manifest = tmp_path / "worker.manifest"
    result = tmp_path / "result.tsv"
    pipeline._write_python_frontend_worker_manifest(
        str(manifest), str(result), str(tmp_path), "", "", [str(source)],
        ["probe"], [0], entry_module="probe", sibling_inits=(),
        ir_scaffold_mode="on", verbose=False,
    )
    assert pipeline.run_python_multi_codegen_worker(str(manifest)) == 0, result.read_text()
    object_path = tmp_path / "module_0.direct.pco"
    assert object_path.stat().st_size > 0
    assert "\tPCO\t" + str(object_path) in result.read_text()


def test_canary_compile_progress_keeps_original_failure_and_guard(tmp_path):
    import subprocess

    command = ["native-pcc1", "canary.py", "-o", "canary1", "--backend", "self"]
    failure = subprocess.CalledProcessError(1, command)
    env = {"PCC_DEBUG_WORKER_RERAISE": "1", "PCC_COMPILE_PROGRESS_FILE": "caller-owned"}
    options = dict(cwd=tmp_path, log_path=tmp_path / "canary1-compile.log",
                   timeout=90, rss_limit=1073741824, native=True)
    calls = []

    def guarded(actual, *, env, **kwargs):
        assert actual == command and kwargs == options
        assert env["PCC_DEBUG_WORKER_RERAISE"] == "1"
        base = Path(env["PCC_COMPILE_PROGRESS_FILE"])
        assert base.parent.parent == tmp_path and base.name == "progress"
        calls.append(base.parent)
        for ending, value in ((".10", "canary\n"), (".fn.10", "canary :: run\n"),
                             (".fail.10", "Exception: native detail\n")):
            Path(str(base) + ending).write_text(value, newline="\n")
        Path(str(base) + ".fail.11").write_bytes(b"x" * 5000)
        Path(str(base) + ".unrelated.10").write_text("not a marker")
        for pid in range(20, 40):
            Path(str(base) + "." + str(pid)).write_text("bounded")
        raise failure

    with pytest.raises(subprocess.CalledProcessError) as caught:
        platform._run_canary_compile_with_progress(guarded, command, out_dir=tmp_path,
                                                   stage=1, env=env, **options)
    assert caught.value is failure and env["PCC_COMPILE_PROGRESS_FILE"] == "caller-owned"
    assert len(calls) == 1 and not calls[0].exists()
    [path] = tmp_path.glob("canary1-worker-progress-*.json")
    receipt = json.loads(path.read_text())
    assert receipt["schema"] == "pcc.canary-worker-progress.v1"
    assert receipt["diagnostic_only"] and not receipt["qualified"] and not receipt["admissible"]
    assert len(receipt["markers"]) == 16 and receipt["omitted"] == 8
    assert not receipt["inventory_truncated"] and receipt["unreadable"] == 0
    by_marker = {row["marker"]: row for row in receipt["markers"]}
    assert by_marker["progress.10"]["text"] == "canary\n"
    assert by_marker["progress.fn.10"]["text"] == "canary :: run\n"
    assert by_marker["progress.fail.10"]["text"] == "Exception: native detail\n"
    assert by_marker["progress.fail.11"]["truncated"]
    assert len(by_marker["progress.fail.11"]["text"]) == 4096
    assert "progress.unrelated.10" not in by_marker


def test_canary_compile_progress_success_and_optional_io_do_not_change_result(tmp_path, monkeypatch):
    command = ["native-pcc1"]
    original = {"PCC_DEBUG_WORKER_RERAISE": "1"}
    actual = object()
    calls = []

    def guarded(command, *, env, **options):
        calls.append(dict(env))
        if "PCC_COMPILE_PROGRESS_FILE" in env:
            Path(env["PCC_COMPILE_PROGRESS_FILE"] + ".2").write_text("canary")
        return actual

    assert platform._run_canary_compile_with_progress(
        guarded, command, out_dir=tmp_path, stage=1, env=original) is actual
    assert calls and "PCC_COMPILE_PROGRESS_FILE" in calls[0]
    assert original == {"PCC_DEBUG_WORKER_RERAISE": "1"}
    assert not list(tmp_path.iterdir())

    def denied(*args, **kwargs):
        raise OSError("diagnostic unavailable")

    monkeypatch.setattr(platform.tempfile, "TemporaryDirectory", denied)
    assert platform._run_canary_compile_with_progress(
        guarded, command, out_dir=tmp_path, stage=1, env=original) is actual
    assert calls[-1] == original


def test_canary_compile_progress_receipt_failure_cannot_hide_primary_error(tmp_path, monkeypatch):
    failure = RuntimeError("original compiler failure")

    def denied(*args, **kwargs):
        raise OSError("diagnostic publication denied")

    def guarded(*args, **kwargs):
        raise failure

    monkeypatch.setattr(platform, "_retain_canary_worker_progress", denied)
    with pytest.raises(RuntimeError) as caught:
        platform._run_canary_compile_with_progress(
            guarded, ["native-pcc1"], out_dir=tmp_path, stage=1, env={})
    assert caught.value is failure
    assert not list(tmp_path.iterdir())


def test_failed_stage1_canary_preserves_marker_without_qualifying(tmp_path, monkeypatch):
    import subprocess

    _fake_platform(tmp_path, monkeypatch)
    original = platform.run
    failed = []

    def run(command, *, env, log_path, **options):
        if Path(log_path).name == "canary1-compile.log":
            assert env["PCC_DEBUG_WORKER_RERAISE"] == "1"
            base = Path(env["PCC_COMPILE_PROGRESS_FILE"])
            Path(str(base) + ".42").write_text("canary\n", newline="\n")
            Path(str(base) + ".fail.42").write_text("Exception: packed failure\n", newline="\n")
            Path(log_path).write_bytes((str(command[1]) + ":3:5: error: PCC-PY-COMPILE-001: "
                "[python-frontend] ordinary private message\r\n").encode("utf-8"))
            error = subprocess.CalledProcessError(1, command)
            failed.append(error)
            raise error
        return original(command, env=env, log_path=log_path, **options)

    monkeypatch.setattr(platform, "run", run)
    directory = tmp_path / "shared"
    with pytest.raises(subprocess.CalledProcessError) as caught:
        platform.run_chain("0", directory, stage_limit=1, jobs=1, timeout=90)
    assert caught.value is failed[0]
    assert not (directory / "receipt.json").exists()
    failure = json.loads((directory / "failure.json").read_text())
    assert failure["stages"] == [] and failure["incomplete_stage"]["canary_status"] == "pending"
    summary = failure["incomplete_stage"]["canary_compile_diagnostic_summary"]
    assert summary["status"] == "OBSERVED" and summary["returncode"] == 1
    assert summary["diagnostic"] == {"code": "PCC-PY-COMPILE-001", "severity": "error",
        "phase": "python-frontend", "location": {"fixture": "generated_bootstrap_canary", "line": 3, "col": 5}}
    assert summary["diagnostic_only"] and not summary["qualified"] and not summary["admissible"]
    assert "ordinary private message" not in json.dumps(summary) and str(directory) not in json.dumps(summary)
    [path] = directory.glob("canary1-worker-progress-*.json")
    diagnostic = json.loads(path.read_text())
    assert diagnostic["diagnostic_only"] and not diagnostic["qualified"] and not diagnostic["admissible"]
    assert any(row["text"] == "Exception: packed failure\n" for row in diagnostic["markers"])



def _make_canary_diagnostic_case(directory, payload=None):
    import subprocess

    directory.mkdir(exist_ok=True)
    source = directory / "canary.py"
    source.write_text("value = 1\nprint(value)\n", encoding="utf-8")
    suffix = ".exe" if platform.os.name == "nt" else ""
    compiler = str(directory / ("pcc1" + suffix))
    command = [compiler, str(source), "-o", str(directory / ("canary1" + suffix)), "--backend", "self"]
    incomplete = {"stage": 1, "canary_status": "pending", "image": {"path": compiler}}
    log = directory / "canary1-compile.log"
    if payload is not None:
        log.write_bytes(payload)
    return source, command, incomplete, log, subprocess.CalledProcessError(1, command)


@pytest.mark.parametrize("mode,status,headers", (
    ("missing", "UNAVAILABLE", 0), ("unknown", "UNAVAILABLE", 0),
    ("wrong-source", "UNAVAILABLE", 0), ("partial-line", "UNAVAILABLE", 0),
    ("duplicate", "AMBIGUOUS", 2), ("partial-tail", "AMBIGUOUS", 1), ("truncated", "TRUNCATED", 1),
    ("ordinary", "OBSERVED", 1), ("minimal", "OBSERVED", 1),
    ("wrong-coordinate", "OBSERVED", 1), ("public-coordinate", "OBSERVED", 1),
    ("modified-fixture", "OBSERVED", 1),
))
def test_canary_compile_diagnostic_summary_bounded_known_headers(tmp_path, mode, status, headers):
    source, command, incomplete, log, error = _make_canary_diagnostic_case(tmp_path)
    header = b"error: PCC-PY-COMPILE-001: [python-frontend] hidden synthetic message\n"
    known_location = str(source).encode("utf-8") + b":9999:1: " + header
    public_location = str(source).encode("utf-8") + b":3:5: " + header
    if mode in ("public-coordinate", "wrong-coordinate"):
        source.write_text(platform._PUBLIC_BOOTSTRAP_CANARY, encoding="utf-8")
    elif mode == "modified-fixture":
        # Preserve coordinate bounds but change the public fixture bytes.
        source.write_text(platform._PUBLIC_BOOTSTRAP_CANARY.replace("value: int", "value: str"), encoding="utf-8")
    payloads = {
        "unknown": b"error: OTHER-CODE: [internal] hidden synthetic message\n",
        "wrong-source": b"private-file.py:1:1: " + header,
        "partial-line": header[:-1], "duplicate": header + header, "partial-tail": header + header[:-1],
        "truncated": b"unrecognized line\n" * 2048 + header,
        "ordinary": header, "minimal": b"error: PCC-PY-COMPILE-001: compile failed\n",
        "wrong-coordinate": known_location, "public-coordinate": public_location,
        "modified-fixture": public_location,
    }
    if mode in payloads:
        log.write_bytes(payloads[mode])
    result = platform._canary_compile_diagnostic_summary(
        tmp_path, source, incomplete, "canary_compile", command, error)
    assert result["status"] == status and result["recognized_headers"] == headers
    assert result["stage"] == 1 and result["phase"] == "canary_compile" and result["returncode"] == 1
    assert result["diagnostic_only"] and not result["qualified"] and not result["admissible"]
    assert result["scanned_bytes"] <= platform._CANARY_DIAGNOSTIC_READ_LIMIT
    if mode == "missing":
        assert result["log_bytes"] is None and result["truncated"] is None
    else:
        assert result["log_bytes"] == len(payloads[mode])
        assert result["scanned_bytes"] == min(len(payloads[mode]), platform._CANARY_DIAGNOSTIC_READ_LIMIT)
        assert result["truncated"] is (mode == "truncated")
    if status == "OBSERVED":
        location = ({"fixture": "generated_bootstrap_canary", "line": 3, "col": 5}
                    if mode == "public-coordinate" else None)
        assert result["diagnostic"] == {"code": "PCC-PY-COMPILE-001", "severity": "error",
            "phase": None if mode == "minimal" else "python-frontend", "location": location}
    else:
        assert result["diagnostic"] is None
    assert "hidden synthetic message" not in json.dumps(result) and str(tmp_path) not in json.dumps(result)


def test_canary_compile_diagnostic_summary_refuses_nonregular_and_denied(tmp_path, monkeypatch):
    import stat
    from types import SimpleNamespace

    source, command, incomplete, log, error = _make_canary_diagnostic_case(
        tmp_path, b"error: PCC-PY-COMPILE-001: [python-frontend] hidden synthetic message\n")
    original_lstat = Path.lstat
    def modeled_symlink(path):
        return SimpleNamespace(st_mode=stat.S_IFLNK) if path == log else original_lstat(path)
    def deny_read(*args, **kwargs):
        raise OSError("denied synthetic read")
    for owner, name, replacement in ((Path, "lstat", modeled_symlink), (platform.os, "open", deny_read)):
        with monkeypatch.context() as scoped:
            scoped.setattr(owner, name, replacement)
            result = platform._canary_compile_diagnostic_summary(
                tmp_path, source, incomplete, "canary_compile", command, error)
        assert result["status"] == "UNAVAILABLE" and result["diagnostic"] is None
        assert result["scanned_bytes"] == 0 and result["recognized_headers"] == 0


def test_canary_compile_diagnostic_summary_skips_nonordinary_and_other_phases(tmp_path, monkeypatch):
    import subprocess

    source, command, incomplete, log, error = _make_canary_diagnostic_case(tmp_path)
    def forbidden(*args, **kwargs):
        raise AssertionError("nonordinary status must not inspect the log")
    monkeypatch.setattr(platform, "_bounded_regular_bytes", forbidden)
    cases = (("canary_run", command, error), ("canary_compile", command, TimeoutError("fixture")),
        ("canary_compile", command, subprocess.CalledProcessError(2, command)),
        ("canary_compile", command, subprocess.CalledProcessError(-1, command)),
        ("canary_compile", ["wrong-command"], error))
    for phase, argv, failure in cases:
        assert platform._canary_compile_diagnostic_summary(tmp_path, source, incomplete, phase, argv, failure) is None


def test_canary_compile_diagnostic_summary_failure_cannot_replace_original(tmp_path, monkeypatch):
    import subprocess

    _fake_platform(tmp_path, monkeypatch)
    original = platform.run
    failed = []
    def run(command, *, env, log_path, **options):
        if Path(log_path).name == "canary1-compile.log":
            assert options["timeout"] == 90 and options["native"] is True
            error = subprocess.CalledProcessError(1, command)
            failed.append(error)
            raise error
        return original(command, env=env, log_path=log_path, **options)
    def denied(*args, **kwargs):
        raise OSError("denied optional summary")
    monkeypatch.setattr(platform, "run", run)
    monkeypatch.setattr(platform, "_canary_compile_diagnostic_summary", denied)
    directory = tmp_path / "shared"
    with pytest.raises(subprocess.CalledProcessError) as caught:
        platform.run_chain("0", directory, stage_limit=1, jobs=1, timeout=90)
    assert caught.value is failed[0]
    failure = json.loads((directory / "failure.json").read_text())
    assert failure["stages"] == [] and failure["incomplete_stage"]["canary_status"] == "pending"
    assert "canary_compile_diagnostic_summary" not in failure["incomplete_stage"]
    assert not (directory / "receipt.json").exists()


def _same_image_from_every_compiler(monkeypatch):
    original_run = platform.run

    def run(command, **options):
        result = original_run(command, **options)
        if "--ir-scaffold=on" in command:
            Path(command[command.index("-o") + 1]).write_bytes(b"\x7fELF self-reproducing compiler")
        return result

    monkeypatch.setattr(platform, "run", run)


@pytest.fixture(params=[("", "posix"), (".exe", "nt")], ids=["posix-names", "windows-names"])
def stage_executable_suffix(request, monkeypatch):
    suffix, name = request.param
    # Exercise the real stage naming branch on either host without changing
    # the process-wide os.name (which would also change pathlib behavior).
    actual_os = platform.os

    class StageOS:
        def __getattr__(self, key):
            return getattr(actual_os, key)

    selected_os = StageOS()
    selected_os.name = name
    monkeypatch.setattr(platform, "os", selected_os)
    return suffix


def _compiled_stages(events):
    return [Path(event[0][event[0].index("-o") + 1]).name for event in _stage_compile_events(events)]


def test_native_stages_record_whether_they_reproduce_their_compiler(tmp_path, monkeypatch, stage_executable_suffix):
    events = _fake_platform(tmp_path, monkeypatch)
    receipt = platform.run_chain("0", tmp_path / "chain", lock_held=True)
    assert receipt["fixed_point"] and receipt["qualified"]
    assert _compiled_stages(events) == [name + stage_executable_suffix for name in ("pcc1", "pcc2", "pcc3")]
    first, second, third = receipt["stages"]
    assert "compiler_identity" not in first
    assert second["compiler_identity"]["identical"] is False
    assert second["compiler_identity"]["drift"] == "size"
    assert second["compiler_identity"]["first_difference"] == 5
    assert third["compiler_identity"] == {
        "identical": True, "drift": "none", "left_size": 23, "right_size": 23,
        "first_difference": None, "differing_pages": 0, "total_pages": 1, "page_bytes": 4096,
    }


def test_stage2_that_reproduces_pcc1_is_the_fixed_point(tmp_path, monkeypatch, stage_executable_suffix):
    events = _fake_platform(tmp_path, monkeypatch)
    _same_image_from_every_compiler(monkeypatch)
    out = tmp_path / "chain"
    receipt = platform.run_chain("0", out, lock_held=True)
    assert receipt["fixed_point"] and receipt["qualified"]
    assert [stage["stage"] for stage in receipt["stages"]] == [1, 2]
    assert receipt["stages"][1]["compiler_identity"]["identical"] is True
    assert _compiled_stages(events) == [name + stage_executable_suffix for name in ("pcc1", "pcc2")]
    assert not (out / ("pcc3" + stage_executable_suffix)).exists()
    assert not (out / "stage3.log").exists()
    assert json.loads((out / "progress.json").read_text()) == receipt["stages"]


def test_stage3_still_runs_when_required_or_for_a_stage2_only_chain(tmp_path, monkeypatch, stage_executable_suffix):
    events = _fake_platform(tmp_path, monkeypatch)
    _same_image_from_every_compiler(monkeypatch)
    short = platform.run_chain("0", tmp_path / "short", stage_limit=2, lock_held=True)
    assert [stage["stage"] for stage in short["stages"]] == [1, 2]
    assert short["fixed_point"] is False and short["qualified"] is False
    assert short["stages"][1]["compiler_identity"]["identical"] is True

    monkeypatch.setenv("PCC_BOOTSTRAP_REQUIRE_STAGE3", "1")
    del events[:]
    receipt = platform.run_chain("0", tmp_path / "required", lock_held=True)
    assert [stage["stage"] for stage in receipt["stages"]] == [1, 2, 3]
    assert receipt["fixed_point"] and receipt["qualified"]
    assert _compiled_stages(events) == [name + stage_executable_suffix for name in ("pcc1", "pcc2", "pcc3")]
    assert all("PCC_BOOTSTRAP_REQUIRE_STAGE3" not in event[1] for event in events)


def test_stage3_drift_is_described_before_it_fails(tmp_path, monkeypatch, stage_executable_suffix):
    _fake_platform(tmp_path, monkeypatch)
    original_run = platform.run

    def run(command, **options):
        result = original_run(command, **options)
        if "--ir-scaffold=on" in command:
            output = Path(command[command.index("-o") + 1])
            if output.name == "pcc3" + stage_executable_suffix:
                output.write_bytes(b"\x7fELF immutable compilex")
        return result

    monkeypatch.setattr(platform, "run", run)
    out = tmp_path / "chain"
    with pytest.raises(RuntimeError, match=r"bytes drift: .* offset 0x16, 1 of 1 pages differ"):
        platform.run_chain("0", out, lock_held=True)
    assert not (out / "receipt.json").exists()
