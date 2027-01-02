#!/usr/bin/env python3
"""Keep ordinary Python programs from getting slower, by retired instructions.

    measure   compile the fixed programs with host pcc from a source root and
              its matching runtime archive, run them and check every answer
              against CPython
    check     compare a report with the accepted baseline; exit 1 on a
              regression, 2 when nothing could be measured or compared
    accept    store the gains of a report in the baseline

A busy machine stretches wall time several times over and moves the
instructions of most programs by less than 1%, so this needs neither a quiet
host nor the performance lock. It cannot replace a timing: a change of cache
misses, waits or parallelism does not show here.

macOS and the processors of some Linux hosts count retired instructions. On
every other Linux host Cachegrind simulates the programs and repeats its count
almost exactly. Each of these counters has its own baseline, and two of them
are never compared.

The baseline is the best accepted result of each program, never the previous
run. A difference within the noise leaves it where it is, so that a series of
small losses adds up until one of them is reported. Programs whose own count
varies (the collector starts at a different moment in each run) get a wider
floor and the verdict "unresolved". Settle those with paired trials.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from statistics import median
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from benchmarks import bench_pcc_user as user
from benchmarks.python import feature_costs
from benchmarks.python.self_hosted import PROGRAMS, SCENARIOS
from scripts import linux_program
from scripts.pcc_optimization_opportunities import require
from scripts.pcc_optimization_trials import sha

REPORT = "pcc.instruction_report.v1"
BASELINE = "pcc.instruction_baseline.v1"
BASELINES = ROOT / "benchmarks" / "baselines"
# Six stable programs moved by at most 0.9% between an ordinary and an
# overloaded host. Twice the observed spreads covers each of the eight.
FLOOR_PCT = 1.0
RESOLVED_PCT = 5.0
MIN_LAUNCHES = 5
# The second one only shows whether the program itself does the same again.
MIN_SIMULATED = 2


def host():
    """System, what else the counts depend on, and machine.

    A hardware count can move with the kernel. A simulated one never sees the
    kernel. Another version of the simulator is another counter.
    """
    system = os.uname()
    counter = system.release
    if sys.platform == "linux" and not linux_program.has_counter():
        counter = linux_program.simulator()
    return [sys.platform, counter, system.machine]


def simulated(machine):
    return machine[1].startswith("cachegrind-")


def least_launches(machine):
    return MIN_SIMULATED if simulated(machine) else MIN_LAUNCHES


def baseline_path(machine):
    return BASELINES / f"programs-{machine[0]}-{machine[2]}{'-cachegrind' if simulated(machine) else ''}.json"


def spread(samples):
    return 100 * (max(samples) - min(samples)) / median(samples)


def _samples(row, machine):
    values = row["instructions"]
    least = least_launches(machine)
    require(isinstance(values, list) and len(values) >= least
            and all(type(v) is int and v > 0 for v in values), f"need at least {least} instruction counts")
    return values


def compare(baseline, report):
    """Derive every verdict from the raw counts. A report carries none."""
    require(baseline["schema"] == BASELINE and report["schema"] == REPORT, "unknown schema")
    require(baseline["host"] == report["host"],
            f"different host: {baseline['host']} and {report['host']}. Measure the accepted revision here first")
    old, new = baseline["programs"], report["programs"]
    require(old.keys() <= new.keys(), f"missing programs: {sorted(old.keys() - new.keys())}")
    rows = {}
    for name, row in new.items():
        counts = _samples(row, report["host"])
        if name not in old:
            rows[name] = dict(verdict="new", change_pct=None, floor_pct=None)
            continue
        require(old[name]["program"] == row["program"], f"{name} is a different program now")
        before = _samples(old[name], baseline["host"])
        change = 100 * (median(counts) / median(before) - 1)
        floor = max(FLOOR_PCT, 2 * (spread(before) + spread(counts)))
        if abs(change) > floor:
            verdict = "regression" if change > 0 else "gain"
        else:
            verdict = "same" if floor <= RESOLVED_PCT else "unresolved"
        rows[name] = dict(verdict=verdict, change_pct=change, floor_pct=floor)
    return rows


def _entry(report, name):
    row = report["programs"][name]
    return dict(revision=report["revision"], program=row["program"], instructions=row["instructions"],
                cpython_instructions=row["cpython_instructions"])


def accept(baseline, report, *, because=None, rebase=None):
    """Move only what the evidence moves, and keep the reason for every loss."""
    require(report["schema"] == REPORT, "unknown schema")
    revision = report["revision"]
    require(revision is not None, "only a committed revision can become a baseline")
    if baseline is None:
        return dict(schema=BASELINE, host=report["host"], revision=revision, history=[],
                    programs={name: _entry(report, name) for name in report["programs"]})
    result = dict(baseline, revision=revision, history=list(baseline["history"]), programs=dict(baseline["programs"]))
    if rebase:
        # A new host or program resets the counts. Allowing that for other
        # code as well would hide whatever that code made slower.
        require(revision == baseline["revision"], f"rebase needs the accepted revision {baseline['revision']}")
        require(baseline["programs"].keys() <= report["programs"].keys(), "a rebase cannot drop a program")
        result.update(host=report["host"], programs={name: _entry(report, name) for name in report["programs"]})
        result["history"].append(dict(revision=revision, rebase=rebase))
        return result
    losses = {}
    for name, row in compare(baseline, report).items():
        if row["verdict"] in ("gain", "new", "regression"):
            result["programs"][name] = _entry(report, name)
        if row["verdict"] == "regression":
            losses[name] = round(row["change_pct"], 2)
    require(not losses or because, f"regressions need a reason: {losses}")
    if losses:
        result["history"].append(dict(revision=revision, accepted_losses_pct=losses, because=because))
    return result


def source_matches(root, revision):
    """Compare the compiler sources with the commit, without a checkout of it."""
    listing = subprocess.run(["git", "ls-tree", "-r", "-z", revision, "--", "pcc"], cwd=ROOT, check=True,
                             capture_output=True, text=True, timeout=60).stdout
    expected = {}
    for line in listing.split("\0"):
        if line:
            meta, path = line.split("\t", 1)
            if path.endswith(".py"):
                expected[path] = meta.split()[2]
    found = {}
    for path in (root / "pcc").rglob("*.py"):
        data = path.read_bytes()
        found[path.relative_to(root).as_posix()] = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    return expected == found


def _launch(command, env, folder, name, machine):
    if simulated(machine):
        return linux_program.simulated(command, env, folder, folder / (name + ".log"), 1800)
    metrics, output = user.measure(command, env, folder, name, 300)
    return metrics["instructions"], output


def _program(name, root, archive, out, launches, machine):
    folder = out / name
    (folder / "src").mkdir(parents=True)
    source = folder / "src" / (name + ".py")
    shutil.copyfile(SCENARIOS / source.name, source)
    digest = sha(source)
    image, _ = feature_costs.compile_program(
        folder / "pcc0", root, archive, [sys.executable, "-B", "-m", "pcc"], source, 300, host=True)
    image_digest = sha(image)
    env = user._program_environment(folder)
    reference, answer = _launch([sys.executable, "-I", "-B", str(source)], env, folder, "cpython", machine)
    counts = []
    # The first launch of a new image also pays for its signature check. The
    # simulator never counts the kernel.
    unpaid = 0 if simulated(machine) else 1
    for index in range(launches + unpaid):
        instructions, output = _launch([str(image)], env, folder, f"pcc-{index}", machine)
        require(output == answer and not output[1], f"{name} differs from CPython")
        counts.append(instructions)
    require(sha(source) == digest and sha(image) == image_digest, f"{name} changed during measurement")
    return dict(program=digest, image=image_digest, instructions=counts[unpaid:],
                cpython_instructions=reference)


def measure(root, archive, out, *, revision=None, launches=None, jobs=4):
    require(sys.platform in ("darwin", "linux"), "instruction counts of a whole process need macOS or Linux")
    machine = host()
    least = least_launches(machine)
    launches = least if launches is None else launches
    require(launches >= least and jobs > 0, f"need {least} launches and one job")
    require(revision is None or re.fullmatch(r"[0-9a-f]{40}", revision), "give the full commit id")
    require(revision is None or source_matches(root, revision), f"{root} is not the compiler of {revision}")
    archive_digest = sha(archive)
    out.mkdir(parents=True)
    with ThreadPoolExecutor(jobs) as pool:
        rows = pool.map(lambda name: _program(name, root, archive, out, launches, machine), PROGRAMS)
        programs = dict(zip(PROGRAMS, rows, strict=True))
    require(sha(archive) == archive_digest, "runtime archive changed during measurement")
    report = dict(schema=REPORT, host=machine, python=sys.version.split()[0], revision=revision,
                  runtime=archive_digest, programs=programs)
    _write(out / "report.json", report)
    return report


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def show(report, rows):
    print(f"{'program':16} {'instructions':>15} {'of CPython':>10} {'change':>9} {'floor':>8}  verdict")
    for name, row in rows.items():
        data = report["programs"][name]
        count = median(data["instructions"])
        change, floor = ("" if row[k] is None else f"{row[k]:{sign}.2f}%"
                         for k, sign in (("change_pct", "+"), ("floor_pct", "")))
        print(f"{name:16} {count:15,.0f} {count / data['cpython_instructions']:9.2f}x {change:>9} {floor:>8}"
              f"  {row['verdict']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("measure")
    run.add_argument("--source-root", type=Path, required=True)
    run.add_argument("--archive", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--revision", help="full commit id of the source root; needed to accept the report")
    run.add_argument("--launches", type=int, help="default: the least that the counter of this host needs")
    run.add_argument("--jobs", type=int, default=4)
    for name in ("check", "accept"):
        command = commands.add_parser(name)
        command.add_argument("report", type=Path)
        command.add_argument("--baseline", type=Path, help="default: benchmarks/baselines for this host")
    reasons = command.add_mutually_exclusive_group()
    reasons.add_argument("--because", help="why the reported regressions are worth their cost")
    reasons.add_argument("--rebase", help="why the accepted revision was measured again")
    args = parser.parse_args(argv)
    # Only a measured regression exits with 1. A missing file, a failed build
    # or a wrong answer must not look like one, and must not look like a pass.
    try:
        if args.command == "measure":
            report = measure(args.source_root.resolve(strict=True), args.archive.resolve(strict=True),
                             args.out.resolve(), revision=args.revision, launches=args.launches, jobs=args.jobs)
            show(report, {name: dict(verdict="measured", change_pct=None, floor_pct=None) for name in PROGRAMS})
            return 0
        report = json.loads(args.report.read_bytes())
        path = args.baseline or baseline_path(report["host"])
        baseline = json.loads(path.read_bytes()) if path.is_file() else None
        if args.command == "accept":
            _write(path, accept(baseline, report, because=args.because, rebase=args.rebase))
            print("accepted", report["revision"], "in", path)
            return 0
        require(baseline is not None, f"no baseline at {path}")
        rows = compare(baseline, report)
    except (KeyError, OSError, RuntimeError, TypeError, ValueError, subprocess.SubprocessError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 2
    show(report, rows)
    return int(any(row["verdict"] == "regression" for row in rows.values()))


if __name__ == "__main__":
    sys.exit(main())
