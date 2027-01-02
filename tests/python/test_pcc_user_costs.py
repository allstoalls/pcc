"""A cold CLI call, a repeat and a standalone program answer different questions."""

import json
from pathlib import Path

import pytest

from benchmarks import bench_pcc_user as user


def _run(tmp_path, monkeypatch, different=""):
    script = tmp_path / "case.py"
    script.write_text("print(7)\n")
    runs = []
    checked = []

    def measure(cmd, env, directory, name, timeout):
        phase = name.split("-", 1)[1]
        runs.append((phase, env["HOME"]))
        assert env["PATH"] == "/nonexistent"
        assert not any(key.startswith("PCC_DIRECT_") for key in env)
        assert ("PYTHONPATH" in env) == (phase == "pcc0_compile")
        if phase.endswith("_executable"):
            if phase.endswith("_fresh_executable"):
                assert Path(cmd[0]).name == "program"
            else:
                assert Path(cmd[0]).name == "program-0"
            assert Path(cmd[0]).read_bytes() == b"image"
        if "-o" in cmd:
            assert Path(cmd[-3]).parent == directory / "src"
            assert len(list((directory / "src").iterdir())) == 1
            exe = Path(cmd[-1])
            assert not exe.exists()
            exe.write_bytes(b"image")
        metrics = {"elapsed_ns": (9 if name.startswith("0-") else 2) * 10**6, "max_rss_bytes": 4}
        return metrics, ("7\n", "unexpected" if phase == different else "")

    monkeypatch.setattr(user, "measure", measure)
    def check(path):
        checked.append(path)
        return ["/usr/lib/libSystem.B.dylib"]

    monkeypatch.setattr(user, "check_native_linkage", check)
    report = user.scenario(script, tmp_path / "pcc1", tmp_path, tmp_path / "archive",
                           tmp_path / "output", 2, 30)
    return report, runs, checked


def test_user_costs_keep_routes_separate_and_compare_every_result(tmp_path, monkeypatch):
    report, runs, checked = _run(tmp_path, monkeypatch)
    assert len(runs) == 24 and len(checked) == 6
    assert [r for r, _ in runs[:8]] == [
        "cpython", "pcc1_script", "pcc0_compile", "pcc0_fresh_executable", "pcc0_executable",
        "pcc1_compile", "pcc1_fresh_executable", "pcc1_executable",
    ]
    assert runs[8][0] == "pcc1_script" and runs[15][0] == "cpython"
    assert len({home for _, home in runs}) == 4
    assert len(report["summary"]) == 8
    compiled = [row for row in report["rows"] if row["phase"].endswith("_compile")]
    assert len(compiled) == 6
    assert all(row["libraries"] == ["/usr/lib/libSystem.B.dylib"] for row in compiled)
    assert all(len(row["image_sha256"]) == 64 for row in compiled)
    for item in report["summary"].values():
        assert item == {"first_ms": 9, "repeat_ms": 2, "max_rss_bytes": 4}


@pytest.mark.parametrize("different", [
    "pcc1_script", "pcc0_executable", "pcc1_executable", "pcc1_fresh_executable", "pcc0_fresh_executable",
])
def test_output_mismatch_is_never_a_fast_result(tmp_path, monkeypatch, different):
    with pytest.raises(ValueError, match="different output"):
        _run(tmp_path, monkeypatch, different)


@pytest.mark.parametrize("problem", ["", "output", "rebuilt", "reused_control", "missing_load", "changed_input"])
def test_cached_pairs_use_real_repeats_and_an_independent_control(tmp_path, monkeypatch, problem):
    from scripts import pcc_optimization_trials as trials, perf_host_load

    script = tmp_path / "run.py"
    script.write_text("print(42)")
    builds = {}
    for arm in trials.ARMS:
        compiler = tmp_path / arm
        compiler.write_text("B" if arm == "trial" else "A")
        family = "trial" if arm == "trial" else "base"
        root = tmp_path / (family + ".src")
        root.mkdir(exist_ok=True)
        archive = tmp_path / (family + ".a")
        archive.write_text(family)
        builds[arm] = (compiler, root, archive)
    if problem == "reused_control":
        builds["control"] = builds["base"]
    monkeypatch.setattr(user.ab, "build_source_files", lambda root: [])
    monkeypatch.setattr("scripts.run_pcc_stage1_build._require_immutable_source", lambda *args: None)
    monkeypatch.setattr(user, "check_native_linkage", lambda path: [])
    monkeypatch.setattr(trials, "_quiet", lambda end: [0, 0, 0])
    monkeypatch.setattr(trials, "performance_lock_path", lambda root: tmp_path / "performance.lock")
    monkeypatch.setattr(perf_host_load, "sample", lambda: None)
    loads = iter([None if problem == "missing_load" else 21] + [1] * 24)
    monkeypatch.setattr(perf_host_load, "window", lambda *args: {"background_percent": next(loads)})

    programs = set()

    def measure(cmd, env, directory, name, timeout):
        programs.add(cmd[-1])
        arm = Path(env["HOME"]).name
        if arm != "reference":
            cached = Path(env["PCC_PY_RUN_CACHE_DIR"]) / "hash" / "run"
            if name == arm:
                cached.parent.mkdir(parents=True)
                cached.write_bytes(b"image")
            elif problem == "rebuilt":
                cached.write_bytes(b"new image")
            elif problem == "changed_input":
                script.write_text("print(43)")
            elif problem == "output":
                return {}, ("wrong", "")
        value = 7 if arm == "trial" else 10
        return dict(elapsed_ns=value * 1_000_000, instructions=value, max_rss_bytes=2), ("42", "")

    monkeypatch.setattr(user, "measure", measure)
    if problem:
        with pytest.raises(ValueError):
            user.compare_cached(script, builds, tmp_path / "timed", rounds=2)
        return
    report = user.compare_cached(script, builds, tmp_path / "timed", rounds=2)
    assert len(programs) == 1
    assert len(report["attempts"]) == 6  # discard one busy window
    assert report["attempts"][0]["order"] == ["control"]
    assert [item["order"] for item in report["attempts"][1:]] == [trials.order("script", i) for i in range(5)]
    assert report["summary"]["ms"]["wins"] == 5
    assert report["summary"]["ms"]["verdict"] == "gain"
    assert report["summary"]["ms"]["cpython"] == 10
    assert report["summary"]["rss"]["verdict"] == "inconclusive"


@pytest.mark.parametrize("problem", ["", "same", "script", "answer", "stderr", "library"])
def test_prebuilt_program_comparison_excludes_warmup_and_checks_inputs(tmp_path, monkeypatch, problem):
    python = tmp_path / "python"
    dep = tmp_path / "lib"
    python.write_bytes(b"python")
    dep.write_bytes(b"library")
    programs = {}
    for arm in ("pcc0", "pcc1"):
        source = tmp_path / (arm + ".py")
        image = tmp_path / arm
        source.write_text("print(7)")
        image.write_bytes(arm.encode())
        programs[arm] = (source, image)
    if problem == "same":
        programs["pcc1"] = programs["pcc0"]
    elif problem == "script":
        source.write_text("print(1)")
    calls, checked = [], []
    monkeypatch.setattr(user, "check_native_linkage", checked.append)

    def observe(cmd, env, directory, name, timeout):
        i, arm = name.split("-")
        calls.append(arm)
        assert env["PCC_PACKAGE_SITE"] == env["PYTHONPATH"] == ""
        assert cmd == ([str(python), "-I", "-B", str(programs["pcc0"][0])]
                       if arm == "cpython" else [str(programs[arm][1])])
        result = ("7", "")
        if arm == "pcc1" and i == "1":
            if problem == "library":
                dep.write_bytes(b"changed")
            elif problem == "answer":
                result = ("8", "")
            elif problem == "stderr":
                result = ("7", "warning")
        cost = int(i) or 1000
        return dict(elapsed_ns=cost * 10**6, instructions=cost, max_rss_bytes=cost), result

    monkeypatch.setattr(user, "measure", observe)
    out = tmp_path / "timed"
    if problem:
        with pytest.raises(ValueError):
            user.compare_programs(python, programs, out, dependencies=[dep], repeats=2)
        assert not (out / "report.json").exists()
        return
    report = user.compare_programs(python, programs, out, dependencies=[dep], repeats=2)
    assert checked == [p[1] for p in programs.values()]
    assert calls == ["cpython", "pcc0", "pcc1", "pcc0", "pcc1", "cpython", "pcc1", "cpython", "pcc0"]
    assert report["summary"]["pcc1"] == {"ms": 1.5, "rss": 2, "instructions": 1.5}
    assert str(dep) in report["files"]
    assert len(report["samples"]) == 2 and (out / "report.json").is_file()


@pytest.mark.parametrize("fault", [
    "", "shared_program", "shared_archive", "source", "control", "trial", "warm", "run", "input", "no-win",
])
def test_runtime_pairs_require_independent_builds_and_equal_work(tmp_path, monkeypatch, fault):
    from scripts import pcc_optimization_trials as trials, perf_host_load

    python = tmp_path / "python"
    python.write_bytes(b"reference")
    dep = tmp_path / "ext"
    dep.write_bytes(b"loaded")
    runs = {}
    for arm in trials.ARMS:
        script = tmp_path / (arm + ".py")
        program = tmp_path / arm
        archive = tmp_path / (arm + ".a")
        script.write_text("print(1)")
        program.write_text(arm)
        archive.write_text("A" if arm != "trial" else "B")
        runs[arm] = (script, program, archive)
    if fault == "source":
        runs["trial"][0].write_text("print(2)")
    if fault in ("control", "trial"):
        runs[fault][2].write_text("A" if fault == "trial" else "B")
    if fault.startswith("shared_"):
        index = 1 if fault == "shared_program" else 2
        runs["control"][index].unlink()
        runs["control"][index].hardlink_to(runs["base"][index])
    monkeypatch.setattr(user, "check_native_linkage", lambda p: [])
    monkeypatch.setattr(trials, "_quiet", lambda end: [1, 2, 0])
    monkeypatch.setattr(trials, "performance_lock_path", lambda root: tmp_path / "performance.lock")
    monkeypatch.setattr(perf_host_load, "sample", lambda: None)
    monkeypatch.setattr(perf_host_load, "window", lambda *args: {"background_percent": 1})
    calls = []

    def observe(cmd, env, directory, name, timeout):
        assert env["PATH"] == "/nonexistent"
        arm = name.split("-")[1]
        assert cmd == ([str(python), "-I", "-B", str(runs["base"][0])]
                       if arm == "reference" else [str(runs[arm][1])])
        calls.append(arm)
        if fault == "input" and len(calls) == 8:
            dep.write_bytes(b"replaced")
        value = 100 if name.startswith("warm") else (6 if arm == "trial" else 10)
        if fault == "no-win" and arm == "trial":
            value = 10
        if (fault == "warm" and name == "warm-control") or (fault == "run" and name == "1-base-0"):
            return {}, ("1", "unexpected")
        return dict(elapsed_ns=value * 1_000_000, instructions=value, max_rss_bytes=2), ("1", "")

    monkeypatch.setattr(user, "measure", observe)
    out = tmp_path / "timed"
    if fault == "no-win":
        report = user.compare_runtime(python, runs, out, dependencies=[dep], rounds=2)
        assert report["result"]["reason"] == "insufficient_possible_wins"
        assert len(calls) == 4 + 2 * 4 * 2
        assert (out / "stopped.json").exists() and not (out / "report.json").exists()
        return
    if fault:
        with pytest.raises(ValueError):
            user.compare_runtime(python, runs, out, dependencies=[dep], rounds=2)
        assert not (out / "report.json").exists()
        return
    report = user.compare_runtime(python, runs, out, dependencies=[dep], rounds=2)
    assert len(calls) == 4 + 5 * 4 * 2
    assert [a["order"] for a in report["attempts"]] == [trials.order("script", i) for i in range(5)]
    score = report["summary"]["ms"]
    assert score["base"] == score["control"] == score["cpython"] == 10
    assert score["trial"] == 6 and score["wins"] == 5 and score["verdict"] == "gain"
    assert (out / "plan.json").is_file() and (out / "report.json").is_file()


@pytest.mark.usefixtures("priced_idea")
@pytest.mark.parametrize("fault, system", [("", "linux"), *((fault, "darwin") for fault in (
    "", "image", "execution", "control", "samefile", "mutable", "new_input", "failed", "tree_limit",
))])
def test_ordinary_compile_trials_keep_work_and_inputs_identical(tmp_path, monkeypatch, fault, system):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from scripts import pcc_optimization_trials as trials, perf_host_load, run_process_tree_sample

    root = tmp_path / "toolchain"
    root.mkdir()
    source = tmp_path / "source"
    source.mkdir()
    script = source / "run.py"
    script.write_text("print(42)")
    archive = tmp_path / "runtime.a"
    archive.write_bytes(b"runtime")
    reference = tmp_path / "reference"
    reference.write_bytes(b"app")
    compilers = {arm: tmp_path / arm for arm in trials.ARMS}
    for arm, path in compilers.items():
        path.write_text("base" if arm != "trial" else "test")
    if fault == "samefile":
        compilers["control"] = compilers["base"]
    elif fault == "control":
        compilers["control"].write_text("other")
    monkeypatch.setattr(user.sys, "platform", system)
    monkeypatch.setattr(trials.platform, "platform", lambda: {"linux": "Linux-6.18", "darwin": "macOS-27"}[system])
    monkeypatch.setattr(user.linux_program, "has_counter", lambda: False)
    monkeypatch.setattr(user.ab, "TIME_BINARY", tmp_path / "timer")
    user.ab.TIME_BINARY.write_bytes(b"timer")
    monkeypatch.setattr(user.ab, "build_source_files", lambda path: [])
    monkeypatch.setattr("scripts.run_pcc_stage1_build._require_immutable_source", lambda *args: None)
    monkeypatch.setattr(trials, "try_exclusive_file_lock", lambda *args: nullcontext(True))
    monkeypatch.setattr(trials, "_quiet", lambda deadline: [1, 2, 3])
    monkeypatch.setattr(perf_host_load, "sample", lambda: None)
    monkeypatch.setattr(user, "check_native_linkage", lambda binary: [])
    cache_dirs = set()
    loads = iter([1] * 3 + [25] + [1] * 15)
    monkeypatch.setattr(perf_host_load, "window", lambda *args: {"background_percent": next(loads)})

    def sample(args):
        assert not args.performance_lock and args.max_tree_rss_bytes == 100000
        assert args.timeout == 30
        command = args.command
        assert command[:3] == ["--", "/usr/bin/env", "-i"]
        clock = command.index("-o") + 1
        index = command.index(user._timer(Path(command[clock]))[0])
        env = dict(token.split("=", 1) for token in command[3:index])
        assert env["PATH"] == "/nonexistent"
        assert env["PCC_RUNTIME_ARCHIVE"] == str(archive)
        assert env["PCC_SOURCE_ROOT"] == str(root)
        assert "PCC_WORKER_TREE_BUDGET_BYTES" not in env
        assert not any("JOBS" in key or "WORKERS" in key for key in env)
        assert env["PCC_PY_FRONTEND_IR_CACHE_DIR"] not in cache_dirs
        cache_dirs.add(env["PCC_PY_FRONTEND_IR_CACHE_DIR"])
        assert command[-3:-1] == [str(script), "-o"]
        app = Path(command[-1])
        assert not app.exists()
        app.write_bytes(b"bad" if fault == "image" else b"app")
        if fault == "new_input":
            archive.write_bytes(b"different")
        seconds = 6 if command[-4] == str(compilers["trial"]) else 10
        Path(command[clock]).write_text(
            json.dumps(dict(wall_s=seconds, user_s=4, system_s=1, cpu_s=5, max_rss_bytes=300)) if system == "linux"
            else f"real {seconds}\nuser 4\nsys 1\n300 maximum resident set size\n"
            "400 instructions retired\n500 cycles elapsed\n300 peak memory footprint\n"
        )
        return dict(status="MEMORY_LIMIT" if fault == "tree_limit" else "COMPLETE",
                    returncode=int(fault == "failed"), peak_tree_rss_bytes=600, peak_process_count=4)

    def run(command, *, env, cwd, timeout):
        assert command[-1] == "-V"
        native = command[0] != user.sys.executable
        assert not native or Path(command[0]).parent == cwd
        stdout = "bad" if native and fault == "execution" else "42"
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(run_process_tree_sample, "run", sample)
    monkeypatch.setattr(user.ab, "_run_process", run)
    script.chmod(0o444)
    if fault != "mutable":
        source.chmod(0o555)
    out = tmp_path / "results"
    try:
        with pytest.raises((ValueError, RuntimeError)) if fault else nullcontext():
            report = user.compare_compilers(
                script, compilers, root, archive, reference, out,
                factor="workers", idea="workers", arguments=("-V",), timeout=30, rss_limit=100000,
            )
    finally:
        source.chmod(0o755)
        script.chmod(0o644)
    if fault:
        assert not (out / "report.json").exists()
        return
    assert report["plan"]["case"] == "application"
    assert ("instructions" in report["plan"]["metrics"]) is (system == "darwin")
    if system == "linux":  # only there can the count be missing
        with pytest.raises(ValueError, match="objective changed"):
            trials.evaluate(dict(report["plan"], platform="macOS-27"), report["attempts"])
    assert len(cache_dirs) == 19  # warmup, a rejected busy arm, five triples
    result = trials.audit(report)
    assert result["selected"] == "trial"
    assert result["excluded"] == 1
    assert result["metrics"]["elapsed_s"]["wins"] == 5
    assert all(row["tree_rss_bytes"] == 600 for attempt in report["attempts"]
               for row in attempt["rows"].values())
    assert result["metrics"]["tree_rss_bytes"]["base"] == 600
    # The largest individual process did not grow, but running more workers
    # at once grew the total peak on every clean pair.
    plan, attempts = report["plan"], report["attempts"]
    for attempt in attempts:
        if "trial" in attempt["rows"]:
            attempt["rows"]["trial"]["tree_rss_bytes"] = 700
    result = trials.evaluate(plan, attempts)
    assert result["selected"] == "base" and result["regressions"] == ["tree_rss_bytes"]

    # A noisy attempt is still checked for valid measurements and outputs.
    rejected = attempts[0]["rows"]["control"]
    del rejected["tree_rss_bytes"]
    with pytest.raises(ValueError, match="process-tree peak"):
        trials.evaluate(plan, attempts)
    for peak in (0, True, 600.0, 100001):
        rejected["tree_rss_bytes"] = peak
        with pytest.raises(ValueError, match="process-tree peak"):
            trials.evaluate(plan, attempts)
    rejected["tree_rss_bytes"] = 600
    rejected["answer"] = "0" * 64
    with pytest.raises(ValueError, match="application output differs"):
        trials.evaluate(plan, attempts)
    del rejected["answer"]
    with pytest.raises(ValueError, match="invalid application answer"):
        trials.evaluate(plan, attempts)
