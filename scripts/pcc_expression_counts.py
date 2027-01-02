"""Measure retired instructions independently of the PCC Tune timing queue.

The coordinator uses the same native images, three sizes and control policy
as the elapsed trial. Counts can reject a mechanism or justify timing it.
They never establish a speedup, elect a policy or change compiler defaults.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from benchmarks import bench_pcc_user as user
from scripts import pcc_expression_trials as grid
from scripts import pcc_instruction_ratchet as ratchet
from scripts import pcc_optimization_feedback as feedback
from scripts import pcc_optimization_rules as rules
from scripts import paired_verdict
from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require


SCHEMA = "pcc.expression_counts.v1"


def summarize(samples, pairs):
    require(type(pairs) is int and pairs >= 5 and len(samples) == pairs + 1,
            "need one warmup and at least five pairs")
    results = {}
    for scale in grid.SIZES.values():
        key = str(scale)
        rows = []
        for index, sample in enumerate(samples):
            order = trials.order("expression", index - 1)
            require(sample["order"] == order and set(sample["counts"]) == set(order),
                    "missing or reordered arm")
            row = {}
            for arm in order:
                values = sample["counts"][arm]
                require(set(values) == {"1", "4", "16"} and type(values[key]) is int
                        and values[key] > 0, "invalid instruction counts")
                row[arm] = dict(instructions=values[key])
            rows.append(row)
        results[key] = trials._score(rows[1:], "instructions")
    return results


def collect(out, pairs, inputs, images):
    out.mkdir(parents=True, exist_ok=False)
    paths = {}
    for arm, group in images.items():
        paths[arm] = {}
        for metric, image in group.items():
            path = (out / f"{arm}-{grid.SIZES[metric]}").resolve()
            path.write_bytes(image)
            path.chmod(0o500)
            paths[arm][metric] = path
    samples = []
    for index in range(-1, pairs):
        order = trials.order("expression", index)
        counts = {}
        for arm in order:
            counts[arm] = {}
            for metric, path in paths[arm].items():
                scale = str(grid.SIZES[metric])
                require(trials.sha(path) == inputs["arms"][arm][metric], "image mismatch")
                metrics, output = user.measure([str(path)], {"PATH": os.defpath}, out,
                                               f"{index}-{arm}-{scale}", 15)
                require(not any(output), "unexpected program output")
                counts[arm][scale] = metrics["instructions"]
        samples.append(dict(order=order, counts=counts))
    return samples


def run(args):
    previous = json.loads(args.replay.read_bytes()) if args.replay else None
    text = args.source.read_text()
    fn = rules.project(text, args.function)
    response = rules.read_rules(args.rules)
    inputs, images = grid.prepare(args, text, fn, response,
                                  previous["inputs"]["search"] if previous is not None else None)
    samples = previous["samples"] if previous is not None else collect(
        args.output, args.pairs, inputs, images)
    results = summarize(samples, args.pairs)
    evidence = dict(schema=SCHEMA, host=ratchet.host(), inputs=inputs,
                    driver=feedback.sources(__file__, user.__file__, trials.__file__,
                                            paired_verdict.__file__),
                    rounds=args.rounds, pairs=args.pairs, samples=samples)
    report = dict(**evidence, evidence_sha256=trials.digest(evidence), results=results)
    if previous is not None:
        feedback.check_replay(report, previous, "instruction counts")
    else:
        trials._save(args.output / "counts.json", report)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=rules.EXAMPLE)
    parser.add_argument("--function", default="delta")
    parser.add_argument("--rules", type=Path, default=rules.RULES)
    parser.add_argument("--rounds", type=int, default=1 << 24)
    parser.add_argument("--pairs", type=int, default=5)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    require(args.pairs >= 5, "need at least five pairs")
    print(json.dumps(run(args), indent=2))


if __name__ == "__main__":
    main()
