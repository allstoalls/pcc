#!/usr/bin/env python3
"""Check a Stage2 backend cost estimate against held-out, fixed-input emit replays."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.pcc_optimization_opportunities import duration, read_json, require


ARMS = ("base", "trial", "control")
METRICS = ("wall_s", "cpu_s", "instructions", "max_rss_bytes")


def _digest(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "missing SHA-256")
    return value


def _positive(value):
    require(type(value) in (int, float) and math.isfinite(value) and value > 0,
            "nonpositive or invalid replay metric")
    return value


def summarize(base, trial, control):
    """All metrics are costs. Require both a signal above control noise and consistent pairs."""
    b, t, c = map(median, (base, trial, control))
    change = 100 * (t / b - 1)
    noise = max(100 * abs(c / b - 1),
                median(100 * abs(z / x - 1) for x, z in zip(base, control, strict=True)))
    wins = sum(y < x for x, y in zip(base, trial, strict=True))
    losses = sum(y > x for x, y in zip(base, trial, strict=True))
    verdict = "inconclusive"
    if change < -noise and wins >= 0.8 * len(base):
        verdict = "lower"
    elif change > noise and losses >= 0.8 * len(base):
        verdict = "higher"
    return {"base": b, "trial": t, "control": c, "change_pct": change,
            "control_noise_pct": noise, "pair_wins": wins, "pair_losses": losses, "verdict": verdict}


def _read_series(directory, modules, target, compiler):
    # Only traverse an explicitly supplied directory, never paths in a receipt.
    files = sorted(directory.iterdir())
    require(len(files) >= 15 and len(files) % 3 == 0, "need at least five complete triples")
    signature = None
    binaries = {}
    runs = {arm: [] for arm in ARMS}
    evidence = {}
    previous = None
    order = []
    for ordinal, folder in enumerate(files):
        prefix, _, arm = folder.name.partition("-")
        require(prefix == f"{ordinal:03d}" and arm in ARMS and folder.is_dir()
                and not folder.is_symlink() and not (folder / "manifest.json").is_symlink(),
                "expected consecutive NNN-arm directories")
        if ordinal % 3 == 0:
            order = []
        order.append(arm)
        if ordinal % 3 == 2:
            require(set(order) == set(ARMS), "missing or repeated arm")
            base_first = order.index("base") < order.index("trial")
            if previous is not None:
                require(previous != base_first, "base and trial order must alternate")
            previous = base_first
        row = read_json(folder / "manifest.json", evidence, folder.name,
                        "pcc.self-backend-emit-rank.v1")
        require(row["status"] == "COMPLETE" and row["input_format"] == "indexed-pco"
                and duration(row, "gc_backend") == 0, "failed replay or wrong route")
        binary = _digest(row["compiler_sha256"])
        require(binary == binaries.setdefault(arm, binary), "compiler changed within arm")
        require((binary == compiler) == (arm != "trial"), "control or compiler identity mismatch")
        require(duration(row, "jobs") > 0, "invalid replay jobs")
        items = {}
        for item in row["items"]:
            index = duration(item, "index")
            require(index in modules and index not in items, "duplicate or unexpected module")
            source = modules[index]
            require(item["module_name"] == source["module"] and item["target"] == target
                    and item["artifact_kind"] == "PCO" and item["size_bytes"] == source["pidx_bytes"]
                    and _digest(item["sha256"]) == source["pidx_sha256"]
                    and _digest(item["artifact_sha256"]) == source["pco_sha256"],
                    "module, target, input or output changed")
            items[index] = {name: _positive(item["metrics"][name]) for name in METRICS}
        require(items and len(items) == duration(row, "selected_count") == duration(row, "completed_count"),
                "incomplete replay")
        current = (_digest(row["input_manifest_sha256"]), row["jobs"], sorted(items))
        if signature is None:
            signature = current
        require(current == signature, "replay input set or job settings changed")
        runs[arm].append((items, _positive(row["elapsed_s"])))
    require(len(set(evidence.values())) == len(evidence), "duplicate replay receipt")
    return runs, binaries, signature, evidence


def _group(runs, indices):
    result = {}
    for metric in METRICS:
        # Peak RSS is per process. Do not turn it into a tree peak by summing.
        reduce_cost = max if metric == "max_rss_bytes" else sum
        result[metric] = summarize(*[
            [reduce_cost(items[i][metric] for i in indices) for items, _ in runs[arm]]
            for arm in ARMS
        ])
    return result


def calibrate(opportunities, directory, holdout, hypothesis=None):
    hashes = {}
    report = read_json(opportunities, hashes, "opportunities", "pcc.optimization_opportunities.v1")
    stages = [s for s in report["stages"] if s["stage"] == 2]
    require(len(stages) == 1, "expected one Stage2 baseline")
    stage = stages[0]
    identity = stage["identity"]
    compiler = _digest(stage["evidence_sha256"]["worker_compiler"])
    require(identity["backend"] == "self" and identity["target"] and identity["python_ir_passes"]
            and identity["image_sha256"] == compiler and duration(stage, "fallback_records") == 0
            and duration(identity, "multi_frontend_action_cache_hits") == 0,
            "need a cold, zero-fallback fixed point with a recorded pass policy and target")
    rows = stage["chained_emission"]["modules"]
    modules = {duration(row, "index"): row for row in rows}
    require(len(modules) == len(rows) == duration(identity, "multi_files"), "incomplete module map")
    runs, binaries, signature, evidence = _read_series(directory, modules, identity["target"], compiler)
    manifest, jobs, indices = signature
    holdout = set(holdout)
    require(holdout and holdout < set(indices), "holdout must be a nonempty proper subset")
    training = _group(runs, sorted(set(indices) - holdout))
    validation = _group(runs, sorted(holdout))
    measured = _group(runs, indices)
    elapsed = summarize(*[[seconds for _, seconds in runs[arm]] for arm in ARMS])
    # Fit one relative cost multiplier to training modules only. Keep the
    # held-out error visible even when it disproves the estimate.
    checks = {}
    for metric in METRICS:
        fit, test = training[metric], validation[metric]
        prediction = test["base"] * fit["trial"] / fit["base"]
        checks[metric] = {"predicted": prediction, "observed": test["trial"],
                          "error_pct": 100 * (prediction / test["trial"] - 1)}
    # Each estimate uses only the corresponding training pair's cost ratio.
    # Report observed residuals, not a confidence interval for future runs.
    residuals = []
    for (base, _), (trial, _) in zip(runs["base"], runs["trial"], strict=True):
        def seconds(items, validation_group):
            return sum(items[i]["wall_s"] for i in indices if (i in holdout) == validation_group)
        factor = seconds(trial, False) / seconds(base, False)
        residuals.append(100 * (factor * seconds(base, True) / seconds(trial, True) - 1))
    checks["wall_s"]["paired_error_range_pct"] = [min(residuals), max(residuals)]
    window = stage["worker_window"]
    require(window["anchored_after_profile"] is True, "missing worker window")
    matched = sum(duration(modules[i], "backend_task_ms") for i in indices)
    worker_sum = _positive(duration(window, "worker_elapsed_sum_ms"))
    require(0 < matched <= worker_sum, "invalid module weight")
    weight = matched / worker_sum
    scenario = None
    if (training["wall_s"]["verdict"] == validation["wall_s"]["verdict"]
            == measured["wall_s"]["verdict"] == elapsed["verdict"] == "lower"):
        scenario = duration(window, "span_ms") * weight * (-training["wall_s"]["change_pct"] / 100)
    return {
        "schema": "pcc.optimization_calibration.v1", "evidence_sha256": {**hashes, **evidence},
        "hypothesis": hypothesis,
        "correctness": "All replayed PIDX and PCO hashes match the fixed-point baseline.",
        "inconclusive_or_higher": [name for name, cost in (
            ("training_worker_wall", training["wall_s"]), ("holdout_worker_wall", validation["wall_s"]),
            ("combined_worker_wall", measured["wall_s"]), ("batch_elapsed", elapsed))
            if cost["verdict"] != "lower"],
        "compiler_sha256": binaries, "input_manifest_sha256": manifest,
        "baseline": identity, "replay_jobs": jobs, "pairs": len(runs["base"]),
        "modules": [modules[i]["module"] for i in indices], "holdout_indices": sorted(holdout),
        "training": training, "holdout": validation, "prediction_check": checks,
        "combined": measured, "replay_elapsed_s": elapsed,
        "matched_worker_fraction": weight,
        "matched_only_saving_ms_at_fixed_occupancy": scenario,
        "limits": [
            "Replay starts at fixed post-pass PIDX inputs. It does not measure frontend passes.",
            "wall_s sums overlapping worker lifetimes. replay_elapsed_s measures the entire batch.",
            "max_rss_bytes is the largest individual process, not the tree.",
            "The scenario assumes unchanged concurrency and other costs. It excludes unmeasured modules.",
            "A null scenario indicates insufficient consistent replay evidence. No Stage2 gain is certified.",
        ],
    }


def query_history(paths, module=None, target=None):
    """Return independent experiments without averaging incompatible baselines."""
    entries = []
    seen = set()
    for path in paths:
        hashes = {}
        record = read_json(path, hashes, "record", "pcc.optimization_calibration.v1")
        if module is not None and module not in record["modules"]:
            continue
        if target is not None and target != record["baseline"]["target"]:
            continue
        key = tuple(sorted(record["evidence_sha256"].items())), tuple(record["holdout_indices"])
        if key in seen:
            continue
        seen.add(key)
        entries.append({
            "record_sha256": hashes["record"],
            **{k: record[k] for k in (
                "hypothesis", "correctness", "inconclusive_or_higher", "baseline", "modules",
                "holdout_indices", "compiler_sha256", "input_manifest_sha256", "replay_jobs",
                "pairs", "prediction_check", "replay_elapsed_s", "matched_only_saving_ms_at_fixed_occupancy")},
        })
    return {"schema": "pcc.optimization_history.v1", "experiments": entries}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--opportunities", type=Path)
    mode.add_argument("--history", type=Path, nargs="+", help="query saved calibration JSON files")
    parser.add_argument("--module", help="filter history by exact module")
    parser.add_argument("--target", help="filter history by exact target")
    parser.add_argument("--hypothesis", help="what this experiment tests")
    parser.add_argument("--runs", type=Path)
    parser.add_argument("--holdout-index", type=int, action="append")
    args = parser.parse_args(argv)
    try:
        if args.history:
            require(not (args.runs or args.holdout_index or args.hypothesis), "unexpected measurement options")
            result = query_history(args.history, args.module, args.target)
        else:
            require(args.runs and args.holdout_index, "need --runs and --holdout-index")
            require(not (args.module or args.target), "filters require --history")
            result = calibrate(args.opportunities, args.runs, args.holdout_index, args.hypothesis)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
