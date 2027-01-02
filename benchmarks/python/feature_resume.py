"""Continue a load-interrupted comparison on the same three programs."""

import json
from pathlib import Path
import shutil

from benchmarks.python import feature_costs as costs
from scripts import pcc_optimization_trials as trials


LOAD_STOPS = ("wait_limit", "repeated_exclusion")


def check_queue(queue, resume):
    """The driver runs one trial of a queue at a time, so nobody else updates this file."""
    if queue and queue.exists():
        state = json.loads(queue.read_text())
        if not resume or str(resume) != state["resume"]:
            raise ValueError(f"timing queue paused after {state['reason']}, resume {state['resume']} first")
        return state["evidence_sha256"]


def update_queue(queue, out, report):
    if not queue:
        return
    result = report.get("result", {})
    if result.get("reason") in LOAD_STOPS:
        trials._save(queue, dict(resume=str(out), reason=result["reason"], completed=result["completed"],
                                 evidence_sha256=report["evidence_sha256"]))
    elif queue.exists():
        queue.unlink(missing_ok=True)


def load(directory, expected):
    saved = json.loads((directory / "stopped.json").read_text())
    plan, attempts, result = saved["plan"], saved["attempts"], saved["result"]
    digest = trials.digest([plan, attempts, result])
    if (saved["schema"] != trials.STOPPED or result["reason"] not in LOAD_STOPS
            or digest != saved["evidence_sha256"] or (expected and digest != expected)
            or plan != json.loads((directory / "plan.json").read_text()) or "compile_trials" in plan):
        raise ValueError("need an intact execution trial stopped by host load")
    return saved


def reuse(directory, saved, plan, out, tools):
    """Compare the live invocation with the receipt. Never run a command from it."""
    old = saved["plan"]
    for key in ("schema", "group", "revisions", "driver", "size", "batches",
                "pairs", "orders", "features", "target"):
        if plan[key] != old[key]:
            raise ValueError(f"changed feature trial {key}")
    if plan.get("rechecks") != old.get("rechecks"):
        raise ValueError("changed feature trial recheck")
    # A new controller may recover old builds with no measurements. A partial
    # series, however, must be completed with exactly the measuring code it used.
    old_inputs = dict(old["inputs"])
    legacy = not saved["result"]["completed"] and "launch_ns" not in saved["attempts"][0]
    for path in tools:
        matches = [p for p in old_inputs if p.endswith("/" + Path(path).name)]
        if legacy and not matches and Path(path).name in {"feature_resume.py", "perf_host_load.py"}:
            continue
        if not matches and not saved["result"]["completed"] and Path(path).name == "paired_verdict.py":
            continue  # nothing was decided yet, so the series takes the current rules
        if len(matches) != 1:
            raise ValueError(f"missing or ambiguous trial tool {path}")
        prior = old_inputs.pop(matches[0])
        measured = saved["result"]["completed"] or path == plan["commands"]["cpython"][0]
        if measured and prior != plan["inputs"][path]:
            raise ValueError(f"changed measurement tool {path}")

    # Only the staging directory moves. Require the same complete input set,
    # including the independent runtime archives, pcc sources and workload.
    files = {}
    for path, digest in plan["inputs"].items():
        if path not in tools:
            name = Path(path)
            files[str(directory / name.relative_to(out) if name.is_relative_to(out) else name)] = digest
    images = {}
    for arm in trials.ARMS:
        source = directory / arm / "program"
        files[str(source)] = trials.sha(source)
        images[arm] = out / arm / "program"
    if files != old_inputs:
        raise ValueError("changed feature trial inputs or program bytes")
    for arm, image in images.items():
        image.parent.mkdir()
        source = directory / arm / "program"
        shutil.copy2(source, image)
        if trials.sha(image) != files[str(source)]:
            raise ValueError(f"changed program during copy: {arm}")
        costs.check_native_linkage(image)
    return images


def restore(saved, plan, names, reference):
    """Reconstruct all qualifying pairs in order, including losses and ties."""
    samples, launches = [], []
    keys = {(name, plan["size"] * scale) for name in names for scale in costs.SCALES}
    for item in saved["attempts"]:
        pair = item["pair"]
        if pair == -1:
            continue
        if (pair != len(samples) or pair >= plan["pairs"] or item["order"] != plan["orders"][pair + 1]
                or len(item["preflight"]) != 3 or not all(0 <= v < 15 for v in item["preflight"])):
            raise ValueError("invalid prior pair or preflight")
        cpu = item["load"]["background_percent"]
        if cpu is None or cpu > 20:
            continue
        row = {arm: {} for arm in ("cpython", *trials.ARMS)}
        for value in item["values"]:
            key = value["feature"], value["count"]
            if (key not in keys or key in row["cpython"] or value["answer"] != reference[key][0]
                    or value["ns"].keys() != row.keys()):
                raise ValueError("invalid prior answer or feature")
            for arm, ns in value["ns"].items():
                if type(ns) is not int or ns <= 0:
                    raise ValueError("invalid prior duration")
                row[arm][key] = value["answer"], ns
        if cpu < 0 or row["cpython"].keys() != keys:
            raise ValueError("incomplete prior pair")
        samples.append(row)
        launches.append(item["launch_ns"])
    if len(samples) != saved["result"]["completed"] or len(samples) >= plan["pairs"]:
        raise ValueError("invalid completed pair count")
    return samples, launches
