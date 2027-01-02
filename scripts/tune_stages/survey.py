"""Find where the native compiler is slower than CPython running the same compiler.

A measured pair of self builds runs one program, the compiler, on one input,
its own source: Stage1 under CPython and Stage2 as native code. A phase that
takes the native compiler longer than it takes CPython is compiled Python
losing to the interpreter on real work, and names where to look. This reads
a finished pair. It runs no compiler and is diagnostic: worker times overlap
in a stage, so no row is a share of elapsed time and none decides a trial.
"""
from __future__ import annotations

from collections import defaultdict
import json
import re

from scripts import pcc_candidates as candidates, pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require
from scripts.research import measure_bootstrap_pair as pair
from scripts.research.compare_bootstrap_workers import read_workers

SCHEMA = "pcc.tune.stages.v1"
# What one module passes through, in order. Both stages time each part, and no
# part contains another: the inclusive backend timer and the capture inside
# code generation are left out so that the rows can be added.
PHASES = ("manifest_read", "export_view", "parse", "infer", "frontend_generate", "decode",
          "prepare_verify", "prepare_layout", "stackmap_plan", "function_emit_inclusive",
          "backend_finalize", "object_encode", "object_write")
# Stage2 hands the IR of a module from one process to the next. Stage1 keeps
# it in one process, so these parts have no counterpart there.
NATIVE_ONLY = ("decode",)
_NAME = re.compile(r"(?<![\w.])stage2\.([a-z_]+)")


def phases(host, native):
    """Add up every phase over the modules, and say how the native compiler compares.

    ``ratio`` is native time over CPython time, so above one the native
    compiler loses. ``excess_ms`` is what it loses, or all of the time of a
    part that only the native route has.
    """
    require(host.keys() == native.keys() and host, "the stages compiled different modules")
    rows = []
    for phase in PHASES:
        key = phase + "_ms"
        a = [row[key] for row in host.values() if row.get(key) is not None]
        b = [row[key] for row in native.values() if row.get(key) is not None]
        if phase in NATIVE_ONLY:
            require(not a, f"{phase} has a host timer now, compare it")
            a = None
        elif len(a) != len(host) or len(b) != len(native):
            # A timer that one stage lacks for some modules cannot be compared.
            continue
        if not b:
            continue
        slow = sum(b)
        fast = None if a is None else sum(a)
        rows.append(dict(phase=phase, host_ms=fast, native_ms=slow,
                         ratio=None if not fast else slow / fast,
                         excess_ms=slow if fast is None else slow - fast))
    require(rows, "no phase was timed in both stages")
    total = sum(row["native_ms"] for row in rows)
    for row in rows:
        row["native_share_pct"] = 100 * row["native_ms"] / total
    return rows


def memory(records):
    """Index the recorded ideas by the phase they name as ``stage2.<phase>``."""
    index = defaultdict(list)
    for slug, record in sorted(records.items()):
        texts = [attempt["workload"] for attempt in record["attempts"]]
        measured = {name for text in texts for name in _NAME.findall(text)}
        ceiling = record.get("ceiling") or {}
        named = measured | set(_NAME.findall(record.get("next", "") + " " + ceiling.get("workload", "")))
        for name in sorted(named):
            index[name].append(dict(idea=slug, status=record["status"], tried=name in measured,
                                    reason=record.get("reason"), reopen=record.get("reopen_when"),
                                    next=record.get("next")))
    return index


def rank(rows, ledger):
    """Order the phases by what the native compiler still loses on them.

    A phase in which it is slower than CPython comes first, by the time lost.
    The others follow by how far they are from the best ratio that any phase
    of this same build reached: what native code already does somewhere is
    the nearest thing to a proven target. Every idea that was measured on a
    phase halves its weight, so the queue moves on to the others first.
    """
    fair = [row["ratio"] for row in rows if row["ratio"] is not None and row["native_share_pct"] >= 2]
    # Parity with CPython is the least any phase has to reach.
    best = min([1.0, *fair])
    queue = []
    for row in rows:
        history = ledger.get(row["phase"], [])
        behind = row["excess_ms"] > 0
        short = row["native_ms"] if row["host_ms"] is None else row["native_ms"] - best * row["host_ms"]
        if short <= 0 and not behind:
            continue
        tried = sum(idea["tried"] for idea in history)
        unfinished = any(idea["status"] == "open" for idea in history)
        queue.append(dict(row, behind=behind, short_of_best_ms=short, prior=history,
                          weight=(row["excess_ms"] if behind else short) / 2 ** tried,
                          action="resume" if unfinished else "profile"))
    queue.sort(key=lambda r: (not r["behind"], -r["weight"], r["phase"]))
    return best, queue


def modules(host, native, phase, top):
    """The modules that show a phase most, as inputs for a replay and a sample."""
    key = phase + "_ms"
    rows = []
    for name, slow in native.items():
        fast = host[name].get(key)
        if slow.get(key) is None or (fast is None and phase not in NATIVE_ONLY):
            continue
        rows.append(dict(module=name, index=slow["index"], host_ms=fast, native_ms=slow[key],
                         excess_ms=slow[key] - (fast or 0), instructions=slow["instructions"]))
    rows.sort(key=lambda r: (-r["excess_ms"], r["module"]))
    return rows[:top]


def _stage(row):
    return {key: row[key] for key in ("wall_ms", "compile_ms", "checks_ms", "compile_cpu_ms",
                                      "compile_tree_rss_bytes", "modules")}


def survey(directory, sample=None, top=8):
    """Read one observation of a reviewed pair. The review rechecks every run first."""
    require(top > 0, "need a positive number of modules")
    directory = directory.resolve(strict=True)
    checked = pair.review(directory)
    rows = {row["sample"]: row for row in checked["samples"]}
    if sample is None:
        # Prefer the last observation that may speak about time.
        eligible = [number for number, row in rows.items() if row["eligible"]]
        sample = max(eligible or rows)
    require(sample in rows, f"no observation {sample}")
    run = directory / f"pair-{sample}"
    report = json.loads((run / "pair.json").read_bytes())
    count = report["stage1"]["modules"]
    (_, host), (_, native) = [read_workers(run / "images" / f"stage{n}.compile-process" / "target.stderr",
                                           count, width=6) for n in (1, 2)]
    table = phases(host, native)
    best, queue = rank(table, memory(candidates.load()))
    first, second = _stage(report["stage1"]), _stage(report["stage2"])
    result = dict(
        schema=SCHEMA, revision=checked["inputs"]["revision"], identity=checked["identity"],
        sample=sample, pair_sha256=rows[sample]["pair_sha256"],
        timing_eligible=rows[sample]["eligible"], load_status=rows[sample]["load_status"],
        stage1=first, stage2=second,
        gap=dict(wall_ms=second["wall_ms"] - first["wall_ms"],
                 compile_ms=second["compile_ms"] - first["compile_ms"],
                 compile_cpu_ms=second["compile_cpu_ms"] - first["compile_cpu_ms"],
                 cpu_ratio=second["compile_cpu_ms"] / first["compile_cpu_ms"]),
        phases=table, best_ratio=best, ranking=queue,
        next=queue[0]["phase"] if queue else None,
        modules={row["phase"]: modules(host, native, row["phase"], top) for row in queue[:4]},
    )
    result["digest"] = trials.digest(result)
    return result


def show(result):
    first, second, gap = result["stage1"], result["stage2"], result["gap"]
    print(result["revision"], f'{first["modules"]} modules, observation {result["sample"]}.',
          "Timing eligible." if result["timing_eligible"] else f'Host {result["load_status"]}: diagnostic only.')
    print(f'Stage1 {first["wall_ms"] / 1000:.1f} s, Stage2 {second["wall_ms"] / 1000:.1f} s '
          f'({gap["wall_ms"] / 1000:+.1f} s). Compile CPU {first["compile_cpu_ms"] / 1000:.0f} s under CPython, '
          f'{second["compile_cpu_ms"] / 1000:.0f} s native ({gap["cpu_ratio"]:.2f}x).')
    print("Next phase:", result["next"] or "none", f'(best ratio of this build {result["best_ratio"]:.2f}x)')
    for row in result["ranking"]:
        ratio = "native only" if row["ratio"] is None else f'{row["ratio"]:.2f}x'
        print("behind CPython" if row["behind"] else "short of best ", f'{row["phase"]:24}', f'{ratio:>11}',
              f'{row["native_ms"] / 1000:8.1f} s native', f'{row["excess_ms"] / 1000:+8.1f} s',
              *(f'[{idea["status"]} {idea["idea"]}]' for idea in row["prior"]))
    for phase, rows in result["modules"].items():
        print(phase + ":", ", ".join(f'{row["module"].rsplit(".", 1)[-1]} {row["excess_ms"] / 1000:+.1f} s'
                                     for row in rows[:5]))


def register(commands):
    from pathlib import Path

    parser = commands.add_parser("stages", help="rank the phases where native Stage2 loses to Stage1 under CPython")
    parser.add_argument("directory", type=Path, help="a measured pair of self builds")
    parser.add_argument("--sample", type=int, help="observation number; the last eligible one by default")
    parser.add_argument("--top", type=int, default=8, help="modules to list for each of the first phases")
    parser.add_argument("--output", type=Path, help="write the survey here")
    parser.set_defaults(action=_run)


def _run(args):
    result = survey(args.directory, args.sample, args.top)
    if args.output:
        trials._save(args.output, result)
    show(result)
