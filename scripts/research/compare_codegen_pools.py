"""Compare two native worker routes under the same host admission controller.

This measures parallel work including startup and live memory checks. Each
base module is a PIDX producer followed by a PCO consumer. A direct worker
uses the existing in-process backend. Both must reproduce the original
packed bytes. Neither a linker nor the real native coordinator runs here.
"""
import argparse
import os
from pathlib import Path
import shlex
import sys
from unittest.mock import patch

from scripts import pcc_candidates, pcc_optimization_trials as trials, perf_host_load as host
from scripts import run_pcc_compile_ab as ab, run_process_tree_sample as sampler
from scripts.pcc_optimization_opportunities import require
from scripts.research import compare_codegen_routes as routes
from scripts.research.compare_bootstrap_workers import read_workers

ROOT = Path(__file__).resolve().parents[2]
IDEA = "packed-native-worker"


def _launch(compiler, out, width):
    """Child process timed by Darwin time, including waited descendants."""
    from pcc.frontends.python.deferred_frontend_schedule import (
        _pco_resource_tasks, indexed_frontend_floor_bytes, indexed_pco_floor_bytes,
    )
    from pcc.frontends.python.pipeline_frontend_workers import resource_tasks_for_commands
    from pcc.frontends.python.worker_process_pool import run_resource_worker_processes

    budget = int(os.environ["PCC_WORKER_TREE_BUDGET_BYTES"])
    mode = os.environ["PCC_DIRECT_INDEXED_SIDECAR"]
    require(mode in ("0", "1", "with-pco"), "unknown worker route")
    direct = mode != "1"
    manifests = sorted(out.glob("worker_*.manifest"))
    commands = [shlex.join([str(compiler), "--pcc-python-multi-codegen-worker", str(p)]) for p in manifests]
    tasks = resource_tasks_for_commands(commands)
    require(manifests and tasks and os.environ.get("PCC_WORKER_TREE_STATE_PATH"), "missing guarded worker plan")
    sidecars = []
    for path, task in zip(manifests, tasks, strict=True):
        rows = path.read_text().splitlines()
        sidecars.append(str(Path(rows[2]) / f"module_{rows[-1]}.direct.pidx"))
        # Use explicit floors for these external executables. Charge the
        # direct arm for both lifetimes, using the original retained size.
        floor = indexed_frontend_floor_bytes(task["inputs"][2])
        if direct:
            floor += indexed_pco_floor_bytes(int(path.with_suffix(".bytes").read_text()))
        task["estimate_bytes"] = max(floor, task["estimate_bytes"])
    if not direct:
        tasks.extend(_pco_resource_tasks(sidecars, len(sidecars)))
        for path in sidecars:
            commands.append(shlex.join([str(compiler), "--pcc-self-backend-indexed-emit-worker",
                                        path, str(Path(path).with_suffix(".pco")), "PCO"]))
    run_resource_worker_processes(commands, tasks, width, budget, observations=[],
                                  trace_path=str(out / "admission.tsv"))


def _stage(out, modules):
    out.mkdir()
    for i, item in enumerate(modules):
        folder = out / item["index"]
        artifacts = folder / "artifacts"
        artifacts.mkdir(parents=True)
        rows = item["manifest"].read_text().splitlines()
        rows[1:3] = [str(folder / "worker.tsv"), str(artifacts)]
        manifest = out / f"worker_{i:06d}.manifest"
        manifest.write_text("\n".join(rows) + "\n")
        manifest.with_suffix(".bytes").write_text(str(item["pidx"].stat().st_size))


def _products(out, modules, direct, width, retain):
    identity, rows = read_workers(out / "stderr", len(modules), width=width)
    route = "indexed-native-sections" if direct else "indexed-deferred-sidecar"
    require(identity["routes"] == {route: len(modules)} and "worker_window" in identity,
            "unexpected worker route or missing admission trace")
    packed, indexed = {}, {}
    for item in modules:
        name = item["name"]
        require(rows[name]["index"] == int(item["index"]) and rows[name]["fallback_records"] == 0,
                "module index or fallback count differs")
        artifact = routes.check_result(out / item["index"], item, direct and not retain)
        if not direct or retain:
            indexed[name] = trials.sha(artifact)
        obj = artifact.with_suffix(".pco")
        require(obj.is_file() and not obj.is_symlink(), "expected regular packed output")
        packed[name] = trials.sha(obj)
    return dict(objects=packed, pidx=indexed, window=identity["worker_window"],
                direct=direct, fallback_records=0, log_sha256=identity["log_sha256"])


def _measure(compiler, template, modules, out, direct, width, rss_limit, timeout):
    _stage(out, modules)
    clock = out / "time"
    env = {k: v for k, v in template.items() if k.startswith("PCC_") and not k.startswith("PCC_WORKER_TREE_")}
    retain = env.get("PCC_DIRECT_INDEXED_SIDECAR") == "with-pco"
    require(env.get("PCC_DIRECT_INDEXED_SIDECAR") in (("0", "with-pco") if direct else ("1",))
            and env.get("PCC_PYTHON_IR_PASSES") == "off"
            and env.get("PCC_PY_FRONTEND_WORKER_TIMING") == "1"
            and env.get("PCC_PY_FRONTEND_IR_CACHE") == env.get("PCC_SELF_BACKEND_OBJECT_CACHE") == "0",
            "expected cache-free native workers with matching passes")
    env.update(HOME=str(out), TMPDIR=str(out), PYTHONPYCACHEPREFIX=str(out / "pycache"),
               XDG_CACHE_HOME=str(out / "cache"), PCC_BOOTSTRAP_PROFILE_DIR=str(out / "profile"),
               PCC_LIBRARY_LINK_CACHE_DIR="off", PCC_MODULE_OBJECT_CACHE_DIR="off")
    current = {k: v for k, v in os.environ.items() if not k.startswith("PCC_") or k.startswith("PCC_WORKER_TREE_")}
    args = sampler._parser().parse_args([
        "--no-performance-lock", "--cwd", str(ROOT), "--timeout", str(timeout),
        "--max-tree-rss-bytes", str(rss_limit), "--darwin-preflight-reserve-bytes", str(8 << 30),
        "--result", str(out / "tree.json"), "--samples", str(out / "samples.tsv"),
        "--stdout", str(out / "stdout"), "--stderr", str(out / "stderr"), "--",
        str(ab.TIME_BINARY), "-lp", "-o", str(clock), sys.executable, "-B", "-m",
        "scripts.research.compare_codegen_pools", "--worker", str(compiler), str(out), str(width),
    ])
    with patch.dict(os.environ, current | env, clear=True):
        before = host.sample()
        tree = sampler.run(args)
        load = host.window(before, host.sample(), os.cpu_count())
    require(tree["status"] == "COMPLETE" and tree["returncode"] == 0
            and not tree.get("post_exit_cleanup_pids"), "worker pool failed")
    products = _products(out, modules, direct, width, retain)
    metrics = ab.parse_time_output(clock.read_text())
    return dict(**products, **metrics, elapsed_s=metrics["wall_s"],
                tree_rss_bytes=tree["peak_tree_rss_bytes"]), load


def _worker_probe(rows):
    """Keep the concurrency evidence alongside the proposed idle-time reduction."""
    idle, peak, launches = {}, {}, {}
    for arm in trials.ARMS:
        window = rows[arm]["window"]
        idle[arm] = window["capacity"]["unused_worker_ms"]
        launches[arm] = window["capacity"]["launches"]
        active = window["wall_ms_by_active_workers"]
        peak[arm] = max((int(k) for k, ms in active.items() if ms > 0), default=0)
    return dict(values=idle, peak_workers=peak, launches=launches)


def compare(compiler, control, receipt, manifests, out, *, trial=None, width=6, pairs=5,
            timeout=1800, rss_limit=12 << 30, replay=None, probe_manifests=()):
    """Use an independently built identical compiler for the split control."""
    from pcc.frontends.python.pipeline_frontend_workers import read_worker_manifest

    require(sys.platform == "darwin" and 0 < width <= 6 and manifests and out.is_absolute()
            and all(p.is_absolute() for p in (compiler, control, receipt, *manifests)),
            "need Darwin, a positive width, frozen inputs and an absolute output")
    modules = [routes.inputs(p) for p in manifests]
    context = read_worker_manifest(str(manifests[0]))
    common = manifests[0].read_text().splitlines()[2:-1]
    # Only the four-module training case can be its own probe. Never
    # silently use the first four modules of a held-out cohort.
    expected = None
    probe_modules = []
    if trial is not None:
        expected = pcc_candidates.load()[IDEA]["mechanism"]
        require(expected["metric"] == "unused_worker_ms", "worker probe metric changed")
        paths = probe_manifests or (manifests if len(manifests) == 4 else ())
        require(all(path.is_absolute() for path in paths), "need absolute probe manifests")
        probe_modules = [routes.inputs(p) for p in paths]
    require(len({m["name"] for m in modules}) == len(modules)
            and len({m["name"] for m in probe_modules}) == len(probe_modules)
            and all(m["manifest"].read_text().splitlines()[2:-1] == common
                    and context["module_names"][int(m["index"])] == m["name"]
                    for m in modules + probe_modules),
            "expected distinct modules from one frozen context")
    compilers = dict(base=compiler, control=control, trial=trial or compiler)
    retain = trial is not None
    modes = dict(base="1", control="1", trial="with-pco" if retain else "0")

    def identity():
        for p in set(compilers.values()):
            routes.check_native_linkage(p)
        hashes = routes.seal(compiler, receipt, modules + probe_modules)
        require(not compiler.samefile(control) and hashes[str(compiler)] == trials.sha(control),
                "expected a distinct byte-identical control compiler")
        if retain:
            require(trial.is_absolute() and trials.sha(trial) != hashes[str(compiler)],
                    "expected a different candidate compiler")
        marks = modules[0]["ast"].parent / "replaced_definitions.json"
        for p in [*map(Path, context["src_paths"]), *([marks] if marks.exists() else [])]:
            hashes[str(p)] = trials.sha(p)
        for name in ("worker_resource_plan", "worker_process_pool", "deferred_frontend_schedule",
                     "pipeline_frontend_workers", "worker_process_host_pool"):
            p = ROOT / f"pcc/frontends/python/{name}.py"
            hashes[str(p)] = trials.sha(p)
        for name in (__file__, routes.__file__, sampler.__file__, ab.__file__):
            hashes[str(name)] = trials.sha(name)
        return dict(**(dict(mechanism=expected, probe_modules=[m["name"] for m in probe_modules])
                       if expected else {}),
                    arms={a: dict(image=str(p), sha256=trials.sha(p), mode=modes[a])
                          for a, p in compilers.items()},
                    inputs=hashes, rss_limit=rss_limit,
                    modules=[m["name"] for m in modules],
                    objects={m["name"]: hashes[str(m["pco"])] for m in modules},
                    pidx={m["name"]: hashes[str(m["pidx"])] for m in modules})

    frozen = identity()
    out.mkdir()
    templates = {}
    for arm, p in compilers.items():
        _, templates[arm] = routes.prepare_replay(
            compiler=p, manifest=manifests[0], stage_receipt=receipt,
            output_dir=out / arm, native_object=1, direct_pco=modes[arm] == "0",
        )
        templates[arm]["PCC_DIRECT_INDEXED_SIDECAR"] = modes[arm]

    def checked():
        require(identity() == frozen, "parallel worker inputs changed")
        return frozen

    def measure(arm, path):
        return _measure(compilers[arm], templates[arm], modules, path, arm == "trial",
                        width, rss_limit, timeout)

    def probe(path):
        names = [m["name"] for m in probe_modules]
        if len(names) != 4 or width < 2:
            return dict(reason="insufficient_parallel_work", modules=names, required_modules=4,
                        minimum_workers=2)
        path.mkdir()
        plan = dict(frozen, case="pool", workers=width, modules=names,
                    objects={m["name"]: frozen["inputs"][str(m["pco"])] for m in probe_modules},
                    pidx={m["name"]: frozen["inputs"][str(m["pidx"])] for m in probe_modules})
        rows = {}
        for arm in trials.order("pool", -1):
            rows[arm], _ = _measure(compilers[arm], templates[arm], probe_modules,
                                    path / arm, arm == "trial", width, rss_limit, timeout)
            trials._check_work(plan, arm, rows[arm])
        return dict(_worker_probe(rows), modules=names)

    factor = "native packing with retained index" if retain else "native direct packed output"
    args = argparse.Namespace(case="pool", workers=width, factor=factor, idea=IDEA,
                              rounds=1, pairs=pairs, timeout=timeout, output=out / "study", replay=replay)
    return trials.run(args, checked, measure, probe=probe if expected else None)


def main():
    if len(sys.argv) == 5 and sys.argv[1] == "--worker":
        _launch(Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--control", type=Path, required=True)
    parser.add_argument("--trial", type=Path, help="native compiler producing both artifacts in one process")
    parser.add_argument("--probe-manifest", type=Path, action="append", default=[],
                        help="four training manifests for the packed worker probe, one option per module")
    parser.add_argument("--stage-receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--width", type=int, default=6)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("manifests", type=Path, nargs="+")
    args = parser.parse_args()
    report = compare(args.compiler, args.control, args.stage_receipt, args.manifests, args.output,
                     trial=args.trial, width=args.width, pairs=args.pairs, timeout=args.timeout,
                     probe_manifests=args.probe_manifest,
                     replay=args.replay)
    print(report["result"])


if __name__ == "__main__":
    main()
