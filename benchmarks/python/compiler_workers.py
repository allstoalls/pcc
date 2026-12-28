"""Compare general and incremental worker admission and graph serialization.

Both images use the same production functions. Only the policy selection
differs. This measures the two components, excluding file I/O, compiler
startup and real workers. Use the guarded bootstrap to measure total time.
"""

import argparse
import ast
import json
from pathlib import Path

from benchmarks.python import compiler_arena


NAMES = ["workers.admission", "workers.module-table"]
WORK = """
def admit(count):
    tasks = []
    for i in range(count):
        n = 8192 + (i * 103 % 31) * 1024
        tasks.append({"class": "front", "inputs": [n, n, 200, 200, 900, 1],
                      "estimate_bytes": 0, "startup_prior_model": "host-codegen-module-v1",
                      "restartable": True})
    pending = list(range(count))
    observations = []
    heads = ReadyWorkerHeads.create(tasks, observations) if INCREMENTAL else None
    if INCREMENTAL and heads is None:
        raise AssertionError("unexpected policy fallback")
    checksum = 0
    for step in range(count):
        if heads is None:
            index, demand, exclusive = choose_task(pending, tasks, observations, [], 6, 1 << 60, True)
        else:
            index, demand, exclusive = heads.fitting_head(tasks, 1 << 60)
            heads.ready.remove(index)
        if exclusive:
            raise AssertionError("unexpected exclusive admission")
        pending.remove(index)
        sample = completed_task_observation(tasks[index], (1 << 30) + 31 * index)
        observations.append(sample)
        if heads is not None:
            heads.completed(index, sample)
        checksum += (step + 1) * (index + demand % 65521)
    return checksum


def serialize(count):
    names = ["worker.module_" + str(i) for i in range(count)]
    paths = ["worker/module_" + str(i) + ".py" for i in range(count)]
    inits = ("worker",)
    batch = WorkerManifestBatch() if INCREMENTAL else None
    checksum = 0
    for i in range(count):
        if batch is None:
            table = _module_table(paths, names, inits)
        else:
            table = batch.module_table(paths, names, inits)
        checksum += len(table)
    return checksum


CASES = {
    "workers.admission": (admit, 55092701),
    "workers.module-table": (serialize, 162688),
}
"""


def _source(path, names, methods=()):
    """Copy production definitions verbatim, leaving out unrelated I/O."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    wanted = set(names)
    result = []
    for node in ast.parse(text).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            name = node.name
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        else:
            continue
        if name not in wanted:
            continue
        wanted.remove(name)
        if methods and isinstance(node, ast.ClassDef):
            selected = {fn.name: fn for fn in node.body if isinstance(fn, ast.FunctionDef)}
            result.append(lines[node.lineno - 1])
            for method in methods:
                fn = selected[method]
                result.extend(lines[fn.lineno - 1:fn.end_lineno])
        else:
            result.extend(lines[node.lineno - 1:node.end_lineno])
        result.append("\n")
    if wanted:
        raise ValueError(f"missing definitions in {path}: {sorted(wanted)}")
    return "".join(result)


def subject(policy, manifests):
    definitions = _source(policy, {
        "RSS_HEADROOM_BYTES", "_INDEXED_BACKEND_FIXED_BYTES", "WorkerMemoryError",
        "is_indexed_backend_prior_model", "peak_reservation", "input_envelope_covers",
        "task_startup_prior_bytes", "completed_task_observation", "estimated_task_bytes",
        "_modeled_observation_ratio", "_choose_task_estimate", "_sort_modeled_tasks",
        "_foldable_fit_estimate", "minimum_task_bytes", "indexed_adaptive_prior_bytes",
        "_indexed_cover_digest", "ReadyWorkerHeads", "CompletedDeferredPriorCover",
        "CompletedIndexedPriorCover", "choose_task",
    })
    return "import os\n\n" + definitions + _source(
        manifests, {"_module_table", "WorkerManifestBatch"}, ("__init__", "module_table"),
    )


def compare(policy, manifests, root, archive, compiler, out):
    out.mkdir()
    implementation = subject(policy, manifests)
    base, trial = out / "general.py", out / "incremental.py"
    for path, flag in ((base, False), (trial, True)):
        path.write_text(implementation + f"INCREMENTAL = {flag}\n", encoding="utf-8")
    return compiler_arena.compare(
        base, trial, root, archive, compiler, out / "timing", size=16, batches=2,
        suite="workers", work=WORK, names=NAMES, inputs=(policy, manifests, Path(__file__)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("policy", "manifests", "root", "archive", "compiler", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    results = compare(**{key: path.resolve() for key, path in vars(args).items()})
    for row in results:
        print(row["feature"], row["count"], json.dumps(row["comparison"], sort_keys=True))
