"""Recompute paired feature decisions from observations, without running saved commands."""

from __future__ import annotations

from datetime import date
import math
import re

from benchmarks.python import feature_costs as costs, feature_trials as runner
from scripts import pcc_optimization_trials as trials

DEFAULT_IMPROVEMENT_PCT = 10


def _require(value, message):
    if not value:
        raise ValueError(message)


def _builds(report):
    revisions = report["revisions"]
    _require(set(revisions) == set(runner.ARMS)
             and all(re.fullmatch("[a-f0-9]{40}", rev) for rev in revisions.values())
             and revisions["base"] == revisions["control"] != revisions["trial"], "invalid revisions")
    paths = [report["commands"][arm][0] for arm in ("base", "control", "trial")]
    hashes = [report["inputs"][path] for path in paths]
    _require(len(set(paths)) == 3 and hashes[0] == hashes[1] != hashes[2]
             and all(re.fullmatch("[a-f0-9]{64}", h) for h in hashes), "invalid image controls")
    _require(report["driver"] in ("pcc0", "pcc1") and all(
        "--backend=self" in report["builds"][arm]["command"]
        and "--no-cache" in report["builds"][arm]["command"]
        and not any("libpython" in lib.lower() for lib in report["builds"][arm]["libraries"])
        for arm in runner.ARMS), "expected independent self builds")


def _sample(item, keys):
    row = {arm: {} for arm in ("cpython", *runner.ARMS)}
    for value in item["values"]:
        key = value["feature"], value["count"]
        _require(key in keys and key not in row["cpython"] and type(value["answer"]) is int
                 and value["ns"].keys() == row.keys(), "bad feature, answer or engine")
        for arm, elapsed in value["ns"].items():
            _require(type(elapsed) is int and elapsed > 0, "invalid elapsed time")
            row[arm][key] = value["answer"], elapsed
    _require(row["cpython"].keys() == keys, "incomplete feature comparison")
    return row


def replay(report):
    _require(report.get("schema") == "pcc.python-feature-pairs.v1", "need a completed feature trial")
    _builds(report)
    size, pairs, batches = (report[k] for k in ("size", "pairs", "batches"))
    _require(all(type(x) is int and x > 0 for x in (size, pairs, batches))
             and pairs >= 5 and size % 16 == 0, "invalid trial dimensions")
    names = runner.selected_names(report["group"], report["features"])
    keys = {(name, size * scale) for name in names for scale in costs.SCALES}
    orders = [trials.order("python-features", i) for i in range(-1, pairs)]
    _require(report["orders"] == orders, "order differs")
    samples = []
    peak = 0
    for item in report["attempts"]:
        pair = item["pair"]
        _require(type(pair) is int and pair < pairs and
                 (pair == -1 or pair == len(samples) - 1) and item["order"] == orders[pair + 1],
                 "missing or reordered pair")
        row = _sample(item, keys)
        if samples:
            _require(all(row["cpython"][k][0] == samples[0]["cpython"][k][0] for k in keys),
                     "inconsistent answers")
        if pair == -1:
            _require(not item["preflight"], "invalid warmup")
            if not samples:
                samples.append(row)
            continue
        window = item["preflight"]
        _require(len(window) == 3 and all(type(x) in (int, float) and 0 <= x < 15 for x in window),
                 "missing quiet preflight")
        cpu = item["load"]["background_percent"]
        if cpu is None or 20 < cpu <= 100:
            continue
        _require(type(cpu) in (int, float) and 0 <= cpu <= 20, "invalid background CPU")
        peak = max(peak, cpu)
        samples.append(row)
    _require(len(samples) == pairs + 1, "incomplete admitted pairs")
    results = runner.score(samples, batches)
    _require(results == report["results"], "recorded samples or verdicts differ")
    return results, peak


def verdict(report, target, threshold=DEFAULT_IMPROVEMENT_PCT):
    """A loss on another selected operation or size needs investigation."""
    results, peak = replay(report)
    _require(math.isfinite(threshold) and 0 <= threshold <= 100, "invalid improvement threshold")
    _require(target and report["target"] == target, "target must be declared before measurement")
    selected = [x for x in results if x["feature"] == target and x["count"] == 16 * report["size"]]
    _require(len(selected) == 1, "missing target")
    row = selected[0]
    primary = row["comparison"]
    losses = [(x["feature"], x["count"]) for x in results if x["comparison"]["verdict"] == "loss"]
    # Compare the medians directly. For example, 100 * (1 - 90 / 100)
    # falls just below 10 even though the elapsed time fell by exactly 10%.
    saved = primary["base"] - primary["trial"]
    meets_target = 100 * saved >= threshold * primary["base"]
    passed = not losses and primary["verdict"] == "gain" and meets_target
    return dict(passed=passed, losses=losses, maximum_background_percent=peak,
                threshold=threshold, primary=primary, time=row["ns_per_iteration"])


def attempt(report, target, result, digest):
    """Return a portable observation for the idea ledger. Keep local paths out."""
    stats = result["primary"]
    times = result["time"]
    return dict(date=date.today().isoformat(), base=report["revisions"]["base"],
                trial=report["revisions"]["trial"],
                workload=f'{target}, n={report["size"] * 16}, {report["driver"]} self',
                metric="ns per iteration", before=times["base"], after=times["trial"],
                verdict=stats["verdict"], evidence=f'benchmarks/python/features/{report["group"]}.py',
                note=(f'{report["batches"]} batches. {stats["wins"]}/{report["pairs"]} wins, '
                      f'{stats["change_pct"]:+.2f}% elapsed, {stats["control_noise_pct"]:.2f}% control noise. '
                      f'Independent control {times["control"]:.2f} ns, CPython {times["cpython"]:.2f} ns. '
                      f'Peak admitted background CPU {result["maximum_background_percent"]:.2f}%. '
                      f'Report SHA-256 {digest}.'))


def cumulative(reports):
    """Compare the same end points for every operation, with one iteration each."""
    identity = None
    rows = {}
    for report in reports:
        results, peak = replay(report)
        # Require the same revision, compiler image and runtime archive per
        # arm even when groups need different batch sizes. No replay paths
        # are opened or executed.
        files = report["inputs"]
        archives = sorted(digest for path, digest in files.items()
                          if path.endswith("/runtime/libpy_runtime_pcc_py.a"))
        _require(len(archives) == 3, "missing archive identities")
        engines = [files[report["commands"]["cpython"][0]]]
        engines += [files[report["builds"][arm]["command"][0]] for arm in runner.ARMS]
        key = dict(revisions=report["revisions"], driver=report["driver"], engines=engines,
                   archives=archives, size=report["size"])
        if identity is None:
            identity = key
        _require(key == identity, "mixed revisions, runtimes, engines or sizes")
        for row in results:
            if row["count"] != 16 * report["size"]:
                continue
            name = row["feature"]
            _require(name not in rows, "duplicate cumulative operation")
            rows[name] = dict(times=row["ns_per_iteration"], comparison=row["comparison"],
                              pairs=report["pairs"], peak_background=peak)
    _require(rows, "missing cumulative comparisons")
    totals = {arm: sum(row["times"][arm] for row in rows.values()) for arm in runner.ARMS}
    return dict(identity=identity, rows=rows, equal_iteration_ns=totals,
                change_pct=100 * (totals["trial"] / totals["base"] - 1),
                regressions=[key for key, row in rows.items() if row["comparison"]["verdict"] == "loss"],
                inconclusive=[key for key, row in rows.items() if row["comparison"]["verdict"] == "inconclusive"])
