"""Offline controls for the M1–M7 self-build comparison. No bootstrap here."""
import json
import shutil
import tarfile
from types import SimpleNamespace

import pytest

from scripts import bootstrap
from scripts.research import measure_bootstrap_pair as pair
from tests.python.test_compare_stage1_modules import records


@pytest.fixture
def run(tmp_path, monkeypatch):
    out = tmp_path / "pair-1"
    (out / "images").mkdir(parents=True)
    (out / "profile").mkdir()
    guard = dict(schema="pcc.process_tree_sample.v1", status="COMPLETE", returncode=0,
                 peak_tree_rss_bytes=30000, max_tree_rss_bytes=pair.CAP)
    pair._write(out / "result.json", guard)
    monkeypatch.setenv("PCC_HOST_INDEXED_PROCESS_SPLIT", "1")
    monkeypatch.setenv("PCC_BOOTSTRAP_PY_FRONTEND_JOBS", "10")
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    settings = pair.environment(tmp_path, out)
    assert "PCC_HOST_INDEXED_PROCESS_SPLIT" not in settings
    assert "PYTHONDONTWRITEBYTECODE" not in settings
    assert settings["PYTHONPYCACHEPREFIX"] == str(out / "bytecode")
    options = bootstrap.Options(settings)
    assert options.keep_process_samples
    for i in (1, 2):
        folder = out / "images" / f"stage{i}.compile-process"
        folder.mkdir()
        image = out / "images" / f"pcc{i}"
        image.write_bytes(b"same image")
        profile = out / "profile" / f"stage{i}.json"
        source = tmp_path / "source"
        owner = ["uv", "run", "python", "-m", "pcc"] if i == 1 else [
            "python", "run_pcc_native_deferred.py", "--", str(out / "images" / "pcc1")]
        command = [*owner, "--profile-json", str(profile), "--backend", "self",
                   str(source / "pcc" / "__main__.py"), "-o", str(image)]
        pair._write(folder / "result.json", dict(guard, command=command, cwd=str(source),
                                                environment=bootstrap.stage_environment(i, options)))
        (folder / "target.stderr").write_text("".join(records()))
        pair._write(profile, dict(schema="pcc.profile.v1", metadata=dict(backend="self", output_path=str(image)),
                                  counters=dict(multi_frontend_jobs=6, multi_frontend_action_cache_hits=0,
                                                multi_files=1)))
        bootstrap.write_stage_result_json(
            i, image, options, compile_elapsed_ms=1000 - i, barrier_elapsed_ms=10 * i,
            stage_elapsed_ms=1000 + 9 * i, returncode=0, barrier_returncode=0, cpu_split=(10 * i, 1.2),
        )
    return out


def test_complete_pair_includes_barrier_and_distinguishes_cpu_time(run):
    report = pair.summarize(run)
    assert report["wall_delta_ms"] == 9
    assert report["cpu_delta_ms"] == 10000
    assert report["stage1"]["compile_ms"] > report["stage2"]["compile_ms"]
    assert report["workers"]["matching_ir_counts"] == 1


def _seal_runs(run, observations):
    root = run.parent
    (root / "source").mkdir()
    (root / "source/input.py").write_text("pass")
    (root / "runtime").mkdir()
    for suffix in ("", ".provenance.json", ".capi_syms"):
        (root / "runtime" / (pair.RUNTIME + suffix)).write_bytes(b"runtime")
    inputs = dict(revision="a" * 40, **pair._inputs(root))
    pair._write(root / "inputs.json", inputs)
    for sample in range(2, len(observations) + 1):
        copy = root / f"pair-{sample}"
        shutil.copytree(run, copy)
        for path in copy.rglob("*.json"):
            path.write_text(path.read_text().replace("pair-1", copy.name))
    for number, (delta, busy, peak) in enumerate(observations, 1):
        folder = root / f"pair-{number}"
        load = pair.perf_host_load.HostLoad()
        load.cores = 10
        for label in ("before", "pair", "stage1", "stage2"):
            active = 3 if label == "stage2" and busy else 1
            window = dict(seconds=3, busy_cores=active, benchmark_cores=0, background_percent=10 * active)
            load.windows.append(dict(window, case=label))
            if label.startswith("stage"):
                path = folder / "profile" / (label + ".result.json")
                result = json.loads(path.read_text())
                if label == "stage2":
                    result["wall_ms"] = 1009 + delta
                    result["compile_wall_ms"] = result["wall_ms"] - result["publish_barrier_ms"]
                path.write_text(json.dumps(dict(result, host_load=window)))
        guard = folder / "images/stage2.compile-process/result.json"
        guard.write_text(json.dumps(dict(json.loads(guard.read_text()), peak_tree_rss_bytes=peak)))
        evidence = pair._load_record([1, 2, 3], load)
        pair._write(folder / "load.json", evidence)
        pair._write(folder / "pair.json", dict(pair.summarize(folder), inputs=inputs, load=evidence))


def test_review_rechecks_every_run_without_bootstrapping(run, monkeypatch, capsys):
    _seal_runs(run, [(9, False, 29999), (-900, True, 29999),
                     (-19, False, 30001), (0, False, 30000)])
    monkeypatch.setattr(pair, "measure", lambda *_: pytest.fail("review launched a compiler"))
    monkeypatch.setattr(pair.sys, "argv", ["pair", str(run.parent), "--review"])
    pair.main()
    checked = json.loads(capsys.readouterr().out)
    assert [r["eligible"] for r in checked["samples"]] == [True, False, True, True]
    assert checked["median_delta_ms"] == 0
    assert checked["eligible"] == checked["within_500s"] == 3
    assert checked["not_slower"] == checked["peak_not_higher"] == 2
    assert checked["all_three"] == 1
    assert checked == pair.review(run.parent)


def test_review_has_no_median_when_all_observations_are_busy(run):
    _seal_runs(run, [(-900, True, 20000)])
    checked = pair.review(run.parent)
    assert checked["eligible"] == checked["not_slower"] == checked["all_three"] == 0
    assert checked["median_delta_ms"] is None


@pytest.mark.parametrize("fault", ["source", "incomplete", "load", "elapsed", "clock", "image"])
def test_review_rejects_changed_inputs_and_evidence(run, fault):
    _seal_runs(run, [(0, False, 30000)])
    if fault == "source":
        (run.parent / "source/input.py").write_text("other")
    elif fault == "incomplete":
        (run.parent / "pair-2").mkdir()
    elif fault == "image":
        (run / "images/pcc1").write_bytes(b"changed")
    else:
        path = run / ("pair.json" if fault == "elapsed" else "load.json")
        result = json.loads(path.read_text())
        if fault == "load":
            result["timing_eligible"] = False
        elif fault == "clock":
            result["windows"][1]["seconds"] = 0.2
        else:
            result["wall_delta_ms"] -= 1
        path.write_text(json.dumps(result))
    with pytest.raises(ValueError):
        pair.review(run.parent)


def test_a_busy_preflight_only_permits_diagnostics(monkeypatch, capsys):
    def expired(deadline):
        raise TimeoutError("no quiet window before deadline")

    monkeypatch.setattr(pair.pcc_optimization_trials, "_quiet", expired)
    preflight = pair._admit_observation()
    assert preflight == [] and "diagnostic evidence only" in capsys.readouterr().err
    load = pair.perf_host_load.HostLoad()
    load.windows = [dict(case="before", background_percent=6), dict(case="pair", background_percent=13)]
    observation = pair._load_record(preflight, load)
    assert not observation["timing_eligible"] and observation["status"] == "no_quiet_preflight"
    assert pair._load_record([4, 5, 6], load)["timing_eligible"]
    load.windows[0]["background_percent"] = 15
    assert not pair._load_record([4, 5, 6], load)["timing_eligible"]
    load.windows[0]["background_percent"] = 8
    for value in (None, 21):
        load.windows[1]["background_percent"] = value
        assert not pair._load_record([4, 5, 6], load)["timing_eligible"]


@pytest.mark.parametrize("stage", [1, 2])
@pytest.mark.parametrize("value,seconds,status", [
    (20, 1.02, "ok"), (21, 1.02, "busy"), (None, 1.02, "unknown"),
    (-1, 1.02, "unknown"), (10, .1, "unknown"),
])
def test_the_pair_average_cannot_hide_stage_load(run, stage, value, seconds, status):
    for i in (1, 2):
        path = run / f"profile/stage{i}.result.json"
        result = json.loads(path.read_text())
        if i != stage:
            result["host_load"] = dict(seconds=1.02, background_percent=8)
        elif value is not None:
            result["host_load"] = dict(seconds=seconds, background_percent=value)
        path.write_text(json.dumps(result))
    load = pair.perf_host_load.HostLoad()
    load.windows = [dict(case="before", background_percent=6), dict(case="pair", background_percent=14)]
    pair._include_stage_loads(run, load)
    record = pair._load_record([4, 5, 6], load)
    assert [r["case"] for r in record["windows"]] == ["before", "pair", "stage1", "stage2"]
    assert record["status"] == status
    assert record["timing_eligible"] == (status == "ok")


@pytest.mark.parametrize("bad", ["policy", "owner", "load", "barrier", "image", "cache", "count", "fallback"])
def test_reject_drift_before_reporting(run, bad):
    folder = run / "images/stage2.compile-process"
    path = folder / "result.json"
    if bad == "image":
        (run / "images/pcc2").write_bytes(b"different")
    elif bad == "barrier":
        path = run / "profile/stage2.result.json"
    elif bad == "cache":
        path = run / "profile/stage2.json"
    elif bad in ("count", "fallback"):
        log = folder / "target.stderr"
        old, new = ("blocks=10", "blocks=20") if bad == "count" else ("fallback_records=0", "fallback_records=1")
        log.write_text(log.read_text().replace(old, new))
    data = json.loads(path.read_bytes())
    if bad == "owner":
        data["command"][3] = "python"
    elif bad == "load":
        data["max_tree_rss_bytes"] *= 2
    elif bad == "policy":
        data["environment"]["PCC_SELF_BACKEND_JOBS"] = "4"
    elif bad == "cache":
        data["counters"]["multi_frontend_action_cache_hits"] = 1
    elif bad == "barrier":
        data["publish_barrier_returncode"] = 1
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        pair.summarize(run)


def test_snapshot_matches_the_revision_and_runtime_on_reuse(tmp_path, monkeypatch):
    directory = tmp_path / "work"
    archive = tmp_path / "lib.a"
    for suffix in ("", ".provenance.json", ".capi_syms"):
        (tmp_path / ("lib.a" + suffix)).write_bytes(b"test")
    monkeypatch.setattr(pair.build_runtime_archive, "current_archive", lambda: str(archive))

    def git(command, **kw):
        if command[1] == "rev-parse":
            return SimpleNamespace(stdout="a" * 40)
        if command[1] == "archive":
            with tarfile.open(fileobj=kw["stdout"], mode="w") as stream:
                stream.add(archive, arcname="pcc/__init__.py")
        else:
            assert command[1] == "diff"

    monkeypatch.setattr(pair.subprocess, "run", git)
    snapshot = pair.freeze(directory)
    assert snapshot["source_files"] == 1
    assert pair.freeze(directory) == snapshot
    (directory / "source/pcc/__init__.py").write_text("different")
    with pytest.raises(ValueError, match="inputs changed"):
        pair.freeze(directory)


def _smaller_host(run, cap):
    """Rewrite a sealed observation as one taken under a smaller tree cap."""
    pair._write(run / "limits.json", dict(tree_cap_bytes=cap, reserve_bytes=1 << 30))
    for path in (run / "result.json", *(run / "images").glob("stage*.compile-process/result.json")):
        row = json.loads(path.read_text())
        row["max_tree_rss_bytes"] = cap
        if "environment" in row:
            row["environment"]["PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES"] = str(cap)
        path.write_text(json.dumps(row))


def test_a_smaller_host_records_its_memory_limits(run):
    assert "limits" not in pair.summarize(run)
    cap = 4 << 30
    assert pair.environment(run.parent, run, cap)["PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES"] == str(cap)
    _smaller_host(run, cap)
    assert pair.summarize(run)["limits"] == dict(tree_cap_bytes=cap, reserve_bytes=1 << 30)
    # The recorded cap has to be the one the guards enforced.
    (run / "limits.json").write_text(json.dumps(dict(tree_cap_bytes=cap // 2, reserve_bytes=1 << 30)))
    with pytest.raises(ValueError, match="incomplete guard"):
        pair.summarize(run)
    (run / "limits.json").write_text(json.dumps(pair.DEFAULT_LIMITS))
    with pytest.raises(ValueError, match="invalid memory limits"):
        pair.summarize(run)


def test_review_keeps_observations_under_different_caps_apart(run):
    _seal_runs(run, [(0, False, 30000), (0, False, 30000)])
    other = run.parent / "pair-2"
    _smaller_host(other, 4 << 30)
    report = json.loads((other / "pair.json").read_text())
    (other / "pair.json").write_text(json.dumps(dict(
        pair.summarize(other), inputs=report["inputs"], load=report["load"])))
    with pytest.raises(ValueError, match="memory limits differ"):
        pair.review(run.parent)
    _smaller_host(run, 4 << 30)
    (run / "pair.json").write_text(json.dumps(dict(
        pair.summarize(run), inputs=report["inputs"], load=report["load"])))
    checked = pair.review(run.parent)
    assert checked["identity"]["limits"]["tree_cap_bytes"] == 4 << 30 and checked["eligible"] == 2


def test_limits_above_the_defaults_are_refused(tmp_path):
    with pytest.raises(ValueError, match="above the defaults"):
        pair.measure(tmp_path / "outside", 1, cap=pair.CAP + 1, reserve=pair.RESERVE)
    with pytest.raises(ValueError, match="above the defaults"):
        pair.measure(tmp_path / "outside", 1, cap=pair.CAP, reserve=pair.RESERVE * 2)


def test_a_host_gets_its_limits_from_the_memory_installed():
    gib = 1 << 30
    assert pair.host_limits(96 * gib) == pair.host_limits(40 * gib) == pair.DEFAULT_LIMITS
    assert pair.host_limits(32 * gib) == dict(tree_cap_bytes=8 * gib, reserve_bytes=2 * gib)
    assert pair.host_limits(16 * gib) == dict(tree_cap_bytes=4 * gib, reserve_bytes=gib)


def test_a_small_host_measures_under_its_own_limits_without_options(tmp_path, monkeypatch):
    """A 16 GiB host never has the 20 GiB the defaults ask the preflight for."""
    gib = 1 << 30
    launched = []

    def launch(command, **kw):
        launched.append((command, kw["env"]))
        return SimpleNamespace(returncode=0, check_returncode=lambda: None)

    small = pair.host_limits(16 * gib)
    monkeypatch.setattr(pair, "host_limits", lambda: dict(small))
    monkeypatch.setattr(pair.build_runtime_archive, "host_shortage", lambda: "")
    monkeypatch.setattr(pair, "freeze", lambda directory: dict(revision="a" * 40))
    monkeypatch.setattr(pair, "_admit_observation", lambda: [])
    monkeypatch.setattr(pair, "_inputs", lambda directory: {})
    monkeypatch.setattr(pair, "summarize", lambda run: dict(limits=pair.limits(run)))
    monkeypatch.setattr(pair, "performance_lock_path", lambda root: tmp_path / "lock")
    monkeypatch.setattr(pair.subprocess, "run", launch)
    monkeypatch.setattr(pair.sys, "platform", "darwin")
    directory = tmp_path / "work"
    directory.mkdir()
    report = pair.measure(directory, 1)
    (command, env), = launched
    assert command[command.index("--max-tree-rss-bytes") + 1] == str(4 * gib)
    assert command[command.index("--darwin-preflight-reserve-bytes") + 1] == str(gib)
    assert env["PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES"] == str(4 * gib)
    assert report["limits"] == pair.limits(directory / "pair-1") == dict(
        tree_cap_bytes=4 * gib, reserve_bytes=gib)
    # A large host keeps the defaults and writes no record of them.
    monkeypatch.setattr(pair, "host_limits", lambda: dict(pair.DEFAULT_LIMITS))
    pair.measure(directory, 2)
    assert not (directory / "pair-2/limits.json").exists()
    assert launched[1][0][launched[1][0].index("--max-tree-rss-bytes") + 1] == str(pair.CAP)
