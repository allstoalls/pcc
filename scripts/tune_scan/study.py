"""Evolve executable linear scans on frozen PCC compiler modules."""

from __future__ import annotations

from dataclasses import asdict
import itertools
import json
import os
from pathlib import Path
import platform
from statistics import median
import sys

from scripts import pcc_optimization_trials as trials, worthwhile
from scripts.pcc_optimization_opportunities import require
from . import algorithms, check, workload
from .algorithms import Scan, materialize, source

ROUNDS = 10
WIDTH = 6
PAIRS = 5
SCHEMA = "pcc.tune.linear-scan.v1"


def draw(parent, seen, stats, seed):
    """Prefer local edits and unseen programs. Expand to compound edits on plateaus."""
    options = set(algorithms.neighbors(parent))
    for neighbor in tuple(options):
        options.update(algorithms.neighbors(neighbor))
    if len(options - seen) < WIDTH:
        options.update(s for s in map(lambda r: Scan(*r), itertools.product(*algorithms.CHOICES.values()))
                       if algorithms.legal(s))

    def priority(s):
        changes = {name for name in asdict(s) if getattr(s, name) != getattr(parent, name)}
        unhelpful = (int("fixed" in changes and stats["x0_hints"] == 0)
                     + int("victim" in changes and not stats["potential_overlap"]))
        return len(changes), unhelpful, trials.digest([seed, asdict(s)])

    return sorted(options - seen - {parent}, key=priority)[:WIDTH]


def training(entry, parent, seen, edge_cases):
    original, _, jobs = workload.emit(entry, algorithms.ORIGINAL, capture=True)
    stats = workload.behavior(jobs)
    proposed = draw(parent, seen, stats, entry[2])
    seen.update(proposed)
    programs = [parent, *proposed]
    functions = [materialize(scan) for scan in programs]
    for fn in functions:
        check.validate(fn, edge_cases)
        check.validate(fn, jobs)
    # Rotate the cold-start position and discard one complete warmup.
    samples = [[] for _ in programs]
    for repeat in range(4):
        for pos in range(len(programs)):
            index = (repeat + pos) % len(programs)
            cpu = workload.replay_batch(functions[index], jobs)
            if repeat:
                samples[index].append(cpu)
    scores = [median(times) for times in samples]
    winner = min(range(1, len(scores)), key=lambda i: scores[i])
    record = dict(artifact=original, facts=stats,
                  candidates=[dict(scan=asdict(s), source=trials.digest(source(s)), cpu_ns=values)
                              for s, values in zip(programs, samples, strict=True)],
                  proposed=winner, training_gain=scores[winner] < scores[0])
    return programs[winner], record


def _arms(parent, child):
    return {arm: materialize(child if arm == "trial" else parent) for arm in trials.ARMS}


def compare_scans(jobs, functions):
    """Two independently compiled base functions control the same interval replay."""
    for fn in functions.values():
        check.validate(fn, jobs)
    samples = []
    for pair in range(-1, PAIRS):
        order = trials.order("expression", pair)
        rows = {}
        for arm in order:
            rows[arm] = dict(scan_cpu_ns=workload.replay_batch(functions[arm], jobs))
        samples.append(dict(order=order, rows=rows))
    return samples


def summarize(samples, metric):
    require(len(samples) == PAIRS + 1, "missing warmup or paired launches")
    for pos, record in enumerate(samples, -1):
        require(record["order"] == trials.order("expression", pos)
                and set(record["rows"]) == set(trials.ARMS), "incorrect comparison order")
        for row in record["rows"].values():
            require(type(row[metric]) is int and row[metric] > 0, "invalid measurement")
    return trials._score([s["rows"] for s in samples[1:]], metric)


def scan_share(entries):
    """Percent of the backend CPU that removing the whole scan would save."""
    scan = backend = 0
    for entry in entries:
        _, metrics, jobs = workload.emit(entry, algorithms.ORIGINAL, capture=True)
        scan += workload.replay_batch(algorithms.ORIGINAL, jobs)
        backend += metrics["cpu_ns"]
    return dict(scan_cpu_ns=scan, backend_cpu_ns=backend, percent=100 * scan / backend)


def verdict(train, samples, emissions, minimum=worthwhile.OPERATION_PCT):
    score = summarize(samples, "scan_cpu_ns")
    reasons = []
    if not train["training_gain"]:
        reasons.append("training")
    if score["verdict"] != "gain":
        reasons.append("blind scan")
    elif not worthwhile.reaches(score["base"], score["trial"], minimum):
        reasons.append("gain below minimum")
    # This single complete backend observation is a conservative veto only.
    if emissions["trial"]["cpu_ns"] * 100 > 110 * max(
            emissions[k]["cpu_ns"] for k in ("base", "control")):
        reasons.append("backend CPU guard")
    return dict(promote=not reasons, veto=reasons, allocator=score)


def generation(directory, number, parent, seen, learn_on, judge_on, edge_cases, chain):
    directory.mkdir()
    candidate, train = training(learn_on, parent, seen, edge_cases)
    nomination = dict(number=number, previous=chain, parent=asdict(parent),
                      challenger=asdict(candidate), training=train)
    trials._save(directory / "selection.json", nomination)
    (directory / "challenger.py").write_text(source(candidate))
    seal = trials.sha(directory / "selection.json")
    # The next input is untouched until the proposal is sealed.
    reference, _, jobs = workload.emit(judge_on, algorithms.ORIGINAL, capture=True)
    functions = _arms(parent, candidate)
    samples = compare_scans(jobs, functions)
    emissions = {}
    for arm in trials.order("expression", number):
        artifact, metrics, _ = workload.emit(judge_on, functions[arm])
        require(artifact == reference, "blind packed object mismatch")
        emissions[arm] = metrics
    result = verdict(train, samples, emissions)
    retained = candidate if result["promote"] else parent
    require(seal == trials.sha(directory / "selection.json"), "selection changed")
    record = dict(**nomination, seal=seal, held=reference, held_facts=workload.behavior(jobs),
                  samples=samples, emissions=emissions, decision=result, retained=asdict(retained))
    (directory / "winner.py").write_text(source(retained))
    trials._save(directory / "generation.json", record)
    print(json.dumps(dict(round=number, module=judge_on[0], result=result, held=record["held_facts"])),
          flush=True)
    return retained, record


def _emit_group(entries, fn, references):
    rows = []
    for entry in entries:
        artifact, metrics, _ = workload.emit(entry, fn)
        require(artifact == references[entry[0]], "endpoint packed object mismatch")
        rows.append(metrics)
    return dict(cpu_ns=sum(x["cpu_ns"] for x in rows), wall_ns=sum(x["wall_ns"] for x in rows),
                modules=rows)


def endpoint(entries, first, last):
    """Keep the two real code paths separate from their isolated scan timings."""
    functions = _arms(first, last)
    objects, scans, facts = {}, [], []
    for item in entries:
        reference, _, jobs = workload.emit(item, algorithms.ORIGINAL, capture=True)
        objects[item[0]] = reference
        facts.append(workload.behavior(jobs))
        scans.append(compare_scans(jobs, functions))
    aggregate = aggregate_scans(scans)
    return dict(reference=objects, facts=facts, scan_samples=scans, aggregate=aggregate,
                scan=summarize(aggregate, "scan_cpu_ns"))


def aggregate_scans(scans):
    aggregate = []
    for index in range(PAIRS + 1):
        rows = {a: dict(scan_cpu_ns=sum(s[index]["rows"][a]["scan_cpu_ns"] for s in scans))
                for a in trials.ARMS}
        aggregate.append(dict(order=trials.order("expression", index - 1), rows=rows))
    return aggregate


def group_measurements(entries, first, last, references, directory):
    functions = _arms(first, last)
    groups = []
    for index in range(-1, PAIRS):
        order = trials.order("expression", index)
        rows = {}
        # Never wait for a quiet host while holding the performance lock.
        # These bounded, unconditional observations remain diagnostics if busy.
        with trials.performance_lock():
            for arm in order:
                before = trials.host.sample()
                rows[arm] = _emit_group(entries, functions[arm], references)
                rows[arm]["load"] = trials.host.window(before, trials.host.sample(), os.cpu_count())
        groups.append(dict(order=order, rows=rows))
        trials._save(directory / f"emission-{index + 1}.json", groups[-1])
        print(json.dumps(dict(pair=index, cpu_ns={k: r["cpu_ns"] for k, r in rows.items()})),
              flush=True)
    return backend_result(groups)


def backend_result(groups):
    cpu = summarize(groups, "cpu_ns")
    wall = summarize(groups, "wall_ns")
    load = [row["load"]["background_percent"] for g in groups[1:] for row in g["rows"].values()]
    return dict(samples=groups, cpu=cpu, wall=wall,
                within_load=all(x is not None and x <= 20 for x in load))


def split(entries):
    """Freeze the roles before observing any measured code or elapsed time."""
    require(len(entries) == 36 and len({x[0] for x in entries}) == 36, "invalid module set")
    ordered = sorted(entries, key=lambda r: trials.digest([SCHEMA, r[0]]))
    return ordered[:20:2], ordered[1:20:2], ordered[20:]


def versions():
    return {p.name: trials.sha(p) for p in Path(__file__).parent.glob("*.py")}


def run(context, out):
    require(sys.platform == "darwin" and platform.machine() == "arm64"
            and sys.implementation.name == "cpython" and sys.version_info[:3] == (3, 15, 3),
            "expected Darwin arm64 CPython 3.15.3")
    trials.check_outer_lock()
    entries, identity = workload.inputs(context)
    train, blind, held = split(entries)
    plan = dict(schema=SCHEMA, inputs=identity, reference=trials.digest(algorithms.SOURCE),
                versions=versions(),
                roles=[[j[0] for j in cohort] for cohort in (train, blind, held)],
                width=WIDTH, rounds=ROUNDS, pairs=PAIRS, minimum_gain_pct=worthwhile.OPERATION_PCT,
                minimum_share_pct=worthwhile.PROGRAM_PCT)
    out.mkdir()
    trials._save(out / "plan.json", plan)
    # Price the whole scan on the training modules before evolving any of it.
    with trials.performance_lock():
        share = scan_share(train)
    if share["percent"] < worthwhile.PROGRAM_PCT:
        trials._save(out / "stopped.json", dict(plan=plan, share=share, reason="ceiling_below_minimum"))
        print(f"The scan costs {share['percent']:.2f}% of the backend CPU. Removing all of it saves less than "
              f"{worthwhile.PROGRAM_PCT}%, so no round was run.", flush=True)
        return
    edge_cases = check.references(check.edges())
    parent = Scan()
    seen = {parent}
    results = []
    chain = trials.digest(plan)
    for n in range(1, ROUNDS + 1):
        with trials.performance_lock():
            parent, record = generation(out / f"round-{n:02d}", n, parent, seen,
                                        train[n - 1], blind[n - 1], edge_cases, chain)
        results.append(record)
        chain = trials.digest(record)
        if n == 1:
            first = parent
    with trials.performance_lock():
        summary = endpoint(held, first, parent)
    trials._save(out / "allocator.json", summary)
    measurements = group_measurements(held, first, parent, summary["reference"], out)
    require(workload.inputs(context)[1] == identity and plan["versions"] == versions(),
            "compiler inputs changed during study")
    report = dict(plan=plan, share=share, history=results, endpoint=summary, backend=measurements,
                  first=asdict(first), tenth=asdict(parent), chain=chain)
    from .audit import check_receipt
    check_receipt(report, trials.digest(report))
    trials._save(out / "report.json", report)
    print(json.dumps(dict(report=trials.sha(out / "report.json"), scan=summary["scan"],
                          backend_cpu=measurements["cpu"], backend_wall=measurements["wall"],
                          within_load=measurements["within_load"])), flush=True)


def register(commands):
    parser = commands.add_parser("scan-registers", help="evolve the arm64 linear scan")
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.set_defaults(action=lambda a: run(a.context.resolve(), a.output.resolve()))
    replay = commands.add_parser("audit-registers", help="verify every generation's decision")
    replay.add_argument("report", type=Path)
    replay.add_argument("--seal", required=True)
    replay.set_defaults(action=_audit)


def _audit(args):
    from .audit import audit
    print(json.dumps(audit(args.report, args.seal)))
