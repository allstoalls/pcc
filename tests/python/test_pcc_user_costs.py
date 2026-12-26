"""A cold CLI call, a repeat and a standalone program answer different questions."""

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
