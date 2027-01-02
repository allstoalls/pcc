"""Recompute paired feature decisions from observations, without running saved commands."""

from __future__ import annotations

from datetime import date
import math
import re

from benchmarks.python import feature_costs as costs, feature_trials as runner
from scripts import paired_verdict, pcc_optimization_trials as trials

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
    results = runner.score(samples, batches, paired_verdict.policy_of(report))
    _require(results == report["results"], "recorded samples or verdicts differ")
    return results, peak


def _identity(report):
    """What two reports must share before their operations can be read together."""
    # Require the same revision, compiler image and runtime archive per
    # arm even when groups need different batch sizes. No replay paths
    # are opened or executed.
    files = report["inputs"]
    archives = sorted(digest for path, digest in files.items()
                      if path.endswith("/runtime/libpy_runtime_pcc_py.a"))
    _require(len(archives) == 3, "missing archive identities")
    engines = [files[report["commands"]["cpython"][0]]]
    engines += [files[report["builds"][arm]["command"][0]] for arm in runner.ARMS]
    return dict(revisions=report["revisions"], driver=report["driver"], engines=engines,
                archives=archives, size=report["size"])


def confirmed_losses(report, results, recheck=None):
    """The losses that stand, and those that fresh pairs did not repeat.

    Each comparison calls a loss by luck about once in a hundred. A whole
    group makes up to 87 comparisons, so about every second harmless change
    would be turned away. A suspected loss therefore blocks the change until
    a second trial, declared for it beforehand on twice the pairs, has looked
    again. It has to be able to see a loss of that size. Otherwise the
    suspicion stands.
    """
    suspected = runner.losses(results)
    if recheck is None:
        return suspected, []
    _require(recheck.get("rechecks") == trials.digest(report), "the recheck belongs to another report")
    _require(_identity(recheck) == _identity(report) and recheck["pairs"] >= 2 * report["pairs"],
             "a recheck needs the same arms and twice the pairs")
    before, now = ({(row["feature"], row["count"]): row["comparison"] for row in rows}
                   for rows in (results, replay(recheck)[0]))
    _require(suspected and all(key in now for key in suspected), "the recheck misses a suspected loss")
    cleared = [key for key in suspected if now[key]["verdict"] != "loss"
               and now[key]["control_noise_pct"] < abs(before[key]["change_pct"])]
    return [key for key in suspected if key not in cleared], cleared


def verdict(report, target, threshold=DEFAULT_IMPROVEMENT_PCT, recheck=None):
    """A loss on another selected operation or size needs investigation."""
    results, peak = replay(report)
    _require(math.isfinite(threshold) and 0 <= threshold <= 100, "invalid improvement threshold")
    _require(target and report["target"] == target, "target must be declared before measurement")
    selected = [x for x in results if x["feature"] == target and x["count"] == 16 * report["size"]]
    _require(len(selected) == 1, "missing target")
    row = selected[0]
    primary = row["comparison"]
    losses, cleared = confirmed_losses(report, results, recheck)
    # Compare the medians directly. For example, 100 * (1 - 90 / 100)
    # falls just below 10 even though the elapsed time fell by exactly 10%.
    saved = primary["base"] - primary["trial"]
    meets_target = 100 * saved >= threshold * primary["base"]
    passed = not losses and primary["verdict"] == "gain" and meets_target
    return dict(passed=passed, losses=losses, cleared_losses=cleared, maximum_background_percent=peak,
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
                      + "".join(f"The suspected loss of {name} at n={count} did not repeat on fresh pairs. "
                                for name, count in result["cleared_losses"])
                      + f'Report SHA-256 {digest}.'))


def cumulative(reports, rechecks=()):
    """Compare the same end points for every operation, with one iteration each."""
    identity = None
    rows = {}
    regressions = []
    rechecks = {recheck.get("rechecks"): recheck for recheck in rechecks}
    for report in reports:
        results, peak = replay(report)
        key = _identity(report)
        if identity is None:
            identity = key
        _require(key == identity, "mixed revisions, runtimes, engines or sizes")
        losses, _ = confirmed_losses(report, results, rechecks.pop(trials.digest(report), None))
        regressions += [name for name, count in losses if count == 16 * report["size"]]
        for row in results:
            if row["count"] != 16 * report["size"]:
                continue
            name = row["feature"]
            _require(name not in rows, "duplicate cumulative operation")
            rows[name] = dict(times=row["ns_per_iteration"], comparison=row["comparison"],
                              pairs=report["pairs"], peak_background=peak)
    _require(rows and not rechecks, "missing cumulative comparisons or a recheck of another report")
    totals = {arm: sum(row["times"][arm] for row in rows.values()) for arm in runner.ARMS}
    return dict(identity=identity, rows=rows, equal_iteration_ns=totals,
                change_pct=100 * (totals["trial"] / totals["base"] - 1),
                regressions=regressions,
                inconclusive=[key for key, row in rows.items() if row["comparison"]["verdict"] == "inconclusive"])
