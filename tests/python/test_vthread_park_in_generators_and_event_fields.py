"""Parking in a generator and through an Event field, on one carrier.

A streaming HTTP response waits between items for work done on another OS
thread: an engine thread produces tokens and sets an Event, and the virtual
thread that serves the response waits for it. That wait must park the virtual
thread, so the carrier keeps serving other virtual threads, and the waiting
code is naturally a generator over the items.

The compiled program runs each case on one carrier beside a ticker that
sleeps 40 ms per tick. A wait of 300 ms that parks lets the ticker run; a wait
that holds the carrier sees no tick at all.

- A local ``threading.Event`` set by an OS thread parks and is woken.
- An Event read through an attribute (``feed.ready.wait()``), or through
  ``self`` in a method, holds the carrier: it is lowered to the blocking wait,
  although the method is analysed as one that may park.
- A generator whose body parks cannot be iterated: calling it gives ``None``
  (``TypeError: 'NoneType' object is not iterable``).

CPython has no virtual threads, so the expected output is the program's own.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.python.pcc1_gate import repo_root

pytestmark = pytest.mark.integration

PROGRAM = '''\
import threading
import time

import pcc.virtual_thread as vt


class Feed:
    def __init__(self) -> None:
        self.ready = threading.Event()

    def wait_ready(self) -> None:
        self.ready.wait()


def set_later(event) -> None:
    time.sleep(0.3)
    event.set()


def set_feed_later(feed: Feed) -> None:
    time.sleep(0.3)
    feed.ready.set()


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
for _name in ("local_event", "attribute_event", "method_event", "parking_generator"):
    PROGRAM += f'''
started = time.time()
worker = vt.spawn({_name})
vt.spawn(ticker)
while vt.outcome(worker) == 0 and time.time() - started < 10.0:
    vt.run(1, 1000000)
report("{_name}", worker)
'''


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
    lines = {}
    for line in run.stdout.splitlines():
        name, _, rest = line.partition(" ")
        lines[name] = rest
    return lines


def test_a_local_event_set_by_an_os_thread_parks_its_waiter(outcomes):
    assert outcomes["local_event"] == "returned True"


@pytest.mark.xfail(strict=True, reason="an Event read through an attribute is waited on with the carrier held")
def test_an_event_read_through_an_attribute_parks_its_waiter(outcomes):
    assert outcomes["attribute_event"] == "returned True"


@pytest.mark.xfail(strict=True, reason="self.<event>.wait() in a method is lowered to the blocking wait")
def test_an_event_field_waited_on_in_a_method_parks_its_waiter(outcomes):
    assert outcomes["method_event"] == "returned True"


@pytest.mark.xfail(strict=True, reason="calling a generator whose body parks gives None")
def test_a_generator_whose_body_parks_yields_its_items(outcomes):
    assert outcomes["parking_generator"] == "returned 6"
