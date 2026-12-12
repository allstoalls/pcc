"""Only completed, bounded host singleton-codegen evidence lowers a prior."""
from copy import deepcopy

import pytest

from pcc.frontends.python.worker_resource_host_cover import CompletedSmallHostCodegenCover
from pcc.frontends.python.worker_resource_plan import peak_reservation, task_startup_prior_bytes


MIB = 1024 ** 2
AVAILABLE = 711467008


def _task(index, source_bytes, ast_bytes):
    return {
        "class": "private-directory|owned-host|codegen|module-indexed|0|options",
        "observation_owner": "private-directory", "startup_prior_model": "host-codegen-module-v1",
        "source_identity": "|".join((f"{index + 1:064x}", "a" * 64, "b" * 64, "c" * 64)),
        "diagnostic_phase": "codegen", "diagnostic_indices": [index],
        "diagnostic_modules": ["fixture.module" + str(index)],
        "inputs": [source_bytes, source_bytes, ast_bytes, ast_bytes, 815269, 1],
        "estimate_bytes": 0, "restartable": True, "report_path": "private-directory/rss" + str(index),
    }


def _tasks():
    # The actual #690 fixture census's largest two covering input shapes,
    # then three strictly bounded smaller singleton inputs. These are models;
    # the full native resource driver remains the real integration gate.
    return [_task(i, source, ast) for i, (source, ast) in enumerate((
        (55763, 397705), (47326, 355194), (45975, 344846), (13357, 164475), (5021, 36836),
    ))]


def _create(tasks=None, observations=None, width=9, budget=1024 * MIB):
    return CompletedSmallHostCodegenCover.create(
        _tasks() if tasks is None else tasks, [] if observations is None else observations,
        width, budget,
    )


def test_lowering_requires_two_distinct_complete_covering_inputs_and_preserves_largest_first():
    tasks = _tasks()
    cover = _create(tasks)
    assert cover is not None
    assert all(2 * task_startup_prior_bytes(task) > AVAILABLE for task in tasks)
    assert cover.choose([0, 1, 2, 3, 4], tasks, [], 9, AVAILABLE) is None
    cover.record(0, tasks[0], 157753344)
    assert cover.choose([1, 2, 3, 4], tasks, [], 9, AVAILABLE) is None
    cover.record(1, tasks[1], 124735488)
    demand = peak_reservation(157753344)
    assert demand == 331409408 and 2 * demand <= AVAILABLE
    assert cover.choose([4, 3, 2], tasks, [], 9, AVAILABLE) == (2, demand, False)
    assert cover.choose([4, 3], tasks, [demand], 9, AVAILABLE) == (3, demand, False)
    assert cover.choose([4], tasks, [demand, demand], 9, AVAILABLE) is None
    # A real larger peak on a smaller completed module raises the shared
    # forecast without assuming source size predicts the peak exactly.
    cover.record(2, tasks[2], 171610112)
    larger = peak_reservation(171610112)
    assert larger > demand and 2 * larger <= AVAILABLE
    assert cover.choose([4, 3], tasks, [], 9, AVAILABLE) == (3, larger, False)


def test_two_completed_smaller_inputs_do_not_authorize_uncovered_larger_task():
    tasks = _tasks()
    cover = _create(tasks)
    cover.record(3, tasks[3], 100 * MIB)
    cover.record(4, tasks[4], 90 * MIB)
    assert cover.choose([0, 1, 2], tasks, [], 9, AVAILABLE) is None


def test_no_lowering_when_prior_already_fits_peers_or_measured_pair_does_not_fit():
    tasks = _tasks()
    cover = _create(tasks)
    cover.record(0, tasks[0], 157753344)
    cover.record(1, tasks[1], 124735488)
    assert cover.choose([2, 3, 4], tasks, [], 9, 2 * task_startup_prior_bytes(tasks[4])) is None
    assert cover.choose([2, 3, 4], tasks, [], 9, 2 * peak_reservation(157753344) - 1) is None
    assert cover.choose([4], tasks, [], 9, AVAILABLE) is None


@pytest.mark.parametrize("key,value", (
    ("estimate_bytes", MIB), ("incomplete_peak_bytes", MIB), ("retry_calibration", True),
    ("calibrate_before_peers", True), ("depends_on", 0), ("handoff_slot", 2),
    ("input_path", "unbounded"), ("handoff_request", "request"), ("input_ready", True),
    ("restartable", False), ("startup_prior_model", "host-codegen-v1"),
    ("class", "different-class"), ("observation_owner", "different-owner"),
    ("source_identity", "|".join(("d" * 64, "a" * 64, "b" * 64, "d" * 64))),
    ("source_identity", "missing-export-identity"),
    ("diagnostic_phase", "summary"), ("diagnostic_indices", [0]),
    ("diagnostic_modules", ["fixture.module0"]), ("report_path", "private-directory/rss0"),
    ("inputs", [65537, 65537, 397705, 397705, 815269, 1]),
    ("inputs", [55763, 55763, 524289, 524289, 815269, 1]),
    ("inputs", [55763, 55763, 397705, 397705, 1048577, 1]),
    ("inputs", [55763, 55763, 397705, 397705, 815269, 2]),
    ("inputs", [55763, 1, 397705, 397705, 815269, 1]),
))
def test_noncanonical_or_unbounded_task_preserves_original_policy(key, value):
    tasks = _tasks()
    tasks[2][key] = value
    assert _create(tasks) is None


def test_unbounded_inventory_or_preexisting_class_observation_never_lowers():
    tasks = _tasks()
    assert _create([_task(i, 1, 1) for i in range(65)]) is None
    assert _create(tasks, width=1) is None
    assert _create(tasks, budget=1024 * MIB + 1) is None
    assert _create(tasks, observations=[(tasks[0]["class"], tasks[0]["inputs"], 100 * MIB)]) is None
    assert _create(tasks, observations=[("other-class", [], 100 * MIB)]) is not None


@pytest.mark.parametrize("variant", ("duplicate-completion", "invalid-peak", "changed-input", "underestimated-prior"))
def test_uncertain_or_unstable_completed_report_revokes_forecast(variant):
    tasks = _tasks()
    cover = _create(tasks)
    cover.record(0, tasks[0], 157753344)
    if variant == "duplicate-completion":
        cover.record(0, tasks[0], 100 * MIB)
    elif variant == "invalid-peak":
        cover.record(1, tasks[1], 0)
    elif variant == "changed-input":
        changed = deepcopy(tasks[1]); changed["inputs"] = [1, 1, 1, 1, 815269, 1]
        cover.record(1, changed, 100 * MIB)
    else:
        cover.record(1, tasks[1], 500 * MIB)
    cover.record(1, tasks[1], 100 * MIB)
    assert not cover.valid and cover.choose([2, 3, 4], tasks, [], 9, AVAILABLE) is None


def test_retry_or_new_explicit_floor_after_calibration_cannot_lower():
    tasks = _tasks()
    cover = _create(tasks)
    cover.record(0, tasks[0], 157753344)
    cover.record(1, tasks[1], 124735488)
    tasks[2]["retry_calibration"] = True
    tasks[2]["incomplete_peak_bytes"] = 180 * MIB
    assert cover.choose([2, 3, 4], tasks, [], 9, AVAILABLE) is None
    assert not cover.valid


def _run_owned_pool_model(tmp_path, monkeypatch, *, configured=True, corrupt_index=None,
                          tasks_override=None, peaks_override=None, calibration_count=2):
    """Real pool/reader/attempt-token path with deterministic modeled exits."""
    import os
    import time
    from pathlib import Path
    from pcc.frontends.python import pipeline_frontend_workers as workers
    from pcc.frontends.python import worker_process_pool as pool
    from pcc.frontends.python import worker_resource_plan as policy

    tasks = _tasks() if tasks_override is None else tasks_override
    owner_path = str(tmp_path)
    for index, task in enumerate(tasks):
        task["observation_owner"] = owner_path
        task["class"] = owner_path + "|owned-host|codegen|module-indexed|0|options"
        task["report_path"] = str(tmp_path / ("rss" + str(index)))
    monkeypatch.setenv(policy.TREE_STATE_ENV, str(tmp_path / "tree"))
    if configured:
        monkeypatch.setenv(policy.TREE_RECOVERY_ENV, "pcc.worker-tree-recovery.v1\t1.0,3.0\t4.0\t" + str(time.monotonic() + 10))
    else:
        monkeypatch.delenv(policy.TREE_RECOVERY_ENV, raising=False)
    monkeypatch.delenv(policy.TREE_ADMISSION_STATE_ENV, raising=False)
    owner = 96 * MIB
    budget = 1024 * MIB
    outside = budget - owner - policy.RSS_HEADROOM_BYTES - AVAILABLE
    monkeypatch.setattr(workers, "_coordinator_rss_bytes", lambda: owner)
    living, polls, launch_history = {}, {}, []
    peaks = ([157753344, 124735488, 171610112, 110927872, 91156480]
             if peaks_override is None else peaks_override)

    def read_tree(path, limit, owner_pid, active, after, include_owner=False, diagnostic=None):
        assert limit == budget and include_owner
        assert set(active) == set(living)
        return outside, {owner_pid: owner, **{pid: peaks[index] for pid, index in living.items()}}

    def start(specs, index):
        pid = 12000 + index
        assert pid not in living
        token = next(value.split("=", 1)[1] for value in specs[index][1]
                     if value.startswith(policy.RESOURCE_TOKEN_ENV + "="))
        assert len(token) == 64
        if index == corrupt_index:
            token = "f" * 64 if token != "f" * 64 else "e" * 64
        # The normal real reader must authenticate the PID/token and phase;
        # publishing complete early is NOT a completion until poll succeeds.
        Path(tasks[index]["report_path"]).write_text(
            policy.RESOURCE_REPORT_SCHEMA + "\n" + str(pid) + "\ncomplete\n"
            + str(peaks[index]) + "\n" + str(peaks[index]) + "\n" + token + "\n",
        )
        launch_history.append((index, tuple(sorted(living.values()))))
        living[pid] = index
        polls[pid] = 0
        return pid

    def poll(pid):
        index = living[pid]
        polls[pid] += 1
        # Two largest tasks must truly retire before any lower reservation.
        # Hold later tasks for several polls, so a real peer fit is visible.
        if index < calibration_count or polls[pid] >= 4:
            return 0
        return pool._WORKER_RUNNING

    def retire(pid):
        del living[pid]

    monkeypatch.setattr(policy, "read_tree_state", read_tree)
    monkeypatch.setattr(pool, "_start_resource_worker", start)
    monkeypatch.setattr(pool, "_poll_resource_worker", poll)
    monkeypatch.setattr(pool, "_retire_resource_worker", retire)
    monkeypatch.setattr(pool, "_stop_resource_worker", retire)
    monkeypatch.setattr(pool.time, "sleep", lambda _delay: None)
    observations = []
    if corrupt_index is not None:
        with pytest.raises(policy.WorkerMemoryError, match="completed worker did not publish final peak RSS"):
            pool.run_resource_worker_processes(["never-executed"] * len(tasks), tasks, 9, budget,
                                               observations=observations)
        return launch_history, observations
    pool.run_resource_worker_processes(["never-executed"] * len(tasks), tasks, 9, budget,
                                       observations=observations)
    assert not living and len(observations) == len(tasks)
    return launch_history, observations


def test_original_pool_recovers_peer_admission_only_after_verified_two_completions(tmp_path, monkeypatch):
    history, _ = _run_owned_pool_model(tmp_path, monkeypatch)
    assert history[:3] == [(0, ()), (1, ()), (2, ())]
    assert history[3] == (3, (2,)), history
    assert {index for index, _ in history} == set(range(5))


def test_original_pool_without_configured_guard_retains_serial_prior(tmp_path, monkeypatch):
    history, _ = _run_owned_pool_model(tmp_path, monkeypatch, configured=False)
    assert len(history) == 5 and all(not live for _, live in history)


def test_failed_pid_token_completed_report_cannot_authorize_lowering(tmp_path, monkeypatch):
    history, observations = _run_owned_pool_model(tmp_path, monkeypatch, corrupt_index=1)
    assert history == [(0, ()), (1, ())]
    assert len(observations) == 1


def _cohort_tasks():
    # The first shape is the exact #695 expanded source/AST fixture module.
    # Other rows are bounded model envelopes, not current CI manifests.
    return [_task(i, source, ast) for i, (source, ast) in enumerate((
        (66240, 500636), (48008, 360000), (47326, 355189),
        (28000, 245000), (17000, 145000), (13000, 110000), (5000, 30000),
    ))]


_COHORT_PEAKS = [183664640, 178576384, 125 * MIB, 120 * MIB,
                 105 * MIB, 95 * MIB, 80 * MIB]


def test_opaque_sibling_never_lowers_and_two_small_reports_recover_peers():
    from pcc.frontends.python import worker_resource_host_cover as host_cover

    tasks = _cohort_tasks()
    assert _create(tasks) is None  # Original strict factory retained.
    cover = CompletedSmallHostCodegenCover.create(
        tasks, [], 9, 1024 * MIB, permit_opaque=True)
    assert cover is not None and cover.partitioned
    cover.record(1, tasks[1], _COHORT_PEAKS[1])
    assert cover.choose([3, 4, 5, 6], tasks, [], 9, AVAILABLE) is None
    cover.record(2, tasks[2], _COHORT_PEAKS[2])
    assert cover.choose([0, 3, 4, 5, 6], tasks, [], 9, AVAILABLE) is None
    cover.record(0, tasks[0], _COHORT_PEAKS[0])
    demand = host_cover._cohort_forecast(cover.signatures[3])
    assert demand < peak_reservation(_COHORT_PEAKS[0])
    assert 2 * demand <= AVAILABLE
    assert cover.choose([6, 3, 4, 5], tasks, [], 9, AVAILABLE) == (3, demand, False)
    peer = host_cover._cohort_forecast(cover.signatures[4])
    assert cover.choose([4, 5, 6], tasks, [demand], 9, AVAILABLE) == (4, peer, False)
    assert cover.choose([5, 6], tasks, [demand, demand], 9, AVAILABLE) is None
    # A real small member that exceeds its new forecast permanently revokes
    # the cohort fallback, even though it still fits the older broad prior.
    cover.record(3, tasks[3], 183664640)
    assert cover.choose([4, 5, 6], tasks, [], 9, AVAILABLE) is None


@pytest.mark.parametrize("key,value", (
    ("retry_calibration", True), ("source_identity", "broken"), ("estimate_bytes", MIB),
))
def test_opaque_cohort_still_revokes_changed_identity_or_explicit_floor(key, value):
    tasks = _cohort_tasks()
    cover = CompletedSmallHostCodegenCover.create(
        tasks, [], 9, 1024 * MIB, permit_opaque=True)
    for index in range(3):
        cover.record(index, tasks[index], _COHORT_PEAKS[index])
    tasks[3][key] = value
    assert cover.choose([3, 4, 5, 6], tasks, [], 9, AVAILABLE) is None
    assert not cover.valid


def test_guarded_pool_opaque_sibling_still_requires_two_verified_small_completions(tmp_path, monkeypatch):
    history, _ = _run_owned_pool_model(
        tmp_path, monkeypatch, tasks_override=_cohort_tasks(),
        peaks_override=_COHORT_PEAKS, calibration_count=3,
    )
    assert history[:4] == [(0, ()), (1, ()), (2, ()), (3, ())]
    assert history[4] == (4, (3,)), history
    assert {index for index, _ in history} == set(range(7))
