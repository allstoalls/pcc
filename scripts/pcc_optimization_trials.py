#!/usr/bin/env python3
"""Run and recheck a predeclared experiment on trusted, prebuilt alternatives.

Only the caller supplies executable inputs. A saved report contains data,
never commands or paths to execute. Use the tree guard around live trials.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
from statistics import median
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from scripts import paired_verdict, pcc_candidates, pcc_perf as perf, perf_host_load as host
from scripts.file_lock import exclusive_file_lock, performance_lock_path, try_exclusive_file_lock
from scripts.pcc_optimization_opportunities import duration, require

SCHEMA = "pcc.optimization_trials.v1"
STOPPED = "pcc.optimization_stopped.v1"
MAX_WAIT_SECONDS = 30 * 60
# With nobody building, a host this long without a quiet window is a desktop
# in use. Stop then and resume later.
IDLE_LIMIT = 5 * 60
ARMS = ("base", "trial", "control")
# Primary metric first. A reference never replaces the duplicate base.
# Combining two worker lifetimes changes the largest individual process
# even if the stage uses less memory. Only the tree peak can veto on RSS.
COMPILATIONS = ("emit", "application", "frontend", "codegen", "pool")
# Execution of a checked expression uses the same rotating three arms and
# discarded warmup as compilations, without the compiler RSS objective.
THREE_ARMS = (*COMPILATIONS, "expression")
COMPILER_MEMORY_POLICY = "tree-rss-v1"
COMPILE_METRICS = ("elapsed_s", "cpu_s", "instructions", "max_rss_bytes")
METRICS = {
    "expression": ("elapsed_ns_16n", "elapsed_ns_4n", "elapsed_ns_n"),
    "emit": COMPILE_METRICS,
    "codegen": COMPILE_METRICS,
    "pool": (*COMPILE_METRICS, "tree_rss_bytes"),
    "application": (*COMPILE_METRICS, "tree_rss_bytes"),
    "frontend": (*COMPILE_METRICS, "tree_rss_bytes"),
    "handler": ("qps", "cpu_us", "peak_rss_bytes", "latency_p99_ms"),
    "processes": ("qps",),
    "http": ("qps", "cpu_us", "p99_us_max", "rss_kb_at_end"),
}


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _positive(value):
    require(type(value) in (float, int) and math.isfinite(value) and value > 0, "invalid measurement")
    return value


def order(case, index):
    names = ["base", "trial"] if index % 2 == 0 else ["trial", "base"]
    names.insert(index % 3, "control")
    if case not in THREE_ARMS:
        names.insert((index + 2) % 4, "reference")
    return names


def _score(rows, metric, policy=paired_verdict.POLICY):
    base, trial, control = [[r[arm][metric] for r in rows] for arm in ARMS]
    b, t, c = map(median, (base, trial, control))
    delta = 100 * (t / b - 1)
    noise = paired_verdict.noise_floor(
        100 * (c / b - 1), [100 * (z / x - 1) for x, z in zip(base, control)], policy)
    sign = 1 if metric == "qps" else -1
    wins = sum(sign * (y - x) > 0 for x, y in zip(base, trial))
    losses = sum(sign * (y - x) < 0 for x, y in zip(base, trial))
    return dict(base=b, trial=t, control=c, change_pct=delta, control_noise_pct=noise,
                wins=wins, losses=losses,
                verdict=paired_verdict.decide(sign * delta, noise, len(rows), wins, losses, policy))


def progress(rows, metric, pairs):
    """Only complete, eligible pairs enter this calculation. Never elect early."""
    require(0 < len(rows) <= pairs, "invalid progress count")
    stats = _score(rows, metric)
    remaining = pairs - len(rows)
    needed = paired_verdict.required_wins(pairs)
    possible = stats["wins"] + remaining
    reason = None
    if remaining and possible < needed:
        reason = "insufficient_possible_wins"
    elif remaining:
        # A large reversal merits diagnosis even before a second loss.
        # This can only defer a trial. It is never evidence of a slowdown.
        cost = stats["change_pct"] * (-1 if metric == "qps" else 1)
        if cost > max(10, 2 * stats["control_noise_pct"]):
            reason = "adverse_trend"
    return dict(metric=metric, completed=len(rows), remaining=remaining, required=needed,
                wins=stats["wins"], possible=possible, change_pct=stats["change_pct"],
                control_noise_pct=stats["control_noise_pct"], reason=reason)


def alert(out, reason, **details):
    event = dict(reason=reason, **details)
    with (out / "alerts.jsonl").open("a") as stream:
        print(canonical(event), file=stream, flush=True)
    print("PCC Tune:", canonical(event), file=sys.stderr, flush=True)


def stopped(out, plan, attempts, reason, **details):
    """Persist an incomplete experiment separately from selectable reports."""
    result = dict(status="stopped", eligible=False, reason=reason, **details)
    report = dict(schema=STOPPED, plan=plan, attempts=attempts, result=result,
                  evidence_sha256=digest([plan, attempts, result]))
    _save(out / "stopped.json", report)
    alert(out, reason, receipt=str(out / "stopped.json"), **details)
    return report


def mechanism_check(expected, values):
    """A probe can return a hypothesis for diagnosis, never accept it."""
    require(set(values) == set(ARMS) and all(type(v) is int and v >= 0 for v in values.values()),
            "expected three nonnegative mechanism counts")
    direction = expected["direction"]
    require(direction in ("decrease", "increase"), "invalid mechanism direction")
    a, b = values["base"], values["control"]
    opposite = values["trial"] > max(a, b) if direction == "decrease" else values["trial"] < min(a, b)
    return dict(expected=expected, values=values, opposite=opposite)


def _check_work(plan, arm, row):
    case = plan["case"]
    if case in ("application", "frontend", "pool"):
        peak = row.get("tree_rss_bytes")
        limit = plan.get("rss_limit")
        require(type(peak) is int and type(limit) is int and 0 < peak <= limit,
                "invalid compiler process-tree peak or limit")
    if case == "pool":
        direct = arm == "trial"
        objects = plan["objects"]
        n = len(objects)
        arms = plan["arms"]
        base, control, trial = [arms[k] for k in ("base", "control", "trial")]
        require(base["image"] != control["image"] and base["sha256"] == control["sha256"]
                and base["mode"] == control["mode"] == "1"
                and ((trial["mode"] == "0" and trial["sha256"] == base["sha256"])
                     or (trial["mode"] == "with-pco" and trial["sha256"] != base["sha256"])),
                "invalid pool compiler or policy")
        require(n and row["direct"] is direct and row["fallback_records"] == 0
                and row["pidx"] == ({} if arms[arm]["mode"] == "0" else plan["pidx"])
                and objects.keys() == plan["pidx"].keys()
                and all(re.fullmatch(r"[0-9a-f]{64}", digest)
                        for mapping in (objects, plan["pidx"]) for digest in mapping.values()),
                "worker pool outputs or route differ")
        window = row["window"]
        launches = n if direct else 2 * n
        require(window["attempts"] == {"retire": launches}
                and window["capacity"]["width"] == plan["workers"]
                and window["capacity"]["launches"] == launches,
                "worker pool admission differs")
    if case == "frontend":
        work = row["objects"]
        require(type(work.get("modules")) is int and work["modules"] > 0
                and all(isinstance(work.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", work[k])
                        for k in ("ast", "exports", "jobs", "replacements")),
                "incomplete frontend handoff")
    if case == "codegen":
        runs = row["runs"]
        require(runs and all(item["direct"] is False and len(item["phases"]) == 2 for item in runs)
                and [[r["module"], r["pidx"], r["pco"]] for r in runs] == row["objects"],
                "incomplete deferred worker comparison")
        for key in COMPILE_METRICS:
            aggregate = max if key == "max_rss_bytes" else sum
            values = [phase[key] for run in runs for phase in run["phases"]]
            # Darwin time can round one short phase down to 0.00 CPU seconds.
            require(all(type(v) in (int, float) and math.isfinite(v)
                        and (v >= 0 if key == "cpu_s" else v > 0) for v in values)
                    and row[key] == aggregate(values),
                    "worker totals differ")
    if case == "application":
        answer = row.get("answer")
        require(isinstance(answer, str) and re.fullmatch(r"[0-9a-f]{64}", answer),
                "invalid application answer")
    for key in (("qps",) if arm == "reference" else plan.get("metrics", METRICS[case])):
        _positive(row[key])
    if case == "expression":
        images = plan["arms"]
        require(set(images) == set(ARMS) and images["base"] == images["control"]
                and images["trial"] != images["base"]
                and row["images"] == images[arm] and row["answers"] == plan["answers"]
                and set(row["images"]) == set(row["answers"]) == set(METRICS[case])
                and all(re.fullmatch(r"[0-9a-f]{64}", value) for value in row["images"].values())
                and row["exit_codes"] == [0, 0, 0], "expression work differs")
    elif case in ("handler", "processes"):
        require(row["requests"] == plan["rounds"] * 100, "handler work differs")
    elif case == "http":
        # One receipt per load generator. Check counts even on a busy run.
        clients = row["clients"]
        wall = _positive(row["wall_s"])
        require(len(clients) == 4
                and all(len(client) == 6 and all(type(value) is int for value in client)
                        for client in clients)
                and sum(c[0] for c in clients) == row["requests"]
                and all(n == checked and n > 0 and errors == 0 and 0 <= p50 <= p99
                        and plan["rounds"] * .95 < us / 1e6 < plan["rounds"] + 1
                        and us / 1e6 <= wall
                        for n, us, checked, errors, p50, p99 in clients)
                and row["p99_us_max"] == max(client[-1] for client in clients)
                and math.isclose(row["qps"], row["requests"] / wall),
                "HTTP work, latency or response differs")
    else:
        require(row["objects"] == plan["objects"], "emitted object set differs")


def objectives(case, *, counted):
    """Most virtual Linux machines count no instructions. The other metrics decide there."""
    return [key for key in METRICS[case] if counted or key != "instructions"]


def evaluate(plan, attempts):
    """Derive eligibility and selection again. No stored verdict is trusted."""
    case = plan["case"]
    pairs = plan["pairs"]
    require(case in METRICS and type(pairs) is int and pairs >= 5, "need at least five pairs")
    counted = "instructions" in plan["metrics"] or not plan.get("platform", "").startswith("Linux")
    require(plan["metrics"] == objectives(case, counted=counted), "objective changed")
    if case in COMPILATIONS:
        require(plan.get("memory_policy") == COMPILER_MEMORY_POLICY,
                "compiler memory policy changed, remeasure the original workload")
    require(type(plan["rounds"]) is int and plan["rounds"] > 0, "invalid work size")
    accepted = []
    answer = None
    for item in attempts:
        index = len(accepted)
        expected = order(case, index)
        require(index < pairs and item["pair"] == index, "unexpected pair")
        rows = item["rows"]
        require(item["order"] == expected[:len(rows)] and set(item["order"]) == set(rows),
                "missing, duplicate or out-of-order arm")
        for arm, row in rows.items():
            _check_work(plan, arm, row)
            if case == "application":
                if answer is None:
                    answer = row["answer"]
                require(row["answer"] == answer, "application output differs")
        pre = item["preflight"]
        require(len(pre) == 3 and all(type(v) in (int, float) and 0 <= v < 15 for v in pre),
                "missing quiet preflight")
        samples = item["load"]
        require(len(samples) == len(rows) and samples, "missing CPU observation")
        busy = False
        for arm, sample in zip(item["order"], samples):
            require(not busy and sample["case"] == arm, "invalid CPU window order")
            cpu = sample["background_percent"]
            if cpu is not None:
                require(type(cpu) in (int, float) and 0 <= cpu <= 100, "invalid background CPU")
            busy = cpu is None or cpu > 20
        if not busy:
            require(item["order"] == expected, "incomplete pair")
            accepted.append(rows)
    require(len(accepted) == pairs, "insufficient clean pairs")
    policy = paired_verdict.policy_of(plan)
    metrics = {key: _score(accepted, key, policy) for key in plan["metrics"]}
    losses = [key for key, value in metrics.items()
              if value["verdict"] == "loss" and key != "max_rss_bytes"]
    winner = metrics[METRICS[case][0]]["verdict"] == "gain" and not losses
    result = dict(selected="trial" if winner else "base", regressions=losses, metrics=metrics,
                  pairs=pairs, excluded=len(attempts) - pairs)
    if case not in THREE_ARMS:
        ratios = [row["trial"]["qps"] / row["reference"]["qps"] for row in accepted]
        result["reference"] = dict(qps=median(row["reference"]["qps"] for row in accepted),
                                   median_ratio=median(ratios), wins=sum(r > 1 for r in ratios))
    return result


def audit(report):
    require(report["schema"] == SCHEMA, "unknown trial schema")
    plan, attempts = report["plan"], report["attempts"]
    require(report["evidence_sha256"] == digest([plan, attempts]), "trial evidence changed")
    checked = evaluate(plan, attempts)
    require(canonical(report["result"]) == canonical(checked), "selection differs")
    return checked


def choose(reports):
    """Rank alternatives to one frozen base. Ties keep the base."""
    require(len(reports) >= 2, "need at least two alternatives")
    reference = None
    choices = {}
    seen = set()
    for report in reports:
        result = audit(report)
        plan = report["plan"]
        factor = plan["factor"]
        trial = digest(plan["arms"]["trial"])
        require(factor not in choices and trial not in seen, "duplicate alternative")
        seen.add(trial)
        # Only trial identity, hypothesis, its ceiling and changed source paths can vary.
        shared = {k: v for k, v in plan.items() if k not in ("factor", "ceiling", "arms", "changed_files")}
        shared["arms"] = {k: v for k, v in plan["arms"].items() if k != "trial"}
        if reference is None:
            reference = canonical(shared)
        require(reference == canonical(shared), "incompatible workload, policy or baseline")
        primary = plan["metrics"][0]
        stats = result["metrics"][primary]
        change = stats["change_pct"] * (1 if primary == "qps" else -1)
        margin = change - stats["control_noise_pct"] if result["selected"] == "trial" else None
        choices[factor] = dict(margin_pct=margin, evidence=report["evidence_sha256"], trial=trial)
    eligible = sorted((v["margin_pct"], k) for k, v in choices.items() if v["margin_pct"] is not None)
    unique = eligible and (len(eligible) == 1 or eligible[-1][0] > eligible[-2][0])
    return dict(selected_factor=eligible[-1][1] if unique else None, alternatives=choices)


def _quiet(deadline):
    streak = []
    observations = []
    best = 0
    while len(streak) < 3:
        if time.monotonic() + 1 > deadline:
            error = TimeoutError("no quiet window before deadline")
            error.observations = dict(seconds=len(observations), longest_quiet_streak=best,
                                      minimum=min(observations, default=None),
                                      median=median(observations) if observations else None)
            raise error
        before = host.sample()
        time.sleep(1)
        v = host.window(before, host.sample(), os.cpu_count())["background_percent"]
        require(v is not None, "background CPU unavailable")
        observations.append(v)
        streak = streak + [v] if v < 15 else []
        best = max(best, len(streak))
    return streak


def check_outer_lock():
    """Refuse to wait for a lock that a parent of this process holds."""
    try:
        owner = json.loads(performance_lock_path(ROOT).read_bytes())
    except (OSError, ValueError):
        return
    pid = os.getpid()
    while owner.get("active") and pid > 1:
        pid = int(subprocess.check_output(["ps", "-o", "ppid=", "-p", str(pid)]))
        require(pid != owner["pid"], "this trial takes the performance lock for each group, "
                                     "start its guard with --no-performance-lock")


@contextlib.contextmanager
def performance_lock():
    """Wait for other builds, then hold the shared lock."""
    check_outer_lock()
    with exclusive_file_lock(performance_lock_path(ROOT)):
        yield


def _building():
    with try_exclusive_file_lock(performance_lock_path(ROOT)) as free:
        return not free


class Admission:
    """Preserve the caller's deadline and limit cumulative quiet waits per trial."""

    def __init__(self, timeout):
        self.deadline = time.monotonic() + timeout
        self.remaining = MAX_WAIT_SECONDS
        self.consecutive = 0
        self.previous = None

    def quiet(self, limit=MAX_WAIT_SECONDS):
        start = time.monotonic()
        try:
            return _quiet(min(self.deadline, start + self.remaining, start + limit))
        finally:
            self.remaining = max(0, self.remaining - (time.monotonic() - start))

    @contextlib.contextmanager
    def turn(self, *, quiet=True):
        """Hold the lock for one group of launches and yield its quiet samples.

        The wait for a quiet host holds nothing, so other sessions can build.
        """
        if not quiet:
            asked = time.monotonic()
            with performance_lock():
                self.deadline += time.monotonic() - asked
                yield []
            return
        while True:
            building = _building()
            try:
                samples = self.quiet(IDLE_LIMIT)
            except TimeoutError:
                left = min(self.remaining, self.deadline - time.monotonic())
                if left > 1 and (building or _building()):
                    continue
                raise
            with try_exclusive_file_lock(performance_lock_path(ROOT)) as held:
                if held:
                    yield samples
                    return

    def record(self, out, pair, cpu):
        require(cpu is None or type(cpu) in (float, int) and 0 <= cpu <= 100,
                "invalid background CPU")
        if cpu is not None and cpu <= 20:
            self.consecutive = 0
            return True
        reason = "missing_cpu" if cpu is None else "busy"
        self.consecutive = self.consecutive + 1 if self.previous == reason else 1
        self.previous = reason
        if self.consecutive == 3:
            alert(out, "repeated_exclusion", cause=reason, consecutive=3, pair=pair)
        return False


def _save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def run(args, identity, measure, *, on_accepted=None, probe=None):
    """Execute one factor with an immutable schedule and a separately supplied runner."""
    require(args.pairs >= 5 and args.rounds > 0 and args.timeout > 0 and args.factor.strip(),
            "need a named factor, positive work and time, and at least five pairs")
    inputs = identity()
    # The search for an arithmetic rule prices its proposals itself.
    ceiling = None if args.case == "expression" else pcc_candidates.admit(getattr(args, "idea", None))
    plan = dict(case=args.case, factor=args.factor, pairs=args.pairs, rounds=args.rounds,
                workers=args.workers, metrics=objectives(args.case, counted=getattr(args, "counted", True)),
                python=sys.version,
                platform=platform.platform(), cpus=os.cpu_count(),
                driver=[sha(__file__), sha(perf.__file__), sha(host.__file__), sha(paired_verdict.__file__)],
                verdict_policy=paired_verdict.POLICY, ceiling=ceiling, **inputs)
    if args.case in COMPILATIONS:
        plan["memory_policy"] = COMPILER_MEMORY_POLICY
    prior = None
    if args.replay:
        previous = json.loads(args.replay.read_bytes())
        prior = audit(previous)
        require(canonical(plan) == canonical(previous["plan"]), "replay input or policy differs")
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    _save(out / "plan.json", plan)
    attempts = []
    accepted = []
    admission = Admission(args.timeout)
    answer = None

    def stop(reason, **details):
        require(identity() == inputs, "inputs changed during experiment")
        return stopped(out, plan, attempts, reason, completed=len(accepted), **details)

    if probe is not None:
        # The structural check uses the same guard and identities as timing,
        # but never waits for quiet or contributes a pair.
        with try_exclusive_file_lock(performance_lock_path(ROOT)) as held:
            if held:
                observation = probe(out / "probe")
        if not held:
            return stop("probe_lock_busy")
        require(identity() == inputs, "inputs changed during probe")
        _save(out / "probe.json", observation)
        if observation.get("reason"):
            return stop(observation["reason"], probe=observation)
        check = mechanism_check(plan["mechanism"], observation["values"])
        if check["opposite"]:
            return stop("mechanism_reversed", mechanism=check)
    # The first complete compilation round primes file-system caches. Handlers and
    # servers do their own protocol-specific warmup inside each invocation.
    index = -1 if args.case in THREE_ARMS else 0
    number = 0
    while index < args.pairs:
        try:
            pre = admission.quiet()
        except TimeoutError:
            return stop("wait_limit", limit_seconds=min(args.timeout, MAX_WAIT_SECONDS))
        with try_exclusive_file_lock(performance_lock_path(ROOT)) as held:
            if not held:
                continue
            warmup = index < 0
            path = out / f"attempt-{number:04d}"
            number += 1
            path.mkdir()
            item = dict(pair=index, order=[], preflight=pre, rows={}, load=[])
            for arm in order(args.case, index):
                row, sample = measure(arm, path / arm)
                _check_work(plan, arm, row)
                if args.case == "application":
                    if answer is None:
                        answer = row["answer"]
                    require(answer == row["answer"], "application output differs")
                item["order"].append(arm)
                item["rows"][arm] = row
                item["load"].append(dict(sample, case=arm))
                value = sample["background_percent"]
                if value is None or value > 20:
                    break
            else:
                if not warmup and on_accepted is not None:
                    on_accepted(path, item)
                index += 1
        if not warmup:
            attempts.append(item)
        _save(path / "sample.json", item)
        if not admission.record(out, item["pair"], value):
            continue
        if not warmup:
            accepted.append(item["rows"])
            state = progress(accepted, plan["metrics"][0], args.pairs)
            _save(out / "progress.json", state)
            if state["reason"]:
                return stop(state["reason"], progress=state)
    require(identity() == inputs, "inputs changed during experiment")
    result = evaluate(plan, attempts)
    report = dict(schema=SCHEMA, plan=plan, attempts=attempts, result=result,
                  evidence_sha256=digest([plan, attempts]))
    if prior is not None:
        report["replay"] = dict(previous_sha256=previous["evidence_sha256"],
                                same_selection=result["selected"] == prior["selected"])
    _save(out / "report.json", report)
    return report


def common(parser):
    for arm in ARMS:
        parser.add_argument("--" + arm, required=True)
    parser.add_argument("--factor", required=True, help="one hypothesis to test")
    parser.add_argument("--idea", required=True, help="its candidate record, with the ceiling of what it can save")
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=1800, help="admission deadline in seconds")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--replay", type=Path, help="repeat a verified report with fresh observations")


def _paths(args):
    return {arm: Path(getattr(args, arm)).resolve(strict=True) for arm in ARMS}


def _handler(args):
    names = [getattr(args, arm) for arm in ARMS]
    require(all(name and name not in (".", "..") and Path(name).name == name for name in names),
            "expected sealed arm names")
    binaries = {arm: perf.binary_of(name) for arm, name in zip(ARMS, names)}
    require(len({(p.stat().st_dev, p.stat().st_ino) for p in binaries.values()}) == 3,
            "need three separate arms")

    def identity():
        programs = {}
        code = {}
        builds = {}
        for arm, binary in binaries.items():
            root = binary.parent
            source = json.loads((root / "source.json").read_bytes())
            build = json.loads((root / "build.json").read_bytes())
            smoke = [(r["program"], r["argv"]) for r in build["runs"]]
            expected = [(program, argv[1:]) for program in perf.PROGRAMS
                        for argv, _ in perf.smoke_cases(program, binary, ROOT / "benchmarks/handler")]
            require(build["complete"] is True and smoke == expected and not source.get("reference_runtime")
                    and not build.get("reference_runtime") and build["revision"] == source["revision"]
                    and build["runs"] and all(r["gc"] == 0 and r["code"] == 0 for r in build["runs"])
                    and sha(binary) == build["programs"]["native_stats"]["sha256"],
                    "incomplete, reference or modified arm")
            code[arm] = {k: v for k, v in source["files"].items() if k.startswith("pcc/")}
            programs[arm] = {str(p.relative_to(root / "programs")): sha(p)
                             for p in (root / "programs").rglob("*.py")}
            builds[arm] = dict(source=sha(root / "source.json"), build=sha(root / "build.json"),
                               revision=source["revision"], runtime=build["runtime_sha256"],
                               binary=sha(binary))
        require(programs["base"] == programs["trial"] == programs["control"]
                and programs["base"]["asyncio_stats.py"] == sha(perf.ASYNCIO_PROGRAM),
                "handler or reference inputs differ")
        require(code["base"] == code["control"] != code["trial"], "expected unchanged control and changed trial")
        changes = sorted(k for k in code["base"].keys() | code["trial"].keys()
                         if code["base"].get(k) != code["trial"].get(k))
        return dict(arms=builds, changed_files=changes, workload=digest(programs["base"]),
                    reference=sha(sys.executable), concurrency=100, gc=0)

    def measure(arm, path):
        before = host.sample()
        if arm == "reference":
            row = perf.asyncio_run(args.workers, args.rounds)
        elif args.case == "handler":
            row = perf.run_once(binaries[arm], 0, args.workers, args.rounds, latency_receipts=True)
        else:
            row = perf.native_process_run(binaries[arm], args.workers, args.rounds)
        return row, host.window(before, host.sample(), os.cpu_count())

    return run(args, identity, measure)


def fixed_modules(report):
    """Bind the complete Stage2 module inventory to a cold pair before selecting work."""
    require(report["schema"] == "pcc.optimization_opportunities.v1", "need M2 stage costs")
    first, second = report["stages"]
    fixed_pair(first, second, report["comparison"])
    actual = second["identity"]
    compiler = second["evidence_sha256"]["worker_compiler"]
    require(compiler == second["evidence_sha256"]["compiled_image"] == actual["image_sha256"],
            "worker identity differs from fixed point")
    rows = second["chained_emission"]["modules"]
    by_index = {duration(row, "index"): row for row in rows}
    require(len(by_index) == len(rows) == duration(actual, "multi_files")
            and set(by_index) == set(range(len(rows))) and len({r["module"] for r in rows}) == len(rows),
            "incomplete module inventory")
    return actual, by_index


def freeze_inputs(costs, objects, output, *, indices=None, top=6):
    """Copy exact PIDX bytes, including traceback paths, from a verified cold pair."""
    data = costs.read_bytes()
    actual, by_index = fixed_modules(json.loads(data))
    compiler = actual["image_sha256"]
    if indices is None:
        require(0 < top <= len(by_index), "invalid module count")
        indices = sorted(by_index, key=lambda i: (-duration(by_index[i], "backend_task_ms"), i))[:top]
    require(indices and len(set(indices)) == len(indices) and all(i in by_index for i in indices),
            "duplicate or unknown module")
    output.mkdir(parents=True, exist_ok=False)
    items = []
    for index in indices:
        row = by_index[index]
        stem = f"module_{index}.direct."
        src, obj = objects / (stem + "pidx"), objects / (stem + "pco")
        require(not src.is_symlink() and not obj.is_symlink()
                and src.is_file() and obj.is_file()
                and src.stat().st_size == duration(row, "pidx_bytes")
                and obj.stat().st_size == duration(row, "pco_bytes")
                and sha(obj) == row["pco_sha256"], "missing or different native object")
        copy = output / src.name
        shutil.copyfile(src, copy)
        with copy.open("rb") as stream:
            require(stream.readline(32) == b"PCCIDXMOD1\n" and sha(copy) == row["pidx_sha256"],
                    "missing or different indexed input")
        items.append(dict(index=index, module_name=row["module"], target=actual["target"],
                          path=copy.name, size_bytes=copy.stat().st_size, sha256=row["pidx_sha256"],
                          expected_artifact_sha256=row["pco_sha256"]))
    manifest = dict(schema="pcc.stage2-object-inputs.v1", items=items,
                    opportunities_sha256=hashlib.sha256(data).hexdigest(), baseline_compiler_sha256=compiler,
                    python_ir_passes=actual["python_ir_passes"])
    _save(output / "inputs.json", manifest)
    return manifest


def _emit(args):
    compilers = _paths(args)
    rank = ROOT / "scripts/pcc_emit_rank.py"
    require(len({(p.stat().st_dev, p.stat().st_ino) for p in compilers.values()}) == 3,
            "need independently supplied compilers")

    def identity():
        arms = {arm: sha(path) for arm, path in compilers.items()}
        require(arms["base"] == arms["control"] != arms["trial"], "compiler control differs")
        source = json.loads(args.inputs.read_bytes())
        require(source["schema"] == "pcc.stage2-object-inputs.v1", "wrong PIDX manifest")
        require(source.get("baseline_compiler_sha256", arms["base"]) == arms["base"],
                "frozen inputs belong to a different baseline compiler")
        objects = {}
        targets = set()
        for item in source["items"]:
            key = str(item["index"])
            path = args.inputs.parent / item["path"]
            target = item["target"]
            require(key not in objects and target and sha(path) == item["sha256"]
                    and path.stat().st_size == item["size_bytes"], "invalid PIDX input")
            objects[key] = item["expected_artifact_sha256"]
            require(len(objects[key]) == 64 and len(bytes.fromhex(objects[key])) == 32, "need expected PCO")
            targets.add(target)
        require(len(targets) == 1, "need a single target")
        return dict(arms=arms, inputs=sha(args.inputs), rank=sha(rank), target=targets.pop(), objects=objects)

    def measure(arm, path):
        before = host.sample()
        subprocess.run([sys.executable, str(rank), "--compiler", str(compilers[arm]),
                        "--input-manifest", str(args.inputs), "--output-dir", str(path),
                        "--input-format", "indexed-pco", "--lane", "all", "--jobs", str(args.workers),
                        "--timeout", "90", "--no-performance-lock"],
                       check=True, timeout=300, env=dict(os.environ, PCC_SOURCE_ROOT=str(ROOT),
                       PCC_SELF_BACKEND_OBJECT_CACHE_DIR=str(path.parent / (arm + "-cache"))))
        sample = host.window(before, host.sample(), os.cpu_count())
        row = json.loads((path / "manifest.json").read_bytes())
        items = row["items"]
        objects = {str(it["index"]): it["artifact_sha256"] for it in items}
        require(row["status"] == "COMPLETE" and row["compiler_sha256"] == sha(compilers[arm])
                and row["input_manifest_sha256"] == sha(args.inputs)
                and type(row.get("gc_backend")) is int and row["gc_backend"] == 0
                and len(objects) == len(items) == row["completed_count"] == row["selected_count"]
                and all(it["artifact_kind"] == "PCO" for it in items), "invalid emit receipt")
        metrics = {key: (max if key == "max_rss_bytes" else sum)(
            _positive(item["metrics"][key]) for item in items) for key in METRICS["emit"][1:]}
        return dict(objects=objects, receipt=sha(path / "manifest.json"),
                    elapsed_s=row["elapsed_s"], **metrics), sample

    def keep_manifests(path, item):
        # Expose just the clean triples to pcc_optimization_calibration.
        # Keep the complete worker outputs in their attempt directories.
        for ordinal, arm in enumerate(item["order"], start=3 * item["pair"]):
            folder = args.output / "runs" / f"{ordinal:03d}-{arm}"
            folder.mkdir(parents=True)
            dest = folder / "manifest.json"
            dest.write_bytes((path / arm / "manifest.json").read_bytes())
            require(sha(dest) == item["rows"][arm]["receipt"], "worker receipt changed")

    return run(args, identity, measure, on_accepted=keep_manifests)


def fixed_pair(first, second, comparison):
    a, b = first["identity"], second["identity"]
    # Retried Stage2 chains are useful diagnostics. Keep them out of the
    # cold qualification and frozen selection, as before the reader exposed them.
    require(not second.get("worker_window", {}).get("attempts", {}).get("cancel"),
            "cancelled chained attempts are diagnostic only")
    require([first["stage"], second["stage"]] == [1, 2] and a["backend"] == "self"
            and all(a[k] and a[k] == b[k] for k in ("target", "backend", "python_ir_passes",
                    "runtime_sha256", "image_sha256", "source", "multi_files"))
            and comparison["images_match"] is True and not comparison["missing_identity"]
            and a["multi_frontend_action_cache_hits"] == b["multi_frontend_action_cache_hits"] == 0
            and first["fallback_records"] in (None, 0) and second["fallback_records"] == 0
            and comparison["matching_artifacts"] == {"pidx_sha256": a["multi_files"],
                                                     "pco_sha256": a["multi_files"]},
            "incomplete, warm or inconsistent cold pair")


def cold_gate(report, loads):
    """Evaluate the full stage target independently of any fixed-input trial."""
    require(report["schema"] == "pcc.optimization_opportunities.v1", "need M2 stage costs")
    first, second = report["stages"]
    a = first["identity"]
    comparison = report["comparison"]
    fixed_pair(first, second, comparison)
    trees = [stage.get("process_tree") or {} for stage in (first, second)]
    peaks = [tree.get("peak_tree_rss_bytes") for tree in trees]
    comparable = all(type(v) is int and v > 0 for v in peaks)
    eligible = (comparable and not comparison["different_settings"]
                and all(trees[0].get(k) == trees[1].get(k) for k in ("max_tree_rss_bytes", "interval_s")))
    for label, stage, load in zip(("stage1", "chain"), (first, second), loads, strict=True):
        before, timed = load["windows"]
        require(before["case"] == "before" and timed["case"] == label, "wrong stage load")
        preflight = load.get("preflight", [])
        guard = stage["evidence_sha256"].get("process_guard")
        samples = stage["evidence_sha256"].get("samples")
        tree = stage.get("process_tree") or {}
        cap, interval = tree.get("max_tree_rss_bytes"), tree.get("interval_s")
        eligible &= (isinstance(guard, str) and len(guard) == 64 and guard == load.get("process_guard_sha256")
                     and isinstance(samples, str) and len(samples) == 64
                     and comparable and type(cap) is int and tree["peak_tree_rss_bytes"] <= cap
                     and type(interval) in (float, int) and math.isfinite(interval) and interval > 0
                     and len(preflight) == 3 and all(type(v) in (float, int) and 0 <= v < 15 for v in preflight)
                     and timed["seconds"] * 1000 >= stage["wall_ms"]
                     and load["status"] == "ok" and before["background_percent"] is not None
                     and 0 <= before["background_percent"] < 15 and timed["background_percent"] is not None
                     and 0 <= timed["background_percent"] <= 20)
    one, two = [_positive(row["wall_ms"]) for row in (first, second)]
    return dict(stage1_ms=one, stage2_ms=two, stage2_minus_stage1_ms=two - one,
                stage1_peak_tree_rss_bytes=peaks[0], stage2_peak_tree_rss_bytes=peaks[1],
                stage2_minus_stage1_peak_tree_rss_bytes=peaks[1] - peaks[0] if comparable else None,
                source=a["source"], image=a["image_sha256"], modules=a["multi_files"],
                different_settings=comparison["different_settings"], eligible=eligible,
                target_met=eligible and two <= one <= 500000 and peaks[1] <= peaks[0],
                evidence_sha256=digest([report, loads]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="case", required=True)
    for case in ("handler", "processes"):
        child = sub.add_parser(case, help="sealed pcc_perf arms against CPython asyncio")
        common(child)
        child.add_argument("--workers", type=int, choices=(1, 4) if case == "handler" else (4,), required=True)
        child.add_argument("--rounds", type=int, default=1500)
    emit = sub.add_parser("emit", help="compare compilers on fixed PIDX inputs")
    common(emit)
    emit.add_argument("--inputs", required=True, type=Path)
    emit.add_argument("--workers", type=int, default=6)
    emit.set_defaults(rounds=1)
    freeze = sub.add_parser("freeze", help="prepare exact post-pass PIDX inputs from M2")
    freeze.add_argument("--costs", type=Path, required=True)
    freeze.add_argument("--objects", type=Path, required=True, help="one Stage2 pcc2.pcc-pco.PID directory")
    freeze.add_argument("--output", type=Path, required=True)
    mode = freeze.add_mutually_exclusive_group()
    mode.add_argument("--top", type=int, default=6, help="largest backend task durations")
    mode.add_argument("--indices", type=int, nargs="+", help="predeclared module indices in order")
    cold = sub.add_parser("cold", help="check the whole-stage goal separately")
    cold.add_argument("costs", type=Path)
    cold.add_argument("load", nargs=2, type=Path, help="Stage1 and Stage2 CPU records")
    sub.add_parser("audit", help="offline replay of selection only").add_argument("report", type=Path)
    sub.add_parser("choose", help="rank comparable alternatives").add_argument("reports", nargs="+", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.case == "audit":
            result = audit(json.loads(args.report.read_bytes()))
        elif args.case == "choose":
            result = choose([json.loads(p.read_bytes()) for p in args.reports])
        elif args.case == "freeze":
            result = freeze_inputs(args.costs, args.objects, args.output, indices=args.indices, top=args.top)
        elif args.case == "cold":
            result = cold_gate(json.loads(args.costs.read_bytes()), [json.loads(p.read_bytes()) for p in args.load])
        else:
            require(args.workers > 0, "need positive worker count")
            report = _emit(args) if args.case == "emit" else _handler(args)
            result = {k: report[k] for k in ("result", "replay") if k in report}
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError, OverflowError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
