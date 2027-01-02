"""Compare native worker routes, or compilers on one deferred route.

Run inside the process-tree guard on Darwin. Both routes must reproduce each
original packed object and the split route must also reproduce the PIDX.
This measures serial worker costs, not scheduling or whole-stage latency.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from scripts import pcc_optimization_trials as trials, perf_host_load as host
from scripts.replay_pcc_codegen_worker import MANIFEST_SCHEMA, prepare_replay
from scripts.run_pcc_compile_ab import parse_time_output
from scripts.verify_nolibpython import check_native_linkage


def inputs(manifest):
    rows = manifest.read_text().splitlines()
    if len(rows) < 14 or rows[0] != MANIFEST_SCHEMA or rows[4] != "codegen" or rows[-2] != "1":
        raise ValueError("expected a singleton codegen manifest")
    index = str(int(rows[-1]))
    if index.startswith("-"):
        raise ValueError("negative module index")
    result = Path(rows[1])
    fields = result.read_text().rstrip("\n").split("\t")
    sidecar = Path(rows[2]) / f"module_{index}.direct.pidx"
    if (len(fields) != 12 or fields[:2] != ["OK", index] or fields[3:5] != ["0", "0"]
            or fields[10:] != ["PIDX", str(sidecar)]):
        raise ValueError("original sidecar ownership mismatch")
    return dict(name=fields[2], index=index, manifest=manifest, result=result,
                ast=Path(rows[5]) / f"module_{index}.json", exports=Path(rows[3]),
                pidx=sidecar, pco=sidecar.with_suffix(".pco"))


def seal(compiler, receipt, modules):
    paths = {compiler, receipt}
    for module in modules:
        paths.update(value for value in module.values() if isinstance(value, Path))
    return {str(p): trials.sha(p) for p in sorted(paths)}


def execute(command, env, log):
    with log.open("xb") as stream:
        start = time.perf_counter_ns()
        subprocess.run(command, check=True, env=env, stdout=subprocess.DEVNULL, stderr=stream)
        elapsed = (time.perf_counter_ns() - start) / 1e9
    stats = parse_time_output(log.read_text())
    stats["elapsed_s"] = elapsed
    return stats


def check_result(folder, module, direct):
    index = module["index"]
    marker = "PCO" if direct else "PIDX"
    path = folder / "artifacts" / module[marker.lower()].name
    fields = (folder / "worker.tsv").read_text().rstrip("\n").split("\t")
    if (len(fields) != 12 or fields[:5] != ["OK", index, module["name"], "0", "0"]
            or fields[10:] != [marker, str(path)] or path.is_symlink() or not path.is_file()):
        raise ValueError("replay artifact ownership mismatch")
    return path


def measure(directory, template, module, direct, hashes):
    command, environment = template
    first = directory / "frontend.log"
    result = directory / "worker.tsv"
    directory.mkdir()
    with TemporaryDirectory(dir=directory) as private:
        work = Path(private)
        (work / "artifacts").mkdir()
        rows = module["manifest"].read_text().splitlines()
        rows[1:3] = [str(work / "worker.tsv"), str(work / "artifacts")]
        manifest = work / "worker.manifest"
        manifest.write_text("\n".join(rows) + "\n")
        env = dict(environment, HOME=private, TMPDIR=private, XDG_CACHE_HOME=private,
                   PCC_DIRECT_INDEXED_SIDECAR="0" if direct else "1",
                   PCC_MODULE_OBJECT_CACHE_DIR="off", PCC_LIBRARY_LINK_CACHE_DIR="off")
        if "LC_ALL" in os.environ:
            env["LC_ALL"] = os.environ["LC_ALL"]
        phases = [execute([*command[:-1], str(manifest)], env, first)]
        output = check_result(work, module, direct)
        result.write_bytes((work / "worker.tsv").read_bytes())
        capture = [line for line in first.read_text().splitlines()
                   if line.startswith("pcc direct indexed capture module=" + module["name"] + " ")]
        if len(capture) != 1 or not capture[0].endswith(" fallback_records=0"):
            raise ValueError("missing zero-fallback capture")
        if not direct:
            if trials.sha(output) != hashes[str(module["pidx"])]:
                raise ValueError("PIDX differs from original")
            packed = output.with_suffix(".pco")
            phases.append(execute([*command[:-2], "--pcc-self-backend-indexed-emit-worker",
                                   str(output), str(packed), "PCO"], env, directory / "backend.log"))
            output = packed
        if output.is_symlink() or trials.sha(output) != hashes[str(module["pco"])]:
            raise ValueError("packed object differs from original for " + module["name"])
    return dict(module=module["name"], direct=direct, pco=hashes[str(module["pco"])],
                pidx=None if direct else hashes[str(module["pidx"])], phases=phases)


def totals(runs):
    phases = [phase for run in runs for phase in run["phases"]]
    return {key: aggregate(phase[key] for phase in phases) for key, aggregate in
            (("elapsed_s", sum), ("cpu_s", sum), ("instructions", sum), ("max_rss_bytes", max),
             ("peak_footprint_bytes", max))}


def compare_compilers(compilers, receipt, manifests, output, *, factor, idea, pairs=5, replay=None, timeout=2400):
    """Hold AST, exports, module assignment and both expected artifacts fixed.

    The outer sampler enforces a bound on the tree. The trial driver owns
    the lock, rotates the duplicate build and handles busy windows.
    """
    if sys.platform != "darwin" or set(compilers) != set(trials.ARMS):
        raise ValueError("expected three Darwin compilers")
    from pcc.frontends.python.pipeline_frontend_workers import read_worker_manifest

    modules = [inputs(path) for path in manifests]
    if not modules or len({item["index"] for item in modules}) != len(modules):
        raise ValueError("expected distinct frozen modules")
    context = read_worker_manifest(str(manifests[0]))
    shared = manifests[0].read_text().splitlines()[2:-1]
    for item in modules:
        index = int(item["index"])
        if (item["manifest"].read_text().splitlines()[2:-1] != shared
                or index >= len(context["module_names"]) or context["module_names"][index] != item["name"]):
            raise ValueError("worker contexts or assigned modules differ")

    def identity():
        if len({(p.stat().st_dev, p.stat().st_ino) for p in compilers.values()}) != 3:
            raise ValueError("need independently built compilers")
        for compiler in compilers.values():
            check_native_linkage(compiler)
        arms = {key: trials.sha(path) for key, path in compilers.items()}
        if arms["base"] != arms["control"] or arms["trial"] == arms["base"]:
            raise ValueError("need a matching control and a different candidate")
        hashes = seal(compilers["base"], receipt, modules)
        marks = modules[0]["ast"].parent / "replaced_definitions.json"
        if marks.exists():
            hashes[str(marks)] = trials.sha(marks)
        for path in sorted(set(context["src_paths"])):
            hashes[path] = trials.sha(path)
        return dict(arms=arms, inputs=hashes, observer=trials.sha(__file__),
                    objects=[[m["name"], hashes[str(m["pidx"])], hashes[str(m["pco"])]] for m in modules])

    def batch(arm, directory):
        directory.mkdir()
        before = host.sample()
        runs = [measure(directory / item["index"], templates[arm], item, False, frozen["inputs"])
                for item in modules]
        load = host.window(before, host.sample(), os.cpu_count())
        objects = [[run["module"], run["pidx"], run["pco"]] for run in runs]
        return dict(**totals(runs), runs=runs, objects=objects), load

    frozen = identity()
    output.mkdir()
    templates = {}
    for arm, compiler in compilers.items():
        # measure() installs each module's original manifest in a private directory.
        command, env = prepare_replay(compiler=compiler, manifest=manifests[0], stage_receipt=receipt,
                                      output_dir=output / arm, native_object=1)
        if (command[:3] != ["/usr/bin/time", "-lp", str(compiler)]
                or env.get("PCC_PYTHON_IR_PASSES") != "off"
                or env.get("PCC_PY_FRONTEND_IR_CACHE") != "0"
                or env.get("PCC_SELF_BACKEND_OBJECT_CACHE") != "0"
                or env.get("PCC_PY_FRONTEND_WORKER_TIMING") != "1"):
            raise ValueError("expected cache-free timed native codegen workers")
        for key in list(env):
            if key.startswith("PCC_WORKER_TREE_"):
                del env[key]
        env.update({k: v for k, v in os.environ.items() if k.startswith("PCC_WORKER_TREE_")})
        templates[arm] = (command, env)

    def sealed():
        if identity() != frozen:
            raise ValueError("inputs changed during worker replay")
        return frozen

    args = argparse.Namespace(case="codegen", workers=1, factor=factor, idea=idea, rounds=1, pairs=pairs,
                              timeout=timeout, output=output / "study", replay=replay)
    return trials.run(args, sealed, batch)


def compare(compiler, receipt, manifests, output, pairs):
    if sys.platform != "darwin" or pairs < 5:
        raise ValueError("Darwin timing and at least five alternating pairs are required")
    modules = [inputs(path) for path in manifests]
    if not modules or len({item["index"] for item in modules}) != len(modules):
        raise ValueError("expected distinct frozen modules")
    output.mkdir()
    hashes = seal(compiler, receipt, modules)
    templates = [prepare_replay(compiler=compiler, manifest=item["manifest"], stage_receipt=receipt,
                                output_dir=output / ("input-" + item["index"]), native_object=1)
                 for item in modules]
    for command, env in templates:
        if (command[:2] != ["/usr/bin/time", "-lp"] or env.get("PCC_PYTHON_IR_PASSES") != "off"
                or env.get("PCC_PY_FRONTEND_IR_CACHE") != "0" or env.get("PCC_SELF_BACKEND_OBJECT_CACHE") != "0"):
            raise ValueError("expected cache-free native workers with identical passes")
    attempts = []
    for pair in range(pairs):
        row = {}
        for arm in trials.order("frontend", pair):
            runs = [measure(output / f"{pair}-{arm}-{item['index']}", template, item, arm == "trial", hashes)
                    for item, template in zip(modules, templates, strict=True)]
            row[arm] = dict(totals(runs), runs=runs)
        attempts.append(row)
        print(pair + 1, {arm: round(item["elapsed_s"], 4) for arm, item in row.items()}, flush=True)
    if hashes != seal(compiler, receipt, modules):
        raise ValueError("frozen inputs changed")
    result = dict(scope="serial Darwin worker replays", sha256=hashes, pairs=pairs, attempts=attempts,
                  comparison={metric: trials._score(attempts, metric) for metric in totals(runs)})
    (output / "report.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--stage-receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--control", type=Path)
    parser.add_argument("--trial", type=Path)
    parser.add_argument("--factor")
    parser.add_argument("--idea", help="candidate record with the ceiling of what the change can save")
    parser.add_argument("--replay", type=Path)
    parser.add_argument("manifests", nargs="+", type=Path)
    args = parser.parse_args()
    if args.control or args.trial or args.factor or args.idea or args.replay:
        if not (args.control and args.trial and args.factor and args.idea):
            parser.error("compiler comparison needs --control, --trial, --factor and --idea")
        report = compare_compilers(
            dict(base=args.compiler.resolve(), control=args.control.resolve(), trial=args.trial.resolve()),
            args.stage_receipt.resolve(), [p.resolve() for p in args.manifests], args.output.resolve(),
            factor=args.factor, idea=args.idea, pairs=args.pairs, replay=args.replay,
        )
        print(json.dumps(report["result"]))
        return
    result = compare(args.compiler.resolve(), args.stage_receipt.resolve(),
                     [p.resolve() for p in args.manifests], args.output.resolve(), args.pairs)
    print(json.dumps(result["comparison"]))


if __name__ == "__main__":
    main()
