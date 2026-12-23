"""A stop's owner waits on a condition of its own; an arrival wakes only it.

pcc_stop_the_world returns once every other mutator is parked or exited. Its
owner used to wait on the world condition, where parked peers wait for the
resume, so each arrival broadcast that condition: k arrivals woke the owner
up to k times and the peers already parked about k*k/2 times, each woken
thread taking the world lock only to wait again, and the last arrival queued
for the lock behind them. Now the owner waits on its ready condition, an
arrival signals it once, when the last peer is in, and nothing an arrival
does wakes a parked peer.

These run the kernel's own bodies in the world model of
test_runtime_log_thread_wiring.py, recording which condition each wait,
signal and broadcast names.
"""
from __future__ import annotations

import pytest

from tests.python.test_runtime_log_thread_wiring import SuspendTripwire, WorldTraceModel


def _model(live, exited, stopped, active):
    model = WorldTraceModel(stopped=stopped, owner=2 if stopped else 0)
    model.state.update(
        pcc_live_thread_count_py=live,
        pcc_exited_thread_count_py=exited,
        pcc_world_lock_py="world-lock",
        pcc_world_cond_py="world-cond",
        pcc_world_ready_cond_py="ready-cond",
        pcc_world_active_ready_cond_py=active,
    )
    record = {"wait": [], "signal": [], "broadcast": []}
    model_wait = model.wait

    def wait(cond, lock):
        record["wait"].append(cond)
        return model_wait(cond, lock)

    model.namespace.update(
        pthread_cond_wait=wait,
        pcc_cond_wait=wait,
        pcc_cond_signal=lambda cond: record["signal"].append(cond) or 0,
        pcc_cond_broadcast=lambda cond: record["broadcast"].append(cond) or 0,
    )
    return model, record


def _arrive(model, count):
    def arrive():
        for _ in range(count):
            model.state["pcc_parked_thread_count_py"] += 1
            model.namespace["_notify_stop_owner_ready"]()
    return arrive


@pytest.mark.parametrize("live,exited,batches", (
    (8, 0, (3, 4)),
    (8, 2, (1, 4)),
    (2, 0, (1,)),
))
def test_owner_waits_on_its_ready_condition_and_wakes_once(live, exited, batches):
    model, record = _model(live, exited, stopped=False, active=None)
    # Each model wait returns after one batch of arrivals, as a spurious
    # wakeup would: the owner checks its predicate again.
    model.wait_callbacks = [_arrive(model, count) for count in batches]
    assert model.namespace["pcc_stop_the_world"]() == 0
    assert record["wait"] == ["ready-cond"] * len(batches)
    # One signal, from the arrival that completed the stop.
    assert record["signal"] == ["ready-cond"]
    # The stop's own broadcast, for waiters of an earlier epoch; no arrival
    # broadcast anything.
    assert record["broadcast"] == ["world-cond"]
    assert model.state["pcc_world_active_ready_cond_py"] == "ready-cond"

    assert model.namespace["pcc_resume_world"]() == 0
    assert record["broadcast"] == ["world-cond", "world-cond"]
    assert model.state["pcc_world_active_ready_cond_py"] is None


@pytest.mark.parametrize("parked_before,signals", ((0, []), (5, []), (6, ["ready-cond"])))
def test_a_parking_peer_signals_only_the_owner_and_only_when_last(parked_before, signals):
    # A stop of eight live threads held by thread 2: this peer, thread 1,
    # parks at a safepoint and sleeps until the resume.
    model, record = _model(8, 0, stopped=True, active="ready-cond")
    model.state["pcc_parked_thread_count_py"] = parked_before
    model.wait_callbacks = [model.resume]
    model.namespace["pcc_thread_safepoint"]()
    assert record["wait"] == ["world-cond"]
    assert record["signal"] == signals
    assert record["broadcast"] == []


@pytest.mark.parametrize("entry", ("pcc_stop_the_world", "pcc_thread_safepoint"))
def test_a_thread_in_a_blocking_region_neither_stops_nor_parks(entry):
    # It is counted as gone already: counted once more, it would stand for a
    # thread that still runs.
    model, _ = _model(8, 1, stopped=entry == "pcc_thread_safepoint", active="ready-cond")
    model.record_state = 2
    before = model.state["pcc_parked_thread_count_py"], model.state["pcc_stop_epoch_py"]
    with pytest.raises(SuspendTripwire):
        model.namespace[entry]()
    assert before == (model.state["pcc_parked_thread_count_py"], model.state["pcc_stop_epoch_py"])
