"""Recompute study choices without importing or executing a saved candidate."""

from __future__ import annotations

from dataclasses import asdict
import json
from statistics import median

from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require
from . import algorithms, study


def check_receipt(report, seal):
    require(trials.digest(report) == seal, "study digest differs")
    plan = report["plan"]
    require(plan["schema"] == study.SCHEMA and plan["rounds"] == study.ROUNDS
            and plan["pairs"] == study.PAIRS and plan["width"] == study.WIDTH
            and plan["reference"] == trials.digest(algorithms.SOURCE), "wrong study")
    require(plan["versions"] == study.versions(), "study implementation changed")
    modules = dict(plan["inputs"]["modules"])
    deck = [(name, None, sha) for name, sha in modules.items()]
    roles = [[e[0] for e in group] for group in study.split(deck)]
    require(plan["roles"] == roles and len(report["history"]) == study.ROUNDS, "wrong roles")
    parent = algorithms.Scan()
    seen = {parent}
    chain = trials.digest(plan)
    for n, row in enumerate(report["history"], 1):
        train = row["training"]
        name = roles[0][n - 1]
        candidates = [parent, *study.draw(parent, seen, train["facts"], modules[name])]
        seen.update(candidates)
        require(row["number"] == n and row["previous"] == chain and row["parent"] == asdict(parent)
                and train["artifact"]["module"] == name and row["held"]["module"] == roles[1][n - 1],
                "parent or inputs changed")
        for artifact in (train["artifact"], row["held"]):
            require(artifact["input_sha256"] == modules[artifact["module"]]
                    and artifact["fallback"] == 0 and artifact["bytes"] > 0, "wrong artifact")
        prices = []
        for scan, record in zip(candidates, train["candidates"], strict=True):
            require(record["scan"] == asdict(scan)
                    and record["source"] == trials.digest(algorithms.source(scan))
                    and len(record["cpu_ns"]) == 3
                    and all(type(v) is int and v > 0 for v in record["cpu_ns"]), "wrong program")
            prices.append(median(record["cpu_ns"]))
        index = min(range(1, len(prices)), key=lambda i: prices[i])
        require(train["proposed"] == index and row["challenger"] == asdict(candidates[index])
                and train["training_gain"] == (prices[index] < prices[0]), "proposal changed")
        decision = study.verdict(train, row["samples"], row["emissions"])
        if decision["promote"]:
            parent = candidates[index]
        require(row["decision"] == decision and row["retained"] == asdict(parent),
                "different promotion")
        if n == 1:
            require(report["first"] == asdict(parent), "wrong first generation")
        chain = trials.digest(row)
    require(report["tenth"] == asdict(parent) and report["chain"] == chain, "wrong final generation")
    endpoint = report["endpoint"]
    require(set(endpoint["reference"]) == set(roles[2]) and len(endpoint["scan_samples"]) == 16,
            "endpoint input set changed")
    for name, artifact in endpoint["reference"].items():
        require(artifact["input_sha256"] == modules[name] and artifact["fallback"] == 0,
                "endpoint artifact changed")
    for group in endpoint["scan_samples"]:
        study.summarize(group, "scan_cpu_ns")
    totals = study.aggregate_scans(endpoint["scan_samples"])
    require(totals == endpoint["aggregate"]
            and endpoint["scan"] == study.summarize(totals, "scan_cpu_ns"), "scan totals changed")
    backend = report["backend"]
    for sample in backend["samples"]:
        for row in sample["rows"].values():
            require(len(row["modules"]) == 16, "missing timed module")
            for metric in ("wall_ns", "cpu_ns"):
                require(row[metric] == sum(m[metric] for m in row["modules"]),
                        "backend totals changed")
    require(study.backend_result(backend["samples"]) == backend, "backend verdict changed")
    return dict(promotions=[r["number"] for r in report["history"] if r["decision"]["promote"]],
                programs=len(seen), scan=endpoint["scan"], cpu=backend["cpu"], wall=backend["wall"],
                within_load=backend["within_load"])


def audit(path, seal):
    require(trials.sha(path) == seal, "receipt changed")
    report = json.loads(path.read_bytes())
    return check_receipt(report, trials.digest(report))
