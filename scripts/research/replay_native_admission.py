"""Check native scheduler choices against an ordinary chained Stage2 trace.

Live RSS can raise an active reservation between events. A head matching the
recorded start necessarily fitted even then. Use only the recorded starts
to reconstruct a ceiling on available bytes. Do not replay cancellations,
exclusive calibration, or infer elapsed time from this test.
"""

import argparse
import json
from pathlib import Path
import re

from pcc.frontends.python import worker_resource_plan as policy
from pcc.frontends.python.deferred_frontend_schedule import _pco_resource_tasks
from scripts.pcc_optimization_opportunities import _ADMISSION
from scripts.research.deferred_module_costs import _check, _events


_FIELDS = re.compile(
    r" reservation_bytes=(\d+) available_bytes=(\d+) peak_bytes=(\d+) "
    r".* input_count=(\d+) inputs=\[([\d, ]+)\] class_sha256=([a-f0-9]{64}) "
)


def replay(lines, count):
    records = []
    for line in lines:
        row = _ADMISSION.match(line)
        if row and row[4] in ("codegen", "unknown") and row[5] == "0":
            records.append(line)
    events, _, cancelled = _events(records, _ADMISSION, count)
    _check(count > 0 and not cancelled and len(events) == len(records), "expected ordinary chained workers")
    tasks = [{} for _ in range(count)] + _pco_resource_tasks(["pco"] * count, count)
    sizes = {}
    rows = []
    for (action, task, _), line in zip(events, records, strict=True):
        fields = _FIELDS.search(line)
        _check(fields and action in ("start", "retire"), "missing ordinary reservation")
        index = int(task)
        inputs = list(map(int, fields[5].split(",")))
        _check(len(inputs) == int(fields[4]) == (6 if index < count else 1), "changed input shape")
        owner = fields[6]
        if action == "start":
            if index < count:
                tasks[index] = {
                    "class": owner, "inputs": inputs, "estimate_bytes": 0,
                    "startup_prior_model": "host-codegen-module-v1", "restartable": True,
                }
            else:
                tasks[index]["class"] = owner
                sizes[index] = inputs
        else:
            _check(owner == tasks[index]["class"] and inputs == sizes.get(index, tasks[index]["inputs"]),
                   "retirement changed class or input size")
        rows.append((action, index, int(fields[1]), int(fields[2]), int(fields[3])))

    history = []
    heads = policy.ReadyWorkerHeads.create(tasks, history)
    _check(heads is not None, "ineligible queue")
    active = {}
    scans = 0
    for action, index, demand, available, peak in rows:
        if action == "retire":
            active.pop(index)
            sample = policy.completed_task_observation(tasks[index], peak)
            history.append(sample)
            heads.completed(index, sample)
            continue
        for child in heads.incoming:
            if child in sizes:
                tasks[child]["inputs"] = sizes[child]
                tasks[child]["input_ready"] = True
        choice = heads.fitting_head(tasks, available - sum(active.values()))
        if choice is None:
            scans += 1
            choice = policy.choose_task(sorted(heads.ready), tasks, history, list(active.values()),
                                        len(active) + 1, available, guarded_calibration=True)
        _check(choice == (index, demand, False), f"expected task {index} reserving {demand}, got {choice}")
        active[index] = demand
        heads.ready.remove(index)
    _check(not active and not heads.ready and len(history) == 2 * count, "unfinished pool")
    return dict(verified_starts=len(history), direct_heads=len(history) - scans, full_scans=scans)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--modules", required=True, type=int)
    args = parser.parse_args()
    with args.trace.open() as stream:
        print(json.dumps(replay(stream, args.modules)))
