"""Cleanup after cancellation may wait like any other virtual-thread code.

Cancellation raises GeneratorExit once at the innermost parked call.  The
``finally`` blocks it runs through are ordinary code of the same virtual
thread: they may sleep, join another thread or wait for an event, also when
several parking calls are nested.  The thread stays unfinished meanwhile and
ends CANCELLED, whatever its cleanup returned, unless the cleanup raised.
"""

import subprocess
import textwrap

import pytest


NESTED = """
    import pcc.virtual_thread as vt
    from threading import Event

    log: list = []

    def child(gate) -> int:
        vt.sleep_current(20)
        log.append("child done")
        gate.set()
        return 5

    def inner(gate) -> None:
        try:
            vt.sleep_current(60_000)
        finally:
            log.append("inner cleanup")
            vt.sleep_current(5)
            log.append("inner slept")

    def middle(gate) -> None:
        try:
            inner(gate)
            log.append("unreachable")
        finally:
            task = vt.spawn(child, gate)
            log.append("joined " + str(vt.join(task)))
            gate.wait()
            log.append("event seen")

    def outer(gate) -> int:
        try:
            middle(gate)
        except BaseException as error:
            log.append("outer saw " + type(error).__name__)
            vt.sleep_current(1)
            return 9
        return 1

    def killer(target) -> bool:
        vt.sleep_current(5)
        first = vt.cancel(target)
        vt.sleep_current(3)
        again = vt.cancel(target)
        return first and not again

    gate = Event()
    target = vt.spawn(outer, gate)
    stopper = vt.spawn(killer, target)
    while vt.outcome(target) == vt.OUTCOME_PENDING or vt.outcome(stopper) == vt.OUTCOME_PENDING:
        vt.run(CARRIERS, 1_000)
    print(vt.outcome(target) == vt.OUTCOME_CANCELLED, vt.result(stopper))
    print("; ".join(log))
"""


ERROR = """
    import pcc.virtual_thread as vt

    def worker() -> None:
        try:
            vt.sleep_current(60_000)
        finally:
            vt.sleep_current(2)
            raise ValueError("cleanup failed")

    def swallow() -> int:
        while True:
            try:
                vt.sleep_current(60_000)
            except GeneratorExit:
                vt.sleep_current(2)
                return 3

    def stop(target) -> None:
        vt.sleep_current(3)
        vt.cancel(target)

    failing = vt.spawn(worker)
    quiet = vt.spawn(swallow)
    a = vt.spawn(stop, failing)
    b = vt.spawn(stop, quiet)
    while vt.outcome(failing) == vt.OUTCOME_PENDING or vt.outcome(quiet) == vt.OUTCOME_PENDING:
        vt.run(CARRIERS, 1_000)
    print(vt.outcome(failing) == vt.OUTCOME_RAISED, repr(vt.exception(failing)))
    print(vt.outcome(quiet) == vt.OUTCOME_CANCELLED, vt.result(quiet))
"""


# A stale registration on the abandoned event must not end a wait of the
# cleanup early: the event is set while the cleanup sleeps.
STALE = """
    import pcc.virtual_thread as vt
    from threading import Event
    from time import monotonic

    def worker(event) -> float:
        started = 0.0
        try:
            event.wait()
        finally:
            started = monotonic()
            vt.sleep_current(60)
            slept.append(monotonic() - started >= 0.055)

    def driver(target, event) -> None:
        vt.sleep_current(3)
        vt.cancel(target)
        vt.sleep_current(3)
        event.set()

    slept: list = []
    event = Event()
    target = vt.spawn(worker, event)
    helper = vt.spawn(driver, target, event)
    while vt.outcome(target) == vt.OUTCOME_PENDING:
        vt.run(CARRIERS, 1_000)
    print(slept, vt.outcome(target) == vt.OUTCOME_CANCELLED)
"""


# Cancel requests race with threads that are just parking, on every carrier.
RACE = """
    import pcc.virtual_thread as vt
    from threading import Lock

    lock = Lock()
    counts: list = [0, 0]

    def note(index: int) -> None:
        lock.acquire()
        counts[index] += 1
        lock.release()

    def leaf(number: int) -> None:
        for turn in range(1_000_000):
            if (number + turn) % 3 == 0:
                vt.yield_now()
            else:
                vt.sleep_current(number % 2)

    def worker(number: int) -> None:
        note(0)
        try:
            leaf(number)
        finally:
            vt.yield_now()
            vt.sleep_current(1)
            note(1)

    def cancel_all(tasks) -> None:
        for task in tasks:
            vt.yield_now()
            while not vt.cancel(task):
                vt.yield_now()

    tasks = [vt.spawn(worker, number) for number in range(400)]
    stopper = vt.spawn(cancel_all, tasks)
    while True:
        vt.run(CARRIERS, 10_000)
        pending = [task for task in tasks if vt.outcome(task) == vt.OUTCOME_PENDING]
        if not pending and vt.outcome(stopper) != vt.OUTCOME_PENDING:
            break
    print(counts[0] == counts[1], all(vt.outcome(task) == vt.OUTCOME_CANCELLED for task in tasks))
"""


def _run(tmp_path, compile_program, archive, program, carriers):
    source = tmp_path / "program.py"
    source.write_text(
        textwrap.dedent(program).replace("CARRIERS", str(carriers)), encoding="utf-8",
    )
    binary = tmp_path / "program"
    compile_program(str(source), str(binary), backend="self", runtime_archive=str(archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, (result.stdout, result.stderr)
    return result.stdout


@pytest.mark.parametrize("carriers", [1, 4])
def test_nested_cleanup_parks_after_cancellation(
    tmp_path, python_program_compiler, pcc_runtime_archive, carriers,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, NESTED, carriers)
    assert output.splitlines() == [
        "True True",
        "inner cleanup; inner slept; child done; joined 5; event seen; outer saw GeneratorExit",
    ]


@pytest.mark.parametrize("carriers", [1, 4])
def test_parked_cleanup_decides_the_outcome(
    tmp_path, python_program_compiler, pcc_runtime_archive, carriers,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, ERROR, carriers)
    assert output.splitlines() == ["True ValueError('cleanup failed')", "True None"]


@pytest.mark.parametrize("carriers", [1, 4])
def test_abandoned_event_does_not_wake_the_cleanup(
    tmp_path, python_program_compiler, pcc_runtime_archive, carriers,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, STALE, carriers)
    assert output == "[True] True\n"


def test_cancellation_racing_with_parks_runs_every_cleanup_once(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, RACE, 4)
    assert output == "True True\n"
