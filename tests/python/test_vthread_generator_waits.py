"""A generator that waits in a virtual thread, stepped in every way.

The body of a source generator can wait like any other function. The function
that steps it then waits with it, on the same virtual thread, and goes on when
the body yields: a wait never reaches the consumer as a value. The program below
runs each case on one carrier and prints what the consumer saw. CPython has no
virtual threads, so the expected values are the program's own.

- ``for``, ``next(it)``, ``next(it, default)``, ``pcc.virtual_thread.call(next,
  it)``, ``yield from`` and a comprehension all wait with the generator.
- ``None`` is an ordinary item.
- An exception, a return value and a ``StopIteration`` that a function raises
  after a wait arrive unchanged.
- While it waits, the generator is executing: another virtual thread that steps
  it gets ``ValueError``, and ``gi_running`` is true.
- Cancelling the consumer raises ``GeneratorExit`` where the generator waits; its
  cleanup may wait too and ends before the consumer's.
- A function that cannot be suspended gets a ``RuntimeError`` that names the way
  out, and the generator is closed.
- Generators, methods and functions of another module behave the same, also when
  they are called through the module (``parts.items(2)``).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

from tests.python.pcc1_gate import repo_root

PARTS = '''\
import pcc.virtual_thread as vt


def items(n):
    i = 0
    while i < n:
        vt.sleep_current(2)
        yield i
        i = i + 1


def twice(n):
    vt.sleep_current(2)
    return n * 2


class Source:
    def __init__(self, n):
        self.n = n

    def stream(self):
        for x in items(self.n):
            yield x + 100

    def size(self):
        vt.sleep_current(2)
        return self.n
'''

PROGRAM = '''\
import parts
import pcc.virtual_thread as vt
from parts import Source, items as far_items, twice


def items(n, log):
    i = 0
    try:
        while i < n:
            vt.sleep_current(2)
            yield i
            i = i + 1
        yield None
    finally:
        log.append("closing")
        vt.sleep_current(2)
        log.append("closed")
    return "end"


def by_for():
    log = []
    out = [log]
    for x in items(2, log):
        out.append(x)
    return out


def by_next():
    it = items(1, [])
    out = []
    while True:
        try:
            out.append(next(it))
        except StopIteration as stop:
            out.append(stop.value)
            return out


def by_default():
    it = items(0, [])
    return next(it, "default"), next(it, "default"), next(it, "default")


class Reader:
    def __init__(self, source):
        self.source = source

    def read(self):
        return vt.call(next, self.source, "gone")

    def chunks(self):
        for x in self.source:
            vt.sleep_current(1)
            yield "chunk", x


def by_call():
    reader = Reader(items(1, []))
    return reader.read(), reader.read(), reader.read()


def by_chain():
    return [x for x in Reader(items(1, [])).chunks()]


def delegate():
    got = yield from items(1, [])
    yield "returned " + got


def by_yield_from():
    source = delegate()
    return [x for x in source]


def by_nesting():
    out = []
    for x in items(1, []):
        for y in items(1, []):
            out.append((x, y))
    else:
        out.append("else")
    return out


def failing():
    vt.sleep_current(2)
    yield 1
    vt.sleep_current(2)
    raise ValueError("boom")


def by_failure():
    out = []
    try:
        for x in failing():
            out.append(x)
    except ValueError as error:
        out.append(str(error))
    return out


def stops():
    vt.sleep_current(2)
    raise StopIteration(7)


def by_raised_stop():
    try:
        value = stops()
    except StopIteration as stop:
        return "raised", stop.value
    return "returned", value


shared = far_items(3)


def step_shared():
    try:
        return vt.call(next, shared)
    except ValueError as error:
        return str(error)


def look_at_shared():
    vt.sleep_current(1)
    return shared.gi_running


def by_far_module():
    source = Source(2)
    out = [x for x in far_items(2)]
    for x in parts.items(2):
        out.append(x)
    for x in source.stream():
        out.append(x)
    return out, source.size(), twice(4), parts.twice(5)


events = []


def consume():
    try:
        for x in items(1000, events):
            events.append("item")
    finally:
        events.append("consumer done")


def delegated():
    try:
        yield from items(1000, events)
    finally:
        events.append("delegate done")


def consume_delegated():
    source = delegated()
    try:
        while True:
            next(source)
            events.append("item")
    finally:
        events.append("consumer done")


def cancel_later(worker):
    vt.sleep_current(9)
    vt.cancel(worker)


def total(source):
    n = 0
    for x in source:
        n = n + 1
    return n


def by_plain_function():
    source = items(2, [])
    try:
        return total(source)
    except RuntimeError as error:
        return str(error), next(source, "finished")


def finish(worker):
    while vt.outcome(worker) == vt.OUTCOME_PENDING:
        vt.run(1, 1000000)
    if vt.outcome(worker) == vt.OUTCOME_RETURNED:
        return vt.result(worker)
    return vt.outcome(worker), repr(vt.exception(worker))


print("for", finish(vt.spawn(by_for)))
print("next", finish(vt.spawn(by_next)))
print("default", finish(vt.spawn(by_default)))
print("call", finish(vt.spawn(by_call)))
print("chain", finish(vt.spawn(by_chain)))
print("yield_from", finish(vt.spawn(by_yield_from)))
print("nesting", finish(vt.spawn(by_nesting)))
print("failure", finish(vt.spawn(by_failure)))
print("raised_stop", finish(vt.spawn(by_raised_stop)))
first = vt.spawn(step_shared)
second = vt.spawn(step_shared)
look = vt.spawn(look_at_shared)
print("shared", finish(first), finish(second), finish(look), shared.gi_running)
print("far_module", finish(vt.spawn(by_far_module)))
for name, function in (("cancel", consume), ("cancel_delegated", consume_delegated)):
    if function is consume:
        worker = vt.spawn(consume)
    else:
        worker = vt.spawn(consume_delegated)
    vt.spawn(cancel_later, worker)
    outcome = finish(worker)
    print(name, outcome[0] == vt.OUTCOME_CANCELLED, events[0], [e for e in events if e != "item"])
    events.clear()
print("plain_function", finish(vt.spawn(by_plain_function)))
'''

EXPECTED = {
    "for": "[['closing', 'closed'], 0, 1, None]",
    "next": "[0, None, 'end']",
    "default": "(None, 'default', 'default')",
    "call": "(0, None, 'gone')",
    "chain": "[('chunk', 0), ('chunk', None)]",
    "yield_from": "[0, None, 'returned end']",
    "nesting": "[(0, 0), (0, None), (None, 0), (None, None), 'else']",
    "failure": "[1, 'boom']",
    "raised_stop": "('raised', 7)",
    "shared": "0 generator already executing True False",
    "far_module": "([0, 1, 0, 1, 100, 101], 2, 8, 10)",
    "cancel": "True item ['closing', 'closed', 'consumer done']",
    "cancel_delegated": "True item ['closing', 'closed', 'delegate done', 'consumer done']",
    "plain_function": "('a generator has to wait, but its caller cannot be suspended; a virtual thread"
                      " can wait in pcc.virtual_thread.call(next, iterator)', 'finished')",
}


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory) -> dict:
    tmp_path = tmp_path_factory.mktemp("generator_waits")
    (tmp_path / "parts.py").write_text(PARTS, encoding="utf-8")
    source = tmp_path / "waits.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "waits"
    env = dict(os.environ, PCC_NO_AUTO_PCC1="1")
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self", str(source), "-o", str(binary)],
        cwd=repo_root(), text=True, capture_output=True, timeout=900, env=env,
    )
    assert build.returncode == 0, build.stdout[-2000:] + build.stderr[-2000:]
    run = subprocess.run([str(binary)], text=True, capture_output=True, timeout=120)
    assert (run.returncode, run.stderr) == (0, ""), run.stdout + run.stderr[-2000:]
    return dict(line.split(" ", 1) for line in run.stdout.splitlines())


@pytest.mark.integration
@pytest.mark.parametrize("case", list(EXPECTED))
def test_a_generator_that_waits(outcomes, case):
    assert outcomes[case] == EXPECTED[case]


def test_a_wait_and_a_yield_store_different_states(tmp_path):
    """The mark that tells them apart costs nothing: it is part of the constant
    that the generator stores with its state anyway."""
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "parts.py"
    source.write_text(PARTS, encoding="utf-8")
    llvm = tmp_path / "parts.ll"
    compile_python(str(source), str(llvm), emit_llvm_only=True, recursive_stdlib=True)
    text = llvm.read_text(encoding="utf-8")

    def waits(function):
        body = re.search(r"^define [^\n]*@user_parts_" + function + r"__gen_resume\(.*?^}", text, re.M | re.S)
        lines = re.findall(r"^.*(?:@py_gen_set_state\(| = phi i64 ).*$", body.group(0), re.M)
        words = [int(word) for line in lines for word in re.findall(r"(?:\[|, i64) (\d+)", line)]
        # The line of the source is above the state and this mark.
        return [word >> 21 & 1 for word in words if word >> 42]

    assert sorted(waits("items")) == [0, 1]
    # A function without a source yield has no consumer to tell apart from.
    assert waits("twice") == [0]
