"""Compare ordinary programs or features with an already measured bootstrap.

Run under the process-tree guard and performance lock. This command checks
both compilers and their inputs. It never provisions a compiler or runtime.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import statistics
import sys
import time

from benchmarks import bench_pcc_user as user
from benchmarks.python import feature_costs
from scripts import pcc_optimization_trials as trials, perf_host_load as host
from scripts.pcc_optimization_opportunities import require
from scripts.research import measure_bootstrap_pair as bootstrap
from scripts.verify_nolibpython import check_native_linkage

PROGRAMS = ("startup", "typed_loop", "floats", "function_calls", "closure_heavy",
            "dict_heavy", "strings", "objects")
SCENARIOS = Path(__file__).resolve().parent / "scenarios"


def identity(pair):
    base = pair.parent
    report = json.loads((pair / "pair.json").read_bytes())
    inputs = json.loads((base / "inputs.json").read_bytes())
    require(report["schema"] == "pcc.self_compile_pair.v1" and report["inputs"] == inputs
            and inputs == dict(revision=inputs["revision"], **bootstrap._inputs(base)),
            "bootstrap source or archive changed")
    compiler = pair / "images/pcc1"
    image = trials.sha(compiler)
    require(report["stage1"]["image_sha256"] == report["stage2"]["image_sha256"] == image
            and report["stage1"]["modules"] == report["stage2"]["modules"]
            == report["workers"]["matching_ir_counts"] > 0
            and report["workers"]["counters"]["fallback_records"]["stage1"] == 0
            and report["workers"]["counters"]["fallback_records"]["stage2"] == 0,
            "inconsistent native compiler or incomplete self build")
    check_native_linkage(compiler)
    return dict(revision=inputs["revision"], source=inputs["source_sha256"], pcc1=image,
                bootstrap=trials.sha(pair / "pair.json"), archive=inputs["runtime"][""],
                host=sys.version, tools={p.name: trials.sha(p) for p in map(Path, (
                    __file__, user.__file__, feature_costs.__file__, trials.__file__, host.__file__,
                ))})


def observe(label, run):
    # These are workload observations. A noisy window must stay visible even
    # when the program and both compiler outputs were correct.
    try:
        preflight = trials._quiet(time.monotonic() + 60)
    except TimeoutError:
        preflight = []
    load = host.HostLoad()
    load.start()
    start = host.sample()
    result = run()
    load.record(start, label)
    return result, bootstrap._load_record(preflight, load)


def program(label, root, archive, compiler, out):
    original = SCENARIOS / (label + ".py")
    source = out / "src" / original.name
    source.parent.mkdir(parents=True)
    digest = trials.sha(original)
    shutil.copyfile(original, source)
    runs, builds = {}, {}
    for engine, command in (("pcc0", [sys.executable, "-B", "-m", "pcc"]), ("pcc1", [str(compiler)])):
        image, build = feature_costs.compile_program(
            out / engine, root, archive, command, source, 480, host=engine == "pcc0",
        )
        builds[engine] = dict(build, sha256=trials.sha(image))
        runs[engine] = source, image
    require(builds["pcc0"]["sha256"] == builds["pcc1"]["sha256"], f"{label} images differ")
    report, load = observe(label, lambda: user.compare_programs(
        Path(sys.executable), runs, out / "runs", repeats=5, timeout=150,
    ))
    require(trials.sha(source) == trials.sha(original) == digest, f"{label} source changed")
    for engine, (_, path) in runs.items():
        require(trials.sha(path) == builds[engine]["sha256"], f"{engine} executable changed")
    summary = {k: dict(v, cpu_s=statistics.median(r[k]["cpu_s"] for r in report["samples"]))
               for k, v in report["summary"].items()}
    result = dict(builds=builds, summary=summary, load=load, answer=report["answer"], input=digest,
                  launches=trials.sha(out / "runs/report.json"),
                  wall_ratio=summary["pcc1"]["ms"] / summary["cpython"]["ms"])
    if summary["cpython"]["cpu_s"]:
        result["cpu_ratio"] = summary["pcc1"]["cpu_s"] / summary["cpython"]["cpu_s"]
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--program", action="append", choices=PROGRAMS)
    which.add_argument("--group", action="append", choices=feature_costs.groups())
    args = parser.parse_args(argv)
    labels = args.program or args.group
    require(len(set(labels)) == len(labels), "duplicate workload")
    pair = args.pair.resolve(strict=True)
    out = args.out.resolve()
    out.mkdir(parents=True)
    root = pair.parent / "source"
    archive = pair.parent / "runtime" / bootstrap.RUNTIME
    compiler = pair / "images/pcc1"
    before = identity(pair)
    report = dict(before, schema="pcc.bootstrap_workloads.v1", scenarios={}, groups={}, complete=False)
    dest = out / "comparison.json"
    trials._save(dest, report)
    for label in labels:
        print("Checking", label, flush=True)
        if args.program:
            result = program(label, root, archive, compiler, out / label)
            report["scenarios"][label] = result
            print(label, result["wall_ratio"], result["load"]["status"], flush=True)
        else:
            folder = out / label
            command = ["--source-root", str(root), "--archive", str(archive), "--pcc1",
                       str(compiler), "--out", str(folder), "--group", label, "--batches", "16"]
            _, load = observe(label, lambda: feature_costs.main(command))
            report["groups"][label] = dict(load=load, report=trials.sha(folder / "report.json"))
        trials._save(dest, report)
    require(before == identity(pair), "measurement inputs changed")
    report["complete"] = True
    trials._save(dest, report)


if __name__ == "__main__":
    main()
