"""Compare guarded native export groups with a fixed native worker.

Run under run_process_tree_sample.py --performance-lock. Measure one pool
lane from manifest generation through the final indexed export, including
effect summaries. Check each lifted AST and the published graph outside the
timed region. This isolates worker grouping from other bootstrap phases.
"""

import argparse
import json
from pathlib import Path
import tempfile
import time

from pcc.frontends.python import pipeline
from pcc.frontends.python import pipeline_frontend_parallel as parallel
from pcc.frontends.python import pipeline_frontend_workers as workers
from scripts import pcc_optimization_trials as trials


def inputs(root, package, count):
    parts = package.split(".")
    if count < 1 or not all(part.isidentifier() for part in parts):
        raise ValueError("expected a dotted package and a positive count")
    sources = sorted(path for path in root.joinpath(*parts).glob("*.py") if path.name != "__init__.py")
    if len(sources) < count:
        raise ValueError(f"need {count} module sources under {package}")
    return {package + "." + path.stem: str(path) for path in sources[:count]}


def run(folder, compiler, sources, observed):
    names, paths = list(sources), list(sources.values())
    ast_dir = folder / "ast"
    ast_dir.mkdir()
    deps = {}
    start = time.perf_counter_ns()
    chunks = parallel._bounded_native_export_chunks(paths, observed=observed)
    large, regular = workers.split_codegen_chunks_by_source_size(paths, chunks)
    exports = pipeline._build_python_frontend_shared_exports_parallel(
        str(folder), paths, names, large + regular, [str(compiler)],
        entry_module=names[0], sibling_inits=(), ir_scaffold_mode="on", verbose=False,
        max_parallel=1, oversized_chunk_count=0, safe_parallel=1,
        ast_dir=str(ast_dir), module_dependency_map=deps,
    )
    elapsed = time.perf_counter_ns() - start
    ast = {p.name: trials.sha(p) for p in ast_dir.glob("module_*.json")}
    if set(ast) != {f"module_{index}.json" for index in range(len(names))} or set(deps) != set(names):
        raise ValueError("incomplete lifted trees or dependencies")
    output = dict(ast=ast, graph=trials.sha(exports), dependencies=trials.digest(deps))
    return dict(elapsed_ns=elapsed, chunks=large + regular, output=output)


def check_output(expected, output, arm, count, iteration, out):
    if expected == output:
        return
    changed = [key for key in expected if expected[key] != output[key]]
    differences = dict(arm=arm, count=count, iteration=iteration, expected=expected, actual=output)
    (out / "mismatch.json").write_text(json.dumps(differences, indent=2) + "\n")
    raise ValueError(f"export mismatch in {arm} of {count} modules, round {iteration}: {changed}")


def compare(root, package, compiler, out, *, size=4, pairs=7):
    if pairs < 5:
        raise ValueError("need five or more pairs")
    all_sources = inputs(root, package, 16 * size)
    files = [compiler, Path(__file__), Path(pipeline.__file__), Path(parallel.__file__),
             Path(workers.__file__), *all_sources.values()]
    identity = {str(p): trials.sha(p) for p in files}
    report = {"inputs": identity, "groups": []}
    out.mkdir()
    # Exercise the widest graph before spending time on smaller samples.
    for count in (16 * size, 4 * size, size):
        sources = dict(list(all_sources.items())[:count])
        witness = None
        rows = []
        for iteration in range(pairs + 1):
            row = {}
            for arm in trials.order("frontend", iteration):
                if iteration == 0:
                    # Preserve the first independent outputs for a byte-level audit.
                    folder = out / f"warmup-{count}-{arm}"
                    folder.mkdir()
                    trial = run(folder, compiler, sources, arm == "trial")
                else:
                    with tempfile.TemporaryDirectory(dir=out) as work:
                        trial = run(Path(work), compiler, sources, arm == "trial")
                output = trial.pop("output")
                if witness is None:
                    witness = output
                check_output(witness, output, arm, count, iteration, out)
                row[arm] = trial
            if row["base"]["chunks"] != row["control"]["chunks"]:
                raise ValueError("control differs from base")
            if iteration:
                rows.append(row)
        if identity != {str(p): trials.sha(p) for p in files}:
            raise ValueError("changed measurement input")
        score = trials._score(rows, "elapsed_ns")
        report["groups"].append(dict(count=count, output=witness, rows=rows, comparison=score))
        print(count, len(row["base"]["chunks"]), len(row["trial"]["chunks"]), score, flush=True)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--package", default="pcc.frontends.python.codegen")
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    compare(options.source_root.resolve(), options.package, options.native.resolve(), options.out.resolve())
