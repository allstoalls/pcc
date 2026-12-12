"""A peer cancelled only to make room keeps its forecast for the retry.

When live growth pushes the active reservations over the available bytes,
the pool stops its youngest restartable worker. If that worker's charge never
exceeded the forecast it was admitted with, the forecast still stands: it
queues again with it and starts as soon as it fits beside the survivors. Only
a worker that outgrew its own forecast, or one cancelled a second time, gets
the exclusive retry that waits for every peer to drain.

Native Stage2 at 002aeff9d with the input-cost PCO prior: a frontend worker
grew 195 MB past its forecast, the pool cancelled a PCO worker at 247 MB of
its 1836 MB forecast, and that retry drained the pool, then ran alone on the
whole 12.5 GB budget: about 210 s of serial work, twice in 485 s.
"""

import os

import pytest

from pcc.frontends.python import pipeline_frontend_workers as workers
from pcc.frontends.python import worker_process_pool as pool
from pcc.frontends.python import worker_resource_plan as policy


MIB = 1024 * 1024
OWNER = 64 * MIB
AVAILABLE = 1700 * MIB
FORECASTS = (600 * MIB, 550 * MIB, 500 * MIB)
# A peak whose padded charge (25% plus 128 MiB) is 900 MiB: 900 + 550 + 500
# exceeds the 1700 MiB available, 900 + 550 and 900 + 500 do not. The second
# growth pads to 1400 MiB, which leaves no room for task 2's 500.
GROWN_PEAK = (900 - 128) * MIB * 4 // 5
REGROWN_PEAK = (1400 - 128) * MIB * 4 // 5


def _run(tmp_path, monkeypatch, *, victim_peak, regrow_after_retry=False):
    """Run the real admission loop; replace only processes and the clock.

    Task 0 grows past its forecast at t+1 s and retires at t+10 s; task 1
    retires at t+3 s; task 2 is the youngest peer. Every attempt of task 2
    reports victim_peak and finishes 2 s after it starts.
    """
    owner_pid = os.getpid()
    trace = tmp_path / "events"
    tasks = [
        {"class": "requeue-" + str(index), "inputs": [3 - index],
         "estimate_bytes": FORECASTS[index], "restartable": True,
         "report_path": str(tmp_path / ("rss" + str(index)))}
        for index in range(3)
    ]
    live, started, stopped = {}, [], []

    class Clock:
        now = 100.0

        def monotonic(self):
            return self.now

        def sleep(self, seconds):
            self.now += seconds

    clock = Clock()

    def report(item, peak, phase="running"):
        with open(tasks[item["index"]]["report_path"], "w") as stream:
            stream.write(policy.RESOURCE_REPORT_SCHEMA + "\n" + str(item["pid"])
                         + "\n" + phase + "\n" + str(peak) + "\n" + str(peak)
                         + "\n" + item["token"] + "\n")

    def peak_of(item):
        if item["index"] == 0:
            if clock.now >= 101.0 and (not regrow_after_retry or clock.now < 103.5):
                return GROWN_PEAK
            if regrow_after_retry and clock.now >= 103.5:
                # Grow again once task 2's retry runs beside task 0.
                return REGROWN_PEAK
            return 16 * MIB
        return victim_peak if item["index"] == 2 else 16 * MIB

    def start(specs, index):
        pid = owner_pid + 100 + len(started)
        token = next(value.split("=", 1)[1] for value in specs[index][1]
                     if value.startswith(policy.RESOURCE_TOKEN_ENV + "="))
        item = {"pid": pid, "index": index, "token": token, "started": clock.now}
        live[pid] = item
        started.append(item)
        report(item, peak_of(item))
        return pid

    def finish_time(item):
        if item["index"] == 0:
            return 110.0
        if item["index"] == 1:
            return 103.0
        return item["started"] + 2.0

    def poll(pid):
        item = live[pid]
        if clock.now < finish_time(item):
            report(item, peak_of(item))
            return pool._WORKER_RUNNING
        report(item, peak_of(item), "complete")
        return 0

    def retire(pid):
        live.pop(pid)

    def stop(pid):
        stopped.append(pid)
        live.pop(pid)

    monkeypatch.setattr(workers, "_coordinator_rss_bytes", lambda: OWNER)
    monkeypatch.setattr(policy, "time", clock)
    monkeypatch.setattr(pool, "time", clock)
    monkeypatch.setattr(pool, "_start_resource_worker", start)
    monkeypatch.setattr(pool, "_poll_resource_worker", poll)
    monkeypatch.setattr(pool, "_retire_resource_worker", retire)
    monkeypatch.setattr(pool, "_stop_resource_worker", stop)
    monkeypatch.setenv("PCC_PY_FRONTEND_WORKER_TIMING", "0")
    monkeypatch.delenv(policy.TREE_STATE_ENV, raising=False)
    monkeypatch.delenv(policy.TREE_RECOVERY_ENV, raising=False)
    budget = AVAILABLE + OWNER + policy.RSS_HEADROOM_BYTES
    assert policy.available_worker_bytes(budget, OWNER) == AVAILABLE
    pool.run_resource_worker_processes(
        ["unused-command"] * 3, tasks, 3, budget,
        observations=[], trace_path=str(trace),
    )
    assert not live
    events = [line.split("\t") for line in trace.read_text().splitlines()]
    return events, started, stopped, tasks


def _rows(events, kind, index):
    return [row for row in events if row[0] == kind and row[1] == str(index)]


def _positions(events):
    # Trace order, not the virtual clock: one tick can retire and start.
    return {(row[0], row[1]): position for position, row in enumerate(events)
            if row[0] == "retire"}


def test_a_peer_within_its_forecast_retries_beside_the_survivors(tmp_path, monkeypatch):
    events, started, stopped, tasks = _run(tmp_path, monkeypatch, victim_peak=16 * MIB)
    assert [item["index"] for item in started[:3]] == [0, 1, 2]
    cancels = [row for row in events if row[0] == "cancel"]
    assert [row[1] for row in cancels] == ["2"] and len(stopped) == 1
    # The victim's charge was still its forecast when it was stopped.
    assert int(cancels[0][3]) == FORECASTS[2]
    starts = _rows(events, "start", 2)
    assert len(starts) == 2
    # Its retry keeps the forecast and starts once task 1 has retired, while
    # the grown task 0 still runs: no drain, no whole-budget reservation.
    assert int(starts[1][3]) == FORECASTS[2]
    retired = _positions(events)
    retry = events.index(starts[1])
    assert retired["retire", "1"] < retry < retired["retire", "0"]
    assert not tasks[2].get("retry_calibration", False)


def test_a_peer_that_outgrew_its_forecast_keeps_the_exclusive_retry(tmp_path, monkeypatch):
    # 420 MiB pads to 653 MiB, past the 500 MiB forecast: the stopped attempt
    # disproved it, so the retry waits for every peer and takes the budget.
    events, started, stopped, tasks = _run(tmp_path, monkeypatch, victim_peak=420 * MIB)
    cancels = [row for row in events if row[0] == "cancel"]
    assert [row[1] for row in cancels] == ["2"]
    assert int(cancels[0][3]) == policy.peak_reservation(420 * MIB) > FORECASTS[2]
    starts = _rows(events, "start", 2)
    assert len(starts) == 2
    assert events.index(starts[1]) > _positions(events)["retire", "0"]
    assert int(starts[1][3]) == AVAILABLE


def test_a_peer_cancelled_twice_gets_the_exclusive_retry(tmp_path, monkeypatch):
    events, started, stopped, tasks = _run(
        tmp_path, monkeypatch, victim_peak=16 * MIB, regrow_after_retry=True,
    )
    cancels = [row for row in events if row[0] == "cancel"]
    assert [row[1] for row in cancels] == ["2", "2"]
    starts = _rows(events, "start", 2)
    assert len(starts) == 3
    retired = _positions(events)
    assert events.index(starts[1]) < retired["retire", "0"] < events.index(starts[2])
    assert int(starts[2][3]) == AVAILABLE
