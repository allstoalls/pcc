"""Find where the native compiler is slower than CPython running the same compiler.

A measured pair of self builds runs one program, the compiler, on one input,
its own source: Stage1 under CPython and Stage2 as native code. A phase that
takes the native compiler longer than it takes CPython is compiled Python
losing to the interpreter on real work, and names where to look. This reads
a finished pair. It runs no compiler and is diagnostic: worker times overlap
in a stage, so no row is a share of elapsed time and none decides a trial.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import re

from scripts import pcc_candidates as candidates, pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import module_metrics, require, worker_window
from scripts.research import measure_bootstrap_pair as pair
from scripts.research.compare_stage1_modules import PREFIXES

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


_COARSE = "pcc coarse phase "
_REPORTS = (*PREFIXES.values(), _COARSE)
_CANCEL = re.compile(r"pcc frontend admission event=cancel .*? modules=\[([^\]]*)\]")
_MODULE = re.compile(r" module=(\S+)")


def settled(lines):
    """Drop what a cancelled worker reported before it was stopped.

    When memory runs short the coordinator stops a worker and starts its
    module again. Both attempts report under the name of the module, and only
    the one that retired compiled it. The admission events stay, so the time
    of the stopped attempt still counts as time the workers ran.
    """
    stopped = {}
    for number, line in enumerate(lines):
        found = _CANCEL.match(line)
        if found:
            for name in re.findall(r"'([^']+)'", found[1]):
                stopped[name] = number
    if not stopped:
        return lines
    kept = []
    for number, line in enumerate(lines):
        if line.startswith(_REPORTS):
            found = _MODULE.search(line)
            if found and stopped.get(found[1], -1) > number:
                continue
        kept.append(line)
    return kept


def coarse(lines):
    """Add up the receipts that the compiler writes inside a phase, by module.

    ``{(scope, parent, phase): {module: ns}}``. A receipt without a module
    belongs to the coordinator. Only complete receipts with a clock count.
    """
    totals = defaultdict(lambda: defaultdict(int))
    for line in lines:
        if not line.startswith(_COARSE):
            continue
        fields = dict(token.partition("=")[::2] for token in line[len(_COARSE):].split())
        if fields.get("event") != "complete" or fields.get("clock_ok") != "1" or not fields.get("duration_ns", "").isdigit():
            continue
        key = fields.get("scope", ""), fields.get("parent", ""), fields.get("phase", "")
        totals[key][fields.get("module", "")] += int(fields["duration_ns"])
    return totals


_TASK = re.compile(r"pcc frontend admission event=(start|retire) task=\d+ pid=(\d+) phase='codegen' "
                   r"indices=\[\d+\] modules=\['([^']+)'\] .*\bmonotonic_s=(\S+)")


def processes(lines):
    """How long the process that compiled each module ran, in ms, for workers of one module."""
    started, ran = {}, {}
    for line in lines:
        found = _TASK.match(line)
        if found:
            event, pid, module, stamp = found.groups()
            if event == "start":
                started[module, pid] = float(stamp)
            elif (module, pid) in started:
                ran[module] = 1000 * (float(stamp) - started[module, pid])
    return ran


def workers(log, count=None):
    """One stage: the phases of each module, the parts inside them and the worker processes."""
    lines = settled(log.read_text(encoding="utf-8").splitlines())
    if count is None:
        count = len({found[1] for line in lines if line.startswith(PREFIXES["phase"])
                     for found in [_MODULE.search(line)] if found})
    rows = module_metrics(lines, {}, count)
    require(rows and not any(row["route"] == "indexed-sidecar" and "backend_route" not in row
                             for row in rows.values()), "missing indexed backend timings")
    routes = Counter(row.get("backend_route", row["route"]) for row in rows.values())
    require(len(routes) == 1, "mixed worker routes")
    # The span between admission events: this log has no coordinator clock.
    window, _ = worker_window(lines, None, False, None)
    return rows, coarse(lines), outside(window, rows, processes(lines))


def passes(host, native):
    """Compare every timed part inside the phases, over the modules both stages timed.

    These receipts overlap their parents and each other, so they say where
    inside a phase the time goes and never add up to it. A part that only one
    stage reports keeps its time and has no ratio.
    """
    rows = []
    for key in sorted(host.keys() | native.keys()):
        a, b = host.get(key, {}), native.get(key, {})
        shared = a.keys() & b.keys()
        if shared:
            fast, slow = sum(a[m] for m in shared) / 1e6, sum(b[m] for m in shared) / 1e6
        else:
            fast = sum(a.values()) / 1e6 if a else None
            slow = sum(b.values()) / 1e6 if b else None
        rows.append(dict(scope=key[0], parent=key[1], phase=key[2], modules=len(shared or a or b),
                         host_ms=fast, native_ms=slow,
                         ratio=slow / fast if fast and slow is not None else None,
                         excess_ms=None if fast is None or slow is None else slow - fast))
    rows.sort(key=lambda r: (-(r["host_ms"] if r["native_ms"] is None else r["native_ms"]), r["scope"], r["phase"]))
    return rows


def outside(window, rows, ran=None):
    """What the worker processes of one stage spend outside every timed phase.

    A worker is a process of its own: it starts, loads the compiler, reads
    its inputs and ends. The admission events bound each one, the phases time
    the compilation inside, and the rest is what the split into processes
    costs. ``None`` when the log carries no admission events.

    Where one process compiles one module, ``ran`` gives its time and the
    tenth percentile of what each spends outside the phases is the floor
    that every process pays, however little it compiles. ``floor_total_ms``
    is what starting the compiler once would save at most.
    """
    if not window:
        return None
    tasks = window["attempts"].get("retire", 0)
    require(tasks > 0, "no worker finished")
    timed = sum(row.get(phase + "_ms") or 0 for row in rows.values() for phase in PHASES)
    elapsed = window["worker_elapsed_sum_ms"]
    result = dict(tasks=tasks, stopped=window["attempts"].get("cancel", 0), elapsed_ms=elapsed, timed_ms=timed,
                  outside_ms=elapsed - timed, outside_per_task_ms=(elapsed - timed) / tasks,
                  span_ms=window["span_ms"], floor_ms=None, floor_total_ms=None)
    if ran and ran.keys() == rows.keys() and tasks == len(rows):
        spare = sorted(ran[name] - sum(row.get(phase + "_ms") or 0 for phase in PHASES)
                       for name, row in rows.items())
        result["floor_ms"] = spare[len(spare) // 10]
        result["floor_total_ms"] = result["floor_ms"] * tasks
    return result


def stage(log):
    """One stage alone: what its workers spent on each phase and outside all of them.

    For a build that has no partner to compare with, such as a first stage
    whose second stage did not run. Shares are of the time the worker
    processes ran, which overlaps in a stage and is no elapsed time.
    """
    rows, inside, processes_ = workers(log)
    require(processes_ is not None, "the log has no admission events")
    table = []
    for phase in PHASES:
        values = [row[phase + "_ms"] for row in rows.values() if row.get(phase + "_ms") is not None]
        if values:
            table.append(dict(phase=phase, ms=sum(values), modules=len(values),
                              share_pct=100 * sum(values) / processes_["elapsed_ms"]))
    table.sort(key=lambda row: (-row["ms"], row["phase"]))
    route = next(iter(rows.values()))
    result = dict(schema=SCHEMA, modules=len(rows), route=route.get("backend_route", route["route"]),
                  phases=table, workers=processes_, inside=passes(inside, {}))
    result["digest"] = trials.digest(result)
    return result


def show_stage(result):
    row = result["workers"]
    print(f'{result["modules"]} modules by {result["route"]}. {row["tasks"]} worker processes ran '
          f'{row["elapsed_ms"] / 1000:.0f} s in {row["span_ms"] / 1000:.0f} s.',
          f'{row["stopped"]} were stopped and started again.' if row["stopped"] else "")
    print(f'Outside the timed phases: {row["outside_ms"] / 1000:.0f} s, '
          f'{100 * row["outside_ms"] / row["elapsed_ms"]:.1f}% of that time, {row["outside_per_task_ms"]:.0f} ms a process.')
    if row["floor_ms"] is not None:
        print(f'Every process pays at least {row["floor_ms"]:.0f} ms of it: {row["floor_total_ms"] / 1000:.0f} s, '
              f'{100 * row["floor_total_ms"] / row["elapsed_ms"]:.1f}% of the time the workers ran.')
    for line in result["phases"]:
        print(f'{line["phase"]:24}', f'{line["ms"] / 1000:8.1f} s', f'{line["share_pct"]:5.1f}%')
    print("Inside the phases, overlapping their parents:")
    for line in result["inside"][:result.get("shown_inside", 16)]:
        print(f'  {line["parent"] + "/" + line["phase"]:58}', f'{line["host_ms"] / 1000:8.1f} s')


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
    logs = [run / "images" / f"stage{n}.compile-process" / "target.stderr" for n in (1, 2)]
    (host, inside_host, first_workers), (native, inside_native, second_workers) = [
        workers(log, count) for log in logs]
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
        inside=passes(inside_host, inside_native),
        workers=dict(stage1=first_workers, stage2=second_workers),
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
    for name, row in result["workers"].items():
        if row:
            print(f'{name}: {row["tasks"]} worker processes ran {row["elapsed_ms"] / 1000:.0f} s, '
                  f'{row["outside_ms"] / 1000:.0f} s of it outside the timed phases '
                  f'({row["outside_per_task_ms"]:.0f} ms a process).',
                  f'{row["stopped"]} were stopped and started again.' if row["stopped"] else "")
    print("Inside the phases, overlapping their parents:")
    for row in result["inside"][:result.get("shown_inside", 16)]:
        ratio = "one stage only" if row["ratio"] is None else f'{row["ratio"]:.2f}x'
        print(f'  {row["parent"] + "/" + row["phase"]:58}', f'{ratio:>14}',
              f'{(row["native_ms"] or 0) / 1000:8.1f} s native',
              "" if row["host_ms"] is None else f'{row["host_ms"] / 1000:8.1f} s CPython')


def register(commands):
    from pathlib import Path

    parser = commands.add_parser("stages", help="rank the phases where native Stage2 loses to Stage1 under CPython")
    parser.add_argument("directory", type=Path, nargs="?", help="a measured pair of self builds")
    parser.add_argument("--log", type=Path, help="the worker log of one stage alone, in place of a pair")
    parser.add_argument("--sample", type=int, help="observation number; the last eligible one by default")
    parser.add_argument("--top", type=int, default=8, help="modules to list for each of the first phases")
    parser.add_argument("--output", type=Path, help="write the survey here")
    parser.set_defaults(action=_run)


def _run(args):
    require((args.directory is None) != (args.log is None), "give a measured pair or --log, not both")
    result = stage(args.log.resolve(strict=True)) if args.log else survey(args.directory, args.sample, args.top)
    if args.output:
        trials._save(args.output, result)
    (show_stage if args.log else show)(result)
