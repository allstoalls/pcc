"""Pair two integer arena implementations under one sealed native compiler.

Run inside scripts/run_process_tree_sample.py --performance-lock. The input
program is constant. The only changed source is the arena implementation
embedded as in test_native_compiler_arena_zero_span.py. CPython runs its
list projection outside the timed native images.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

from benchmarks import bench_pcc_user as user
from benchmarks.python import feature_costs as costs
from benchmarks.python import feature_trials as pairs
from scripts import pcc_optimization_trials as trials


WORK = """
import sys


def opened(capacity):
    arena = CompilerIntArena(capacity)
    assert arena.uses_native_storage == (sys.implementation.name == "pcc")
    return arena


def append_records(count: int) -> int:
    records = opened(4 * count)
    try:
        for i in range(count):
            records.append4(i, 2, 3, i + 1)
        return records.get_unchecked(4 * count - 1) + len(records)
    finally:
        records.close()


def scalar_reads(count: int) -> int:
    records = opened(8)
    try:
        for i in range(8):
            records.append(i)
        total = 0
        for i in range(count):
            total += records.get_unchecked(i & 7)
        return total
    finally:
        records.close()


def record_reads(count: int) -> int:
    records = opened(32)
    try:
        for i in range(8):
            records.append4(i, 2, 3, 4)
        total = 0
        for i in range(count):
            row: CompilerInt4 = records.get4_unchecked(i & 7)
            total += row.first + row.second + row.third + row.fourth
        return total
    finally:
        records.close()


CASES = {
    "arena.append4": (append_records, 320),
    "arena.get": (scalar_reads, 224),
    "arena.get4": (record_reads, 800),
}
"""
NAMES = ["arena.append4", "arena.get", "arena.get4"]


def prepare(module, folder, work=WORK):
    folder.mkdir()
    program = folder / "run.py"
    shutil.copyfile(costs.FEATURES / "_run.py", program)
    (folder / "subject.py").write_bytes(module.read_bytes() + b"\n" + work.encode())
    return program


def compare(base, trial, root, archive, compiler, out, *, repeats=7, batches=512, size=64,
            timeout=300, suite="arena", work=WORK, names=NAMES, inputs=()):
    """Compile and compare two projections of a compiler component."""
    if repeats < 5 or batches <= 0 or size <= 0 or size % 16:
        raise ValueError("need five or more pairs, positive batches and a multiple of 16 for size")
    if trials.sha(base) == trials.sha(trial):
        raise ValueError(f"unchanged {suite} implementation")
    costs.check_native_linkage(compiler)
    out.mkdir()
    programs = dict(base=prepare(base, out / "before", work), trial=prepare(trial, out / "after", work))
    programs["control"] = programs["base"]
    files = {base, trial, compiler, Path(sys.executable), archive, Path(str(archive) + ".provenance.json"),
             Path(__file__), Path(costs.__file__), Path(pairs.__file__), Path(user.__file__), Path(trials.__file__)}
    files.update(inputs)
    files.update((root / "pcc").rglob("*.py"))
    for program in programs.values():
        files.update(program.parent.glob("*.py"))
    inputs = {str(p): trials.sha(p) for p in files}
    images, builds = {}, {}
    for arm in trials.ARMS:
        images[arm], builds[arm] = costs.compile_program(
            out / arm, root, archive, [str(compiler)], programs[arm], timeout, host=False,
        )
    digests = pairs.check_controls(images)
    if digests["base"] == digests["trial"]:
        raise ValueError("the implementation change did not reach the executable")
    inputs.update({str(images[k]): v for k, v in digests.items()})
    commands = {arm: [str(path)] for arm, path in images.items()}
    commands["cpython"] = costs.reference_command(suite, programs["base"])
    orders = [trials.order("compiler-" + suite, i) for i in range(-1, repeats)]
    plan = dict(schema=f"pcc.{suite}-pairs.v1", commands=commands, builds=builds, inputs=inputs,
                size=size, batches=batches, pairs=repeats, orders=orders)
    trials._save(out / "plan.json", plan)
    native = user._program_environment(out)
    host = dict(native, PYTHONPATH=str(root))
    samples = []
    for order in orders:
        row = {}
        for label in order:
            arm = "cpython" if label == "reference" else label
            command = [*commands[arm], str(size), str(batches)]
            text, _ = costs.invoke(command, host if arm == "cpython" else native, out, timeout)
            row[arm] = costs.parse_output(text, names, size)
        samples.append(row)
    if any(trials.sha(path) != digest for path, digest in inputs.items()):
        raise ValueError(f"{suite} trial input changed")
    results = pairs.score(samples, batches)
    trials._save(out / "report.json", dict(plan, results=results))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("base", "trial", "root", "archive", "compiler", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    results = compare(**{key: path.resolve() for key, path in vars(args).items()})
    for row in results:
        print(row["feature"], row["count"], json.dumps(row["comparison"], sort_keys=True))
