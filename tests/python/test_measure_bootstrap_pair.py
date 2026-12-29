"""Offline controls for the M1–M7 self-build comparison. No bootstrap here."""
import json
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
