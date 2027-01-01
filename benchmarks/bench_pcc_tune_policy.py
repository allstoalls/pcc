"""Profile the cost of applying a frozen Tune policy to each cohort.

Run under the coordinator's outer lock. Each arm uses a cold process. This
is an overhead diagnostic, independent of training and native measurement.
The compiler must produce the exact measured executable at the largest size.
"""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import sys
import time

from scripts import pcc_optimization_plan as plan
from scripts import pcc_optimization_rules as rules
from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require
from scripts.tune_evolution import campaign, corpus, engine, native


ARMS = ("stock", "fixed", "learned")


def compile_batch(job, arm):
    """Time projection, verified optimization, emission and the native link."""
    require(arm in ARMS, "unknown compiler arm")
    wall, cpu = time.monotonic_ns(), time.process_time_ns()
    policy = None
    if arm == "learned":
        policy = rules.project(job["rank"], "rank")
    if arm == "fixed":
        policy = engine.compile_score(engine.SECOND)
    outputs = []
    for source in job["sources"]:
        name = ast.parse(source).body[1].name
        state = engine.Snapshot.capture(rules.project(source, name), plan.TARGET)
        fn = state.incumbent if policy is None else engine.choose(state, policy)[0]
        outputs.append(fn)
    text = native._module(job["totals"], outputs, job["iterations"])
    size, image = plan._emit(text)
    return dict(cpu_ns=time.process_time_ns() - cpu, elapsed_ns=time.monotonic_ns() - wall,
                image=dict(sha256=plan._sha(image), ir_sha256=plan._sha(text.encode()),
                           text_bytes=size))


def _sample(job, arm, directory):
    from scripts import run_process_tree_sample as sampler

    directory.mkdir()
    args = sampler._parser().parse_args([
        "--no-performance-lock", "--cwd", str(plan.ROOT),
        "--result", str(directory / "tree.json"), "--samples", str(directory / "samples.tsv"),
        "--stdout", str(directory / "stdout"), "--stderr", str(directory / "stderr"),
        "--timeout", "90", "--interval", "0.05", "--max-tree-rss-bytes", str(2 << 30),
        "--", sys.executable, "-B", "-m", "benchmarks.bench_pcc_tune_policy",
        str(job), "--worker", arm,
    ])
    tree = sampler.run(args)
    require(tree["status"] == "COMPLETE" and tree["returncode"] == 0,
            f"compiler did not finish in {directory}")
    result = json.loads((directory / "stdout").read_bytes())
    return dict(**result, tree_rss_bytes=tree["peak_tree_rss_bytes"])


def _inputs(folder, seal, counts_sha):
    record, _ = campaign.frozen(folder, seal)
    require(trials.sha(folder / "counts.json") == counts_sha, "native evidence changed")
    counts = json.loads((folder / "counts.json").read_bytes())
    require(counts["seal"] == seal and counts["holdout"] == trials.sha(folder / "holdout.json")
            and counts["result"] == native.verdict(counts["samples"], counts["pairs"]),
            "counts do not match the selection")
    training = campaign._training(folder, record)
    held = corpus.load(folder / "holdout", record["target"], exclude=training)
    evaluation = json.loads((folder / "holdout.json").read_bytes())
    require([c.identity() for c in held] == [r["input"] for r in evaluation["results"]["programs"]],
            "holdout programs differ")
    return counts, {"training": training, "holdout": held}


def profile(folder, seal, counts_sha, out):
    counts, batches = _inputs(folder, seal, counts_sha)
    size = max(native.SCALES)
    iterations = size * counts["iterations"]
    out.mkdir()
    observations = {}
    for label, cases in batches.items():
        path = out / (label + ".json")
        totals = [sum(c.answers[:len(corpus.VECTORS)]) * (iterations // len(corpus.VECTORS))
                  for c in cases]
        campaign.save(path, dict(sources=[case.source for case in cases], totals=totals,
                                 iterations=iterations, rank=(folder / "rank.py").read_text()))
        samples = {}
        for arm in (ARMS if label == "training" else reversed(ARMS)):
            item = _sample(path, arm, out / f"{label}-{arm}")
            require(item["image"] == counts["images"][f"{label}-{size}"][arm],
                    "profiled compiler produced another image")
            require(all(item[k] > 0 for k in ("cpu_ns", "elapsed_ns", "tree_rss_bytes")),
                    "missing compiler measurement")
            samples[arm] = item
        observations[label] = samples
    require(trials.sha(folder / "counts.json") == counts_sha, "native evidence changed")
    report = dict(schema="pcc.optimizer.overhead.v1", seal=seal, counts_sha256=counts_sha,
                  driver=trials.sha(__file__), compiler=plan._compiler_digest(),
                  observations=observations)
    campaign.save(out / "overhead.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seal")
    parser.add_argument("--counts-sha")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--worker", choices=ARMS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(compile_batch(json.loads(args.folder.read_bytes()), args.worker)))
    else:
        require(args.seal and args.counts_sha and args.out, "need --seal, --counts-sha and --out")
        print(json.dumps(profile(args.folder.resolve(), args.seal, args.counts_sha, args.out.resolve())))


if __name__ == "__main__":
    main()
