"""Decide whether a measured codegen change warrants a cold build.

Recompute the cohorts from host and native logs, then audit the three
training sizes and the untouched large holdout. A decision here covers
worker replay only. It neither runs a compiler nor edits a policy.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require
from scripts.research import rank_bootstrap_frontend as frontend


def _artifacts(plan):
    if plan["case"] == "pool":
        names = plan["modules"]
        require(plan["arms"]["trial"]["mode"] == "with-pco"
                and set(names) == plan["objects"].keys() == plan["pidx"].keys(),
                "need both retained artifacts for every module")
        return [[name, plan["pidx"][name], plan["objects"][name]] for name in names]
    require(plan["case"] == "codegen", "expected native codegen trials")
    return plan["objects"]


def screen(choices, cohort, compiler, guard, reports):
    """Use the large training effect to predict the held-out relative effect."""
    for report in reports:
        if report.get("schema") == trials.STOPPED:
            plan, attempts, result = report["plan"], report["attempts"], report["result"]
            require(result["status"] == "stopped" and result["eligible"] is False
                    and report["evidence_sha256"] == trials.digest([plan, attempts, result]),
                    "invalid stop receipt")
            return dict(schema="pcc.codegen_screen.v1", cohort=cohort, next_step="keep_base",
                        stopped=result, evidence=report["evidence_sha256"])
    selected = choices[cohort]
    train, held = selected["train"], selected["holdout"]
    require(len(train) == len(held) == 16 and len(set(train + held)) == 32,
            "need disjoint cohorts of sixteen modules")
    reference = None
    seen, artifacts, results = {}, {}, []
    sizes = [train[:1], train[:4], train, held]
    for names, report in zip(sizes, reports, strict=True):
        result = trials.audit(report)
        plan = report["plan"]
        rows = _artifacts(plan)
        require([r[0] for r in rows] == names, "module order differs from the frozen cohort")
        policy = {k: v for k, v in plan.items() if k not in ("objects", "modules", "pidx", "inputs")}
        if reference is None:
            reference = policy
        require(trials.canonical(policy) == trials.canonical(reference), "different toolchain or policy")
        inputs = plan["inputs"]
        require(inputs.get(str(compiler[0])) == compiler[1] and inputs.get(str(guard[0])) == guard[1],
                "wrong baseline compiler or Stage2 guard")
        arms = plan["arms"]
        if plan["case"] == "pool":
            arms = {label: row["sha256"] for label, row in arms.items()}
        require(arms["base"] == arms["control"] == compiler[1] != arms["trial"],
                "wrong base, control or trial image")
        for path, digest in inputs.items():
            require(seen.setdefault(path, digest) == digest, "shared input changed")
        sealed = set(inputs.values())
        for name, pidx, pco in rows:
            require(pidx in sealed and pco in sealed
                    and artifacts.setdefault(name, (pidx, pco)) == (pidx, pco),
                    "missing or changed worker artifact")
        results.append(dict(modules=names, evidence=report["evidence_sha256"],
                            elapsed=result["metrics"]["elapsed_s"], selected=result["selected"],
                            regressions=result["regressions"], excluded=result["excluded"]))
    # A noisy small run cannot elect the trial. Any measured regression,
    # including memory, vetoes it. No result on the holdout can rescue a
    # training loss or an inconclusive training result.
    promote = (all(r["selected"] == "trial" for r in results[-2:])
               and not any(r["regressions"] for r in results))
    predicted, observed = [r["elapsed"]["change_pct"] for r in results[-2:]]
    return dict(schema="pcc.codegen_screen.v1", cohort=cohort, reader=trials.sha(__file__),
                choices_sha256=trials.digest(choices), policy=reference, results=results,
                held_out_error_percentage_points=observed - predicted,
                next_step="cold_trial" if promote else "keep_base")


def decide(directory, cohort, reports):
    """Read only caller-supplied files and fixed names under the baseline."""
    baseline = json.loads((directory / "pair.json").read_bytes())
    require(baseline["schema"] == "pcc.self_compile_pair.v1", "wrong baseline schema")
    a, b = baseline["stage1"], baseline["stage2"]
    images = directory / "images"
    logs = [images / f"stage{i}.compile-process" / "target.stderr" for i in (1, 2)]
    choices = frontend.rank(*logs, a["modules"])
    require(a["modules"] == b["modules"] == baseline["workers"]["matching_ir_counts"]
            and a["image_sha256"] == b["image_sha256"]
            and all(choices[k]["log_sha256"] == baseline["workers"][k]["log_sha256"]
                    for k in ("stage1", "stage2")), "baseline or worker logs changed")
    compiler, guard = images / "pcc1", logs[1].parent / "result.json"
    require(trials.sha(compiler) == a["image_sha256"] and trials.sha(guard) == b["guard_sha256"],
            "original compiler or guard changed")
    return screen(choices, cohort, (compiler, a["image_sha256"]), (guard, b["guard_sha256"]), reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--cohort", choices=("generation", "export_views"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("reports", type=Path, nargs=4, help="training 1, 4, 16 then holdout 16")
    args = parser.parse_args()
    answer = decide(args.baseline.resolve(), args.cohort,
                    [json.loads(p.read_bytes()) for p in args.reports])
    if args.replay:
        require(trials.canonical(answer) == trials.canonical(json.loads(args.replay.read_bytes())),
                "screen replay differs")
    with args.output.open("x") as stream:
        json.dump(answer, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    print(answer["next_step"])


if __name__ == "__main__":
    main()
