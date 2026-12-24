"""Parking in a generator and through an Event field, on one carrier.

A streaming HTTP response waits between items for work done on another OS
thread: an engine thread produces tokens and sets an Event, and the virtual
thread that serves the response waits for it. That wait must park the virtual
thread, so the carrier keeps serving other virtual threads, and the waiting
code is naturally a generator over the items.

The compiled program runs each case on one carrier beside a ticker.
For the first three Event cases, a wait of 300 ms that parks lets the
40 ms ticker run. The imported-name case instead observes scheduler state
3 with an unset Event before spawning its ticker, which releases the OS
setter. A pre-set control must not count as a parked wait.

- A local ``threading.Event`` set by an OS thread parks and is woken.
- An Event read through an attribute (``feed.ready.wait()``), or through
  ``self`` in a method, parks too, also when the class was imported with
  ``from threading import Event``. A call of ``threading.Event()`` has the
  type its annotation names, so a field assigned one is known to hold one.
  Before, the field was dynamic and the wait held the carrier, although
  effect analysis treated the method as one that may park. A quick check
  reads the generated code for the same program: every Event wait in it is
  the parking one.
- A generator whose body parks cannot be iterated yet: calling it gives
  ``None`` (``TypeError: 'NoneType' object is not iterable``). A call of a
  may-park function is driven to its end as a parking child, and a source
  generator is driven the same way. Its parks also yield ``None``, as its
  values do, so a consumer could not tell them apart.

CPython has no virtual threads, so the expected output is the program's own.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

from tests.python.pcc1_gate import repo_root

PROGRAM = '''\
import sys
import threading
import time
from threading import Event as Signal

import pcc.virtual_thread as vt


class Feed:
    def __init__(self) -> None:
        self.ready = threading.Event()

    def wait_ready(self) -> None:
        self.ready.wait()


class Gate:
    def __init__(self) -> None:
        self.open = Signal()

    def wait_open(self) -> None:
        self.open.wait()


def set_later(event) -> None:
    time.sleep(0.3)
    event.set()


def set_feed_later(feed: Feed) -> None:
    time.sleep(0.3)
    feed.ready.set()


def set_gate_after_tick(gate: Gate, release, acknowledged) -> None:
    # A timeout only releases a broken blocking waiter so that the probe can
    # report failure instead of hanging. It never acknowledges the handoff.
    deadline = time.monotonic() + 8.0
    while not release.is_set() and time.monotonic() < deadline:
        time.sleep(0.01)
    if release.is_set():
        acknowledged.set()
    gate.open.set()


ticks = [0]


def ticker():
    i = 0
    while i < 10:
        vt.sleep_current(40)
        ticks[0] = ticks[0] + 1
        i = i + 1
    return 0


def local_event():
    event = threading.Event()
    worker = threading.Thread(target=set_later, args=(event,))
    worker.start()
    before = ticks[0]
    event.wait()
    return ticks[0] > before


def attribute_event():
    feed = Feed()
    worker = threading.Thread(target=set_feed_later, args=(feed,))
    worker.start()
    before = ticks[0]
    feed.ready.wait()
    return ticks[0] > before


def method_event():
    feed = Feed()
    worker = threading.Thread(target=set_feed_later, args=(feed,))
    worker.start()
    before = ticks[0]
    feed.wait_ready()
    return ticks[0] > before


def imported_event(gate: Gate):
    gate.wait_open()
    return True


def imported_tick(worker, gate: Gate, release):
    # Run on the same single carrier, after the driver observed a park.
    # Merely having a ticker ready before the wait would not prove this.
    parked = vt.state(worker) == 3 and vt.outcome(worker) == vt.OUTCOME_PENDING
    if parked and not gate.open.is_set():
        release.set()
        return True
    return False


def check_imported_event(preset: bool):
    gate = Gate()
    if preset:
        gate.open.set()
    release = threading.Event()
    acknowledged = threading.Event()
    setter = threading.Thread(target=set_gate_after_tick,
                              args=(gate, release, acknowledged))
    setter.start()
    worker = vt.spawn(imported_event, gate)
    vt.run(1, 1000000)
    parked = vt.state(worker) == 3 and vt.outcome(worker) == vt.OUTCOME_PENDING
    parked = parked and not gate.open.is_set()
    tick = vt.spawn(imported_tick, worker, gate, release)
    vt.run(1, 1000000)
    ticked = vt.outcome(tick) == vt.OUTCOME_RETURNED and vt.result(tick) is True
    # Clean up even when the park/tick check failed.
    release.set()
    setter.join(timeout=10)
    started = time.time()
    while vt.outcome(worker) == vt.OUTCOME_PENDING and time.time() - started < 10.0:
        vt.run(1, 1000000)
    returned = vt.outcome(worker) == vt.OUTCOME_RETURNED and vt.result(worker) is True
    return (parked and ticked and acknowledged.is_set() and not setter.is_alive()
            and gate.open.is_set() and returned)


def parking_values():
    i = 0
    while i < 3:
        vt.sleep_current(20)
        yield i
        i = i + 1


def parking_generator():
    total = 0
    for value in parking_values():
        total = total + value + 1
    return total


def report(name, worker) -> None:
    outcome = vt.outcome(worker)
    if outcome == vt.OUTCOME_RETURNED:
        print(name, "returned", vt.result(worker))
    else:
        print(name, "outcome", outcome, repr(vt.exception(worker)))

'''

# ``run`` returns when only timers remain, so each case drives it until its
# worker has an outcome.
PROGRAM += '\npreset_imported = len(sys.argv) > 1 and sys.argv[1] == "--preset-imported-event"\n'
for _name in ("local_event", "attribute_event", "method_event", "parking_generator"):
    PROGRAM += f'''
if not preset_imported:
    started = time.time()
    worker = vt.spawn({_name})
    vt.spawn(ticker)
    while vt.outcome(worker) == 0 and time.time() - started < 10.0:
        vt.run(1, 1000000)
    report("{_name}", worker)
'''
PROGRAM += '\nprint("imported_event returned", check_imported_event(preset_imported))\n'


# The resumable bodies that wait on an Event. Each must call only the parking
# wait; the blocking one would hold the carrier.
WAITING_BODIES = (
    "local_event", "attribute_event", "Feed_wait_ready", "Gate_wait_open",
)


def test_every_event_wait_in_a_resumable_function_parks(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "park.py"
    source.write_text(PROGRAM, encoding="utf-8")
    llvm = tmp_path / "park.ll"
    compile_python(str(source), str(llvm), emit_llvm_only=True, recursive_stdlib=True)
    text = llvm.read_text(encoding="utf-8")
    waits = {}
    for match in re.finditer(r"^define [^\n]*@user_park_(\w+?)__gen_resume\(.*?^}", text, re.M | re.S):
        calls = set(re.findall(r"@(py_threading_event_wait\w*)\(", match.group(0)))
        if calls:
            waits[match.group(1)] = calls
    assert waits == {name: {"py_threading_event_wait_vthread"} for name in WAITING_BODIES}
    # Thread.start(), compiled from the threading provider, waits for its OS thread.
    program = re.findall(r"^define [^\n]*@user_park_.*?^}", text, re.M | re.S)
    assert program and not [body for body in program if "@py_threading_event_wait(" in body]


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory) -> dict:
    tmp_path = tmp_path_factory.mktemp("vthread_park")
    source = tmp_path / "park.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "park"
    env = dict(os.environ, PCC_NO_AUTO_PCC1="1")
    env.pop("PCC_WITH_THREADS", None)
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self", str(source), "-o", str(binary)],
        cwd=repo_root(), text=True, capture_output=True, timeout=900, env=env,
    )
    assert build.returncode == 0, build.stdout[-2000:] + build.stderr[-2000:]
    run = subprocess.run([str(binary)], text=True, capture_output=True, timeout=120)
    assert run.returncode == 0, run.stderr[-2000:]
    # An event set before the first wait is legal, but cannot certify parking.
    # Use the same emitted executable to verify the witness rejects that race.
    preset = subprocess.run([str(binary), "--preset-imported-event"],
                            text=True, capture_output=True, timeout=120)
    assert (preset.returncode, preset.stdout, preset.stderr) == (
        0, "imported_event returned False\n", "",
    )
    lines = {}
    for line in run.stdout.splitlines():
        name, _, rest = line.partition(" ")
        lines[name] = rest
    return lines


@pytest.mark.integration
def test_a_local_event_set_by_an_os_thread_parks_its_waiter(outcomes):
    assert outcomes["local_event"] == "returned True"


@pytest.mark.integration
def test_an_event_read_through_an_attribute_parks_its_waiter(outcomes):
    assert outcomes["attribute_event"] == "returned True"


@pytest.mark.integration
def test_an_event_field_waited_on_in_a_method_parks_its_waiter(outcomes):
    assert outcomes["method_event"] == "returned True"


@pytest.mark.integration
def test_an_event_imported_by_name_parks_its_waiter(outcomes):
    assert outcomes["imported_event"] == "returned True"


@pytest.mark.integration
@pytest.mark.xfail(strict=True, reason="calling a generator whose body parks gives None")
def test_a_generator_whose_body_parks_yields_its_items(outcomes):
    assert outcomes["parking_generator"] == "returned 6"
