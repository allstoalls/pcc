"""Run the ordinary, unsplit host and deferred native self builds in one cold chain.

Use only with bootstrap approval, from the coordinating checkout. The two
compilers get the same input, self backend, runtime and worker envelope.
The driver measures one observation, never a performance verdict.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from scripts import build_runtime_archive, perf_host_load, pcc_optimization_trials
from scripts.file_lock import exclusive_file_lock, performance_lock_path
from scripts.pcc_optimization_opportunities import duration, require
from scripts.pcc_optimization_trials import sha
from scripts.research.compare_bootstrap_workers import compare
from scripts.run_process_tree_sample import ProcessTreeSampleError, host_sized_memory_limits


FILES = ("pcc", "scripts", "utils", ".python-version", "run.py", "pyproject.toml", "uv.lock", "hatch_build.py")
RUNTIME = "libpy_runtime_pcc_py.a"
CAP = 12 << 30
RESERVE = 8 << 30
DEFAULT_LIMITS = dict(tree_cap_bytes=CAP, reserve_bytes=RESERVE)


def _write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def _inputs(directory):
    source = directory / "source"
    files = {p.relative_to(source).as_posix(): sha(p) for p in sorted(source.rglob("*")) if p.is_file()}
    return dict(source_files=len(files), source_sha256=pcc_optimization_trials.digest(files),
                runtime={suffix: sha(directory / "runtime" / (RUNTIME + suffix))
                         for suffix in ("", ".capi_syms", ".provenance.json")})


def freeze(directory):
    """One archive per revision. Later measurements reuse the identical source path."""
    def git(*args, **kwargs):
        return subprocess.run(["git", *args], cwd=ROOT, check=True, timeout=90, **kwargs)

    revision = git("rev-parse", "HEAD", capture_output=True, text=True).stdout.strip()
    git("diff", "--exit-code", "--quiet", revision, "--", *FILES)
    if not directory.exists():
        archive = build_runtime_archive.current_archive()
        require(archive and Path(archive).is_file(), "build the matching runtime archive first")
        directory.mkdir(parents=True)
        (directory / "runtime").mkdir()
        for suffix in ("", ".capi_syms", ".provenance.json"):
            shutil.copyfile(archive + suffix, directory / "runtime" / (RUNTIME + suffix))
        with tempfile.TemporaryFile() as stream:
            git("archive", "--format=tar", revision, "--", *FILES, stdout=stream)
            stream.seek(0)
            with tarfile.open(fileobj=stream) as source:
                source.extractall(directory / "source", filter="data")
        _write(directory / "inputs.json", dict(revision=revision, **_inputs(directory)))
    expected = json.loads((directory / "inputs.json").read_bytes())
    require(expected == dict(revision=revision, **_inputs(directory)), "frozen inputs changed")
    return expected


def host_limits(physical=None):
    """The limits this host can offer, which are the defaults on a large one."""
    cap, reserve = host_sized_memory_limits(CAP, RESERVE, physical)
    return dict(tree_cap_bytes=cap, reserve_bytes=reserve)


def limits(run):
    """The memory limits of one observation. A run without the record used the defaults.

    The cap also bounds how many workers each stage admits, so a time measured
    under one cap says nothing about another.
    """
    path = run / "limits.json"
    if not path.is_file():
        return dict(DEFAULT_LIMITS)
    row = json.loads(path.read_bytes())
    require(isinstance(row, dict) and row.keys() == DEFAULT_LIMITS.keys()
            and all(type(v) is int and v > 0 for v in row.values()) and row != DEFAULT_LIMITS,
            f"invalid memory limits at {run}")
    return row


def environment(directory, run, cap=CAP):
    # Do not inherit experimental compiler controls or a host compiler override.
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("PCC_", "PYTHON", "UV_"))}
    runtime = str(directory / "runtime" / RUNTIME)
    env.update(
        PYTHONPATH=str(directory / "source"), PYTHONPYCACHEPREFIX=str(run / "bytecode"),
        PYTHONUNBUFFERED="1", PYTHONNOUSERSITE="1", UV_NO_SYNC="1", UV_PROJECT_ENVIRONMENT=sys.prefix,
        PCC_BOOTSTRAP_EXTERNAL_MEMORY_GUARD="1", PCC_BOOTSTRAP_MEASURE_COMPILE_WINDOW="1",
        PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES=str(cap), PCC_BOOTSTRAP_STAGE_TIMEOUT="1800",
        PCC_BOOTSTRAP_KEEP_PROCESS_SAMPLES="1",
        PCC_BOOTSTRAP_PROFILE_DIR=str(run / "profile"), PCC_BOOTSTRAP_PYTHON_IR_PASSES="off",
        PCC_BOOTSTRAP_STAGE1_PY_FRONTEND_JOBS="6", PCC_BOOTSTRAP_PY_FRONTEND_JOBS="6",
        PCC_BOOTSTRAP_SELF_BACKEND_JOBS="6", PCC_BOOTSTRAP_MACHO_LINK_JOBS="8",
        PCC_BOOTSTRAP_STAGE1_WORKER_TRACEBACK="1", PCC_DEBUG_WORKER_RERAISE="1",
        PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=runtime, PCC_THREADED_RUNTIME_ARCHIVE=runtime,
        PCC_RUNTIME_CC="pcc", PCC_RUNTIME_HIGH="py", PCC_THREADS="1", PCC_REFCOUNT_KIND="atomic",
        PCC_SELF_LINK="pcc", PCC_SELF_OBJ="pcc", PCC_IR_TO_OBJ_EMITTER="pcc",
        PCC_PY_FRONTEND_IR_CACHE="0", PCC_SELF_BACKEND_OBJECT_CACHE="0",
        PCC_MODULE_OBJECT_CACHE_DIR="off", PCC_LIBRARY_LINK_CACHE_DIR="off",
        PCC_PY_FRONTEND_WORKER_TIMING="1", PCC_STAGE2_BACKEND_PHASE_TIMING="1",
        PCC_STAGE2_LINK_PHASE_TIMING="1",
    )
    return env


def _guard(folder, cap=CAP):
    row = json.loads((folder / "result.json").read_bytes())
    require(row["schema"] == "pcc.process_tree_sample.v1"
            and row["status"] == "COMPLETE" and row["returncode"] == 0
            and not row.get("terminal_processes") and not row.get("post_exit_cleanup_pids")
            and 0 < row["peak_tree_rss_bytes"] <= row["max_tree_rss_bytes"] == cap,
            f"incomplete guard at {folder}")
    return row


def _stage(run, number):
    name = f"stage{number}"
    folder = run / "images" / (name + ".compile-process")
    guard = _guard(folder, limits(run)["tree_cap_bytes"])
    env = guard["environment"]
    require(all(env.get(key) == value for key, value in {
        "PCC_PY_FRONTEND_JOBS": "6", "PCC_SELF_BACKEND_JOBS": "6", "PCC_MACHO_LINK_JOBS": "8",
        "PCC_PYTHON_IR_PASSES": "off", "PCC_PY_FRONTEND_IR_CACHE": "0", "PCC_SELF_BACKEND_OBJECT_CACHE": "0",
        "PCC_DIRECT_INDEXED_KERNEL_CAPTURE": "1", "PCC_DIRECT_INDEXED_KERNEL_EMIT": "1",
        "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK": "1",
        "PCC_RUNTIME_ARCHIVE": str(run.parent / "runtime" / RUNTIME),
    }.items()), f"changed {name} compilation policy")
    command = guard["command"]
    compiler = str(run / "images" / "pcc1")
    owner = ["-m", "pcc"] if number == 1 else ["--", compiler]
    source = run.parent / "source"
    path = run / "images" / f"pcc{number}"
    invocation = [*owner, "--profile-json", str(run / "profile" / (name + ".json")),
                  "--backend", "self", str(source / "pcc" / "__main__.py"), "-o", str(path)]
    require(command[-len(invocation):] == invocation and guard["cwd"] == str(source),
            f"wrong {name} compiler or input")
    result = json.loads((run / "profile" / (name + ".result.json")).read_bytes())
    data = json.loads((run / "profile" / (name + ".json")).read_bytes())
    require(result["schema"] == "pcc.bootstrap_stage_result.v1" and result["stage"] == number
            and result["backend"] == data["metadata"]["backend"] == "self"
            and result["output"] == data["metadata"]["output_path"] == str(path)
            and result["returncode"] == result["publish_barrier_returncode"] == 0
            and data["schema"] == "pcc.profile.v1", f"wrong or failed {name}")
    wall, compile_time, barrier = [duration(result, key) for key in
                                   ("wall_ms", "compile_wall_ms", "publish_barrier_ms")]
    require(wall == compile_time + barrier and compile_time and barrier, "inconsistent stage timing")
    counters = data["counters"]
    require(duration(counters, "multi_frontend_jobs") == 6
            and duration(counters, "multi_frontend_action_cache_hits") == 0, "wrong worker or cache policy")
    return dict(wall_ms=wall, compile_ms=compile_time, checks_ms=barrier,
                compile_cpu_ms=duration(result, "compile_user_ms") + duration(result, "compile_sys_ms"),
                compile_tree_rss_bytes=guard["peak_tree_rss_bytes"], image_sha256=sha(path),
                guard_sha256=sha(folder / "result.json"), profile_sha256=sha(run / "profile" / (name + ".json")),
                modules=duration(counters, "multi_files"))


def summarize(run):
    chosen = limits(run)
    guard = _guard(run, chosen["tree_cap_bytes"])
    first, second = [_stage(run, n) for n in (1, 2)]
    require(first["image_sha256"] == second["image_sha256"], "compiler images differ")
    require(first["modules"] == second["modules"] > 0, "module inventories differ")
    workers = compare(*(run / "images" / f"stage{n}.compile-process" / "target.stderr"
                        for n in (1, 2)), first["modules"], width=6)
    require(workers["matching_ir_counts"] == first["modules"]
            and workers["counters"]["fallback_records"]["stage1"] == 0, "worker counter drift or fallback")
    report = dict(schema="pcc.self_compile_pair.v1", scope="single observation including execution checks",
                  stage1=first, stage2=second, workers=workers, pair_peak_rss_bytes=guard["peak_tree_rss_bytes"],
                  wall_delta_ms=second["wall_ms"] - first["wall_ms"],
                  cpu_delta_ms=second["compile_cpu_ms"] - first["compile_cpu_ms"])
    if chosen != DEFAULT_LIMITS:
        report["limits"] = chosen
    return report


def _admit_observation():
    """A busy host can produce a compiler and diagnostics, never a timing win."""
    try:
        return pcc_optimization_trials._quiet(time.monotonic() + 180)
    except TimeoutError:
        print("no quiet window in 180 s, collecting diagnostic evidence only", file=sys.stderr, flush=True)
        return []


def _load_record(preflight, load):
    record = dict(preflight=preflight, **load.report())
    quiet = len(preflight) == 3 and all(0 <= value < 15 for value in preflight)
    if not quiet:
        record["status"] = "no_quiet_preflight"
    record["timing_eligible"] = (quiet and record["status"] == "ok"
                                 and record["windows"][0]["background_percent"] < 15)
    return record


def _include_stage_loads(run, load):
    """Keep the pair window and veto an unobserved or busy individual stage."""
    for stage in (1, 2):
        label = f"stage{stage}"
        path = run / "profile" / (label + ".result.json")
        result = json.loads(path.read_bytes()) if path.is_file() else {}
        row = result.get("host_load") or {}
        percent = row.get("background_percent")
        seconds = row.get("seconds")
        elapsed = result.get("wall_ms")
        # The two samples surround the measured clocks. Allow for ms rounding.
        if not (result.get("stage") == stage and type(elapsed) is int and elapsed > 0
                and type(seconds) in (int, float) and seconds * 1000 >= elapsed - 1
                and type(percent) in (int, float) and 0 <= percent <= 100):
            row = dict(background_percent=None)
        load.windows.append(dict(row, case=label))


def _review_load(run, total_ms):
    """Derive eligibility again from the recorded pair and per-stage clocks."""
    record = json.loads((run / "load.json").read_bytes())
    windows = record["windows"]
    require([w["case"] for w in windows] == ["before", "pair", "stage1", "stage2"],
            "expected the preflight, pair and both stage windows")
    load = perf_host_load.HostLoad()
    load.cores = record["logical_cpus"]
    require(type(load.cores) is int and load.cores > 0, "invalid CPU count")
    load.windows = windows[:2]
    _include_stage_loads(run, load)
    for w in load.windows:
        value = w.get("background_percent")
        if value is None:
            continue
        seconds = w["seconds"]
        busy, own = w["busy_cores"], w["benchmark_cores"]
        require(all(type(v) in (float, int) and math.isfinite(v) for v in (seconds, busy, own, value))
                and seconds >= 0.1 and 0 <= busy <= load.cores and own >= 0
                and math.isclose(value, max(0, busy - own) * 100 / load.cores)
                and (w["case"] != "pair" or seconds * 1000 >= total_ms - 2),
                "invalid background CPU reading or uncovered pair")
    preflight = record["preflight"]
    require(isinstance(preflight, list) and all(
        type(v) in (float, int) and 0 <= v <= 100 for v in preflight
    ), "invalid quiet readings")
    checked = _load_record(preflight, load)
    require(record == checked, "load evidence differs from the stage clocks")
    return checked


def review(directory):
    """Read every numbered run, including busy attempts, without executing it."""
    directory = directory.resolve(strict=True)
    inputs = json.loads((directory / "inputs.json").read_bytes())
    require(inputs == dict(revision=inputs["revision"], **_inputs(directory)), "frozen inputs changed")
    runs = sorted((p for p in directory.glob("pair-*") if p.name[5:].isdecimal()),
                  key=lambda p: int(p.name[5:]))
    require(runs, "no numbered bootstrap runs")
    identity = None
    rows = []
    for run in runs:
        number = int(run.name[5:])
        require(number > 0 and run.name == f"pair-{number}" and not run.is_symlink()
                and (run / "pair.json").is_file(), f"incomplete or indirect observation {run.name}")
        result = summarize(run)
        a, b = result["stage1"], result["stage2"]
        workers = result["workers"]
        load = _review_load(run, a["wall_ms"] + b["wall_ms"])
        original = json.loads((run / "pair.json").read_bytes())
        require(original == dict(result, inputs=inputs, load=load), f"observation changed at {run.name}")
        stages = [workers["stage1"], workers["stage2"]]
        current = dict(image=a["image_sha256"], modules=a["modules"], target=stages[0]["target"],
                       routes=[s["routes"] for s in stages], logical_cpus=load["logical_cpus"])
        if "limits" in result:
            current["limits"] = result["limits"]
        if identity is None:
            identity = current
        require(identity == current,
                "compiler, module count, route, machine or memory limits differ between runs")
        retried = any(s.get("worker_window", {}).get("attempts", {}).get("cancel") for s in stages)
        rows.append(dict(sample=number, pair_sha256=sha(run / "pair.json"),
                         load_status=load["status"], max_background_percent=load["max_background_percent"],
                         retried=retried, eligible=load["timing_eligible"] and not retried,
                         stage1_ms=a["wall_ms"], stage2_ms=b["wall_ms"], delta_ms=result["wall_delta_ms"],
                         cpu_delta_ms=result["cpu_delta_ms"], stage1_peak_bytes=a["compile_tree_rss_bytes"],
                         stage2_peak_bytes=b["compile_tree_rss_bytes"]))
    valid = [r for r in rows if r["eligible"]]
    checks = [(r["delta_ms"] <= 0, max(r["stage1_ms"], r["stage2_ms"]) <= 500000,
               r["stage2_peak_bytes"] <= r["stage1_peak_bytes"]) for r in valid]
    return dict(schema="pcc.self_compile_review.v1", inputs=inputs, identity=identity, samples=rows,
                eligible=len(valid), not_slower=sum(c[0] for c in checks),
                within_500s=sum(c[1] for c in checks), peak_not_higher=sum(c[2] for c in checks),
                all_three=sum(all(c) for c in checks),
                median_delta_ms=median(r["delta_ms"] for r in valid) if valid else None)


def measure(directory, sample, cap=None, reserve=None):
    """Measure under the host's own limits unless the caller names smaller ones."""
    directory = directory.resolve()
    require(not directory.is_relative_to(ROOT) and sample > 0, "use an external directory and positive sample")
    if cap is None or reserve is None:
        sized = host_limits()
        cap = sized["tree_cap_bytes"] if cap is None else cap
        reserve = sized["reserve_bytes"] if reserve is None else reserve
    chosen = dict(tree_cap_bytes=cap, reserve_bytes=reserve)
    require(type(cap) is int and type(reserve) is int and 0 < reserve <= RESERVE and 0 < cap <= CAP,
            "memory limits above the defaults are not allowed")
    shortage = build_runtime_archive.host_shortage()
    require(not shortage, shortage)
    with exclusive_file_lock(performance_lock_path(ROOT), blocking=False):
        inputs = freeze(directory)
        run = directory / f"pair-{sample}"
        run.mkdir()
        if chosen != DEFAULT_LIMITS:
            _write(run / "limits.json", chosen)
        source = directory / "source"
        command = [sys.executable, str(ROOT / "scripts/run_process_tree_sample.py"),
                   "--no-performance-lock", "--cwd", str(source), "--timeout", "3600",
                   "--max-tree-rss-bytes", str(cap), "--result", str(run / "result.json"),
                   "--samples", str(run / "samples.tsv"), "--stdout", str(run / "stdout"),
                   "--stderr", str(run / "stderr")]
        if sys.platform == "darwin":
            command.extend(["--darwin-preflight-reserve-bytes", str(reserve)])
        command.extend(["--", sys.executable, "-B", str(source / "scripts/bootstrap.py"),
                        "--stage", "2", "--backend", "self", "--out-dir", str(run / "images")])
        preflight = _admit_observation()
        load = perf_host_load.HostLoad()
        load.start()
        before = perf_host_load.sample()
        process = subprocess.run(command, cwd=ROOT, env=environment(directory, run, cap))
        load.record(before, "pair")
        if process.returncode == 0:
            _include_stage_loads(run, load)
        observations = _load_record(preflight, load)
        if process.returncode:
            observations["timing_eligible"] = False
        _write(run / "load.json", observations)
        process.check_returncode()
        require(_inputs(directory) == {k: v for k, v in inputs.items() if k != "revision"},
                "input drift during measurement")
        report = dict(summarize(run), inputs=inputs, load=observations)
        _write(run / "pair.json", report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sample", type=int, default=1)
    mode.add_argument("--review", action="store_true", help="audit all numbered observations offline")
    parser.add_argument("--tree-cap-gib", type=float,
                        help="cap of the process tree, which also bounds worker admission. Default: "
                             "12, or a quarter of the memory of a host with less than 40 GiB")
    parser.add_argument("--reserve-gib", type=float,
                        help="reclaimable memory Darwin must have beyond the cap before the launch. "
                             "Default: 8, or a sixteenth of the memory of such a host")
    args = parser.parse_args()
    try:
        if args.review:
            print(json.dumps(review(args.directory), indent=2, sort_keys=True, allow_nan=False))
            return
        chosen = [None if value is None else round(value * (1 << 30))
                  for value in (args.tree_cap_gib, args.reserve_gib)]
        report = measure(args.directory, args.sample, *chosen)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError,
            ProcessTreeSampleError) as error:
        parser.error(str(error))
    print(json.dumps({k: report[k] for k in ("stage1", "stage2", "wall_delta_ms", "cpu_delta_ms", "load")}))


if __name__ == "__main__":
    main()
