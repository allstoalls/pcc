"""The native coordinator must retain the ordinary guarded admission policy."""

import os
import subprocess
import sys

import pytest

from pcc.frontends.python import worker_process_pool as pool
from pcc.frontends.python import worker_resource_plan as policy
from pcc.frontends.python.deferred_frontend_schedule import _pco_resource_tasks
from scripts.research.replay_native_admission import replay
from tests.python.test_worker_resource_plan import MIB, _spec_lifetime_fixture


def frontend(n):
    return {
        "class": "frontend", "inputs": [n, n, 200, 200, 900, 1], "estimate_bytes": 0,
        "startup_prior_model": "host-codegen-module-v1", "restartable": True,
    }


def test_decisions_match_general_policy_after_each_verified_retirement():
    # Two classes, ties, multiple retirements between launches, and
    # cross-products wider than 64 bits in the observation fold.
    tasks = [frontend(n) for n in (5000, 7000, 5000, 11, 3000, 5500)]
    count = len(tasks)
    tasks.extend(_pco_resource_tasks(["pco"] * count, count))
    history = []
    heads = policy.ReadyWorkerHeads.create(tasks, history)
    active = []
    done = set()
    scans = 0
    while len(done) < len(tasks):
        for index in heads.incoming:
            tasks[index].update(inputs=[index * 1000000], input_ready=True)
        ready = [i for i, task in enumerate(tasks) if i not in done and i not in active
                 and ("depends_on" not in task or task["depends_on"] in done)]
        # The full budget must agree at the exact fit boundary.
        expected = policy.choose_task(ready, tasks, history, [], 3, 1 << 60, True)
        if ready:
            assert heads.fitting_head(tasks, expected[1] - 1) is None
            scans += 1
            assert heads.fitting_head(tasks, expected[1]) == expected
            assert heads.ready == set(ready)
            heads.ready.remove(expected[0])
            active.append(expected[0])
        if not ready or len(active) == 3:
            for _ in range(min(2, len(active))):
                index = active.pop()
                done.add(index)
                sample = policy.completed_task_observation(tasks[index], (1 << 35) + index)
                history.append(sample)
                heads.completed(index, sample)
    assert scans == len(tasks)
    assert not heads.ready and not heads.incoming


@pytest.mark.parametrize("fields", [
    {"estimate_bytes": 1}, {"incomplete_peak_bytes": 1}, {"retry_calibration": True},
    {"inputs": [1]}, {"handoff_request": "sidecar"}, {"handoff_slot": 0},
    {"calibrate_before_peers": True}, {"restartable": False}, {"depends_on": 0},
    {"startup_prior_model": "host-indexed-backend-v4"},
])
def test_custom_floors_and_other_policies_stay_on_general_path(fields):
    task = frontend(100)
    assert policy.ReadyWorkerHeads.create([task], [("frontend", [], 100)]) is None
    assert policy.ReadyWorkerHeads.create([dict(task, **fields)], []) is None


def test_guarded_pool_sizes_each_successor_after_retirement(tmp_path, monkeypatch):
    state, commands, tasks = _spec_lifetime_fixture(tmp_path, monkeypatch, count=4)
    for i in range(2):
        tasks[i].update(frontend(1000 + i))
    paths = [tmp_path / "side0", tmp_path / "side1"]
    tasks[2:] = _pco_resource_tasks([str(path) for path in paths], 2)
    original = pool._retire_resource_worker

    def retire(pid):
        original(pid)
        index = next(item[0] for item in state["starts"] if item[1] == pid)
        if index < 2:
            paths[index].write_bytes(b"side" * (index + 1))

    monkeypatch.setattr(pool, "_retire_resource_worker", retire)
    monkeypatch.setattr(pool, "_RESOURCE_OBSERVATIONS", [])
    monkeypatch.setenv(policy.TREE_STATE_ENV, str(tmp_path / "state"))
    monkeypatch.delenv(policy.TREE_RECOVERY_ENV, raising=False)
    monkeypatch.delenv("PCC_STAGE2_WORKER_CPU_ASM_DIR", raising=False)
    monkeypatch.setattr(policy, "read_tree_state", lambda *args, **kwargs: (0, {}))
    monkeypatch.setattr(policy, "choose_task", lambda *a, **kw: pytest.fail("unexpected full scan"))
    with monkeypatch.context() as runtime:
        runtime.setattr(sys.implementation, "name", "pcc")
        pool.run_resource_worker_processes(commands, tasks, 2, 12 * 1024 * MIB)
    assert [item[0] for item in state["starts"]] == [1, 0, 3, 2]
    assert [item["inputs"] for item in tasks[2:]] == [[4], [8]]
    assert len(pool._RESOURCE_OBSERVATIONS) == 4


def test_trace_replay_rejects_changed_reservations():
    lines = []
    second = _pco_resource_tasks(["pco"], 1)[0]
    second.update(inputs=[16], input_ready=True)
    for index, task in enumerate([frontend(10), second]):
        phase = "unknown" if index else "codegen"
        demand = policy.task_startup_prior_bytes(task)
        inputs = task["inputs"]
        for action in ("start", "retire"):
            lines.append(
                f"pcc frontend admission event={action} task={index} pid={index + 10} phase='{phase}' "
                f"indices=[0] modules=['a'] module_count=1 mapping_offset=0 reservation_bytes={demand} "
                f"available_bytes={4 * 1024 * MIB} peak_bytes={MIB} monotonic_s={len(lines)} "
                f"input_count={len(inputs)} inputs={inputs} class_sha256={str(index) * 64} cohort=-1"
            )
    assert replay(lines, 1) == dict(verified_starts=2, direct_heads=2, full_scans=0)
    lines[2] = lines[2].replace(f"reservation_bytes={demand}", "reservation_bytes=1")
    with pytest.raises(ValueError, match="expected task 1"):
        replay(lines, 1)


PROGRAM = """
import sys
from pcc.frontends.python import worker_resource_plan as policy


def exercise():
    assert sys.implementation.name == "pcc"
    tasks = []
    for n in (8000, 8000, 9000):
        tasks.append({"class": "front", "inputs": [n, n, 200, 200, 900, 1],
                      "estimate_bytes": 0, "startup_prior_model": "host-codegen-module-v1",
                      "restartable": True})
    tasks.append({"class": "pco", "inputs": [0], "input_ready": False, "input_path": "part",
                  "input_cost": [300000000, 22000000], "depends_on": 2, "estimate_bytes": 0,
                  "startup_prior_model": "input-cost-v1", "restartable": True})
    history = []
    heads = policy.ReadyWorkerHeads.create(tasks, history)
    for expected in (2, 0, 1, 3):
        for child in heads.incoming:
            tasks[child]["inputs"] = [20]
            tasks[child]["input_ready"] = True
        choice = heads.fitting_head(tasks, 1 << 60)
        assert choice[0] == expected
        assert choice == policy.choose_task(sorted(heads.ready), tasks, history, [], 2, 1 << 60, True)
        assert heads.fitting_head(tasks, choice[1] - 1) is None
        heads.ready.remove(expected)
        sample = policy.completed_task_observation(tasks[expected], (1 << 35) + expected)
        history.append(sample)
        heads.completed(expected, sample)
    assert not heads.ready
    print("admission-ok")


exercise()
"""


def test_native_heads_match_reference(tmp_path, compiler_program_compiler, pcc_runtime_archive):
    source = tmp_path / "ready_workers.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / ("ready_workers.exe" if os.name == "nt" else "ready_workers")
    compiler_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], timeout=15, capture_output=True, text=True,
                            env=dict(os.environ, PATH="", PCC_HOST_PYTHON="/nonexistent"))
    assert (result.returncode, result.stdout, result.stderr) == (0, "admission-ok\n", "")
