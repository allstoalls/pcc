#!/usr/bin/env python3
"""Search Stage2 task priorities offline and check the winner on an independent run.

Freeze durations and worker width from M2. Each frontend releases exactly one
dependent backend. The task-number reference is a model, not a reconstruction
of live process admission. This command never launches a worker.
"""
from __future__ import annotations

import argparse
import heapq
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import pcc_optimization_feedback as feedback
from scripts import pcc_optimization_opportunities as costs
from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import duration, require


def workload(report):
    """Match every PIDX and PCO to its host receipt, independent of row order."""
    actual, inventory = trials.fixed_modules(report)
    host, stage = report["stages"]
    count = len(inventory)
    handoffs = host["host_handoffs"]["modules"]
    known = {duration(row, "index"): row for row in handoffs}
    require(count > 0 and len(known) == len(handoffs) == count and known.keys() == inventory.keys(),
            "missing or duplicate host module")
    width = duration(actual, "multi_frontend_jobs")
    require(width > 0 and duration(stage["worker_window"]["attempts"], "retire") == 2 * count,
            "missing workers or task retirements")
    require(re.fullmatch("[0-9a-f]{64}", stage["evidence_sha256"]["chained_admission"]),
            "missing chain digest")
    rows = sorted(inventory.values(), key=lambda row: duration(row, "frontend_task"))
    for task, row in enumerate(rows):
        peer = known[row["index"]]
        require(isinstance(row["module"], str) and row["module"] and row["module"] == peer["module"]
                and row["frontend_task"] == task and duration(row, "backend_task") == task + count,
                "inconsistent chained task identity")
        require(duration(row, "fallback_records") == 0
                and all(duration(row, key) > 0 for key in ("frontend_task_ms", "backend_task_ms", "pidx_bytes"))
                and not row.get("frontend_cancellations") and not row.get("backend_cancellations"),
                "need positive times and sizes without retries or fallback")
        for key in ("pidx_sha256", "pco_sha256"):
            require(row[key] == peer[key] and re.fullmatch("[0-9a-f]{64}", row[key]),
                    "mismatched module artifacts")
    return actual, rows


def lower_bound(rows, width):
    """Every valid schedule must cover the total work and the longest dependency."""
    chains = [row["frontend_task_ms"] + row["backend_task_ms"] for row in rows]
    return max(max(chains), (sum(chains) + width - 1) // width)


def schedule(rows, width, priority):
    """Priority applies to ready tasks only. Retire simultaneous completions together."""
    require(type(width) is int and width > 0, "need a positive worker width")
    ranks = {name: i for i, name in enumerate(priority)}
    require(len(ranks) == len(priority) and ranks.keys() <= {row["module"] for row in rows},
            "unknown or repeated priority")
    count = len(rows)
    ready = [(ranks.get(row["module"], count), i) for i, row in enumerate(rows)]
    heapq.heapify(ready)
    running = []
    trace = []
    clock = 0
    while ready or running:
        while running and running[0][0] == clock:
            _, rank, task = heapq.heappop(running)
            if task < count:
                heapq.heappush(ready, (rank, task + count))
        while ready and len(running) < width:
            rank, task = heapq.heappop(ready)
            key = "frontend_task_ms" if task < count else "backend_task_ms"
            finish = clock + rows[task % count][key]
            trace.append((task, clock, finish))
            heapq.heappush(running, (finish, rank, task))
        if running:
            clock = running[0][0]
    return trace


def verify(rows, width, trace):
    """Check feasibility from the output alone and measure unfinished handoffs."""
    count = len(rows)
    spans = {task: (start, end) for task, start, end in trace}
    require(len(trace) == len(spans) == 2 * count and spans.keys() == set(range(2 * count)),
            "missing or repeated scheduled work")
    events = []
    for i, row in enumerate(rows):
        start, ready = spans[i]
        emit, end = spans[i + count]
        require(0 <= start < ready <= emit < end and ready - start == row["frontend_task_ms"]
                and end - emit == row["backend_task_ms"], "changed duration or broken dependency")
        size = row["pidx_bytes"]
        events.extend(((start, 1, 0), (ready, -1, size), (emit, 1, 0), (end, -1, -size)))
    active = stored = peak = 0
    for _, workers, size in sorted(events):
        active += workers
        stored += size
        require(0 <= active <= width, "worker width exceeded")
        peak = max(peak, stored)
    return peak


def evaluate(rows, width, priority):
    trace = schedule(rows, width, priority)
    peak = verify(rows, width, trace)
    finishes = sorted(((end, rows[task - len(rows)]["module"])
                       for task, _, end in trace if task >= len(rows)), reverse=True)
    tail = [name for _, name in finishes if name not in priority][:feedback.MAX_TRIALS_PER_ROUND]
    return feedback.Trial(finishes[0][0], dict(tail=tail, peak_pending_pidx_bytes=peak,
                                               trace_sha256=trials.digest(trace)))


def propose(priority, evidence):
    # Promote one late chain per candidate, keeping all earlier winning choices.
    for name in evidence["tail"]:
        yield [*priority, name]


def optimize(training, holdout, *, rounds, replay=None):
    first, rows = workload(training)
    second, other = workload(holdout)
    width = first["multi_frontend_jobs"]
    require(all(first[k] == second[k] for k in ("target", "python_ir_passes", "multi_frontend_jobs"))
            and {r["module"] for r in rows} == {r["module"] for r in other},
            "incompatible model inputs")
    require(training["stages"][1]["evidence_sha256"]["chained_admission"]
            != holdout["stages"][1]["evidence_sha256"]["chained_admission"],
            "holdout must be an independent chain")
    identity = dict(objective="minimum_model_wall_ms", width=width, modules=len(rows),
                    target=first["target"], training=trials.digest(training), holdout=trials.digest(holdout),
                    training_source=first["source"], holdout_source=second["source"],
                    sources=feedback.sources(__file__, trials.__file__, costs.__file__))
    if replay is not None:
        require(isinstance(replay, dict) and isinstance(replay.get("search"), dict), "invalid replay")
    search, _ = feedback.search(
        identity, [], lambda policy: evaluate(rows, width, policy), propose,
        rounds=rounds, replay=None if replay is None else replay["search"],
    )
    # Do not try runners-up on a holdout after seeing the result.
    base, winner = search["trials"][0], search["trials"][search["selected"]]
    original = evaluate(other, width, [])
    check = evaluate(other, width, winner["policy"])
    accept = (winner["cost"] < base["cost"] and check.cost < original.cost
              and winner["evidence"]["peak_pending_pidx_bytes"] <= base["evidence"]["peak_pending_pidx_bytes"]
              and check.evidence["peak_pending_pidx_bytes"] <= original.evidence["peak_pending_pidx_bytes"])
    result = dict(search=search, model_priority=winner["policy"] if accept else [],
                  training_lower_bound_ms=lower_bound(rows, width),
                  holdout=dict(reference_ms=original.cost, candidate_ms=check.cost,
                               lower_bound_ms=lower_bound(other, width),
                               reference=original.evidence, candidate=check.evidence),
                  scope="Frozen Stage2 task model only. No live RSS, admission or bootstrap speed claim.")
    if replay is not None:
        feedback.check_replay(result, replay, "schedule evidence")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("training", type=Path, help="M2 report with both handoffs and Stage2 chain")
    parser.add_argument("--holdout", type=Path, required=True, help="independent M2 report")
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="new JSON file")
    args = parser.parse_args(argv)
    try:
        def load(path):
            data = json.loads(path.read_bytes())
            require(isinstance(data, dict), "expected a JSON object")
            return data

        result = optimize(load(args.training), load(args.holdout), rounds=args.rounds,
                          replay=load(args.replay) if args.replay else None)
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(result, out, sort_keys=True, indent=2, allow_nan=False)
            out.write("\n")
        search = result["search"]
        print(json.dumps(dict(model_priority=result["model_priority"], stop=search["stop"],
                              training_ms=[search["trials"][i]["cost"] for i in (0, search["selected"])],
                              holdout_ms=[result["holdout"][k] for k in ("reference_ms", "candidate_ms")],
                              holdout_lower_bound_ms=result["holdout"]["lower_bound_ms"],
                              scope=result["scope"])))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
