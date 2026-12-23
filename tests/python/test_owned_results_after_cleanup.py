"""An owned call result can feed another call after its producer's cleanup.

A method-call operand accepted a call result only when the call was the last
instruction emitted, a rule for collectors that moved objects. A producer that
checked for an exception or released its own operands first was refused
("slot-call Call lacks an immediate owned-result handoff"), so
``a, b = self.d.pop(key)`` and ``base64.b64encode(os.urandom(16)).decode()``
did not compile. ``functools.partial``, ``functools.update_wrapper`` and
``contextvars.ContextVar`` did not record that they return a new object, and
``functools.reduce`` with a lambda had a lowering of its own that kept every
intermediate value alive.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

PROGRAM = '''
import base64
import contextvars
import functools
import gc
import os
import time
import weakref
from functools import partial, reduce


class Sink:
    def __init__(self):
        self.seen = []

    def take(self, value):
        self.seen.append(value)
        return self


class Relays:
    def __init__(self):
        self.d = {}

    def evict(self, key):
        relay, timer = self.d.pop(key)
        return timer, relay

    def missing(self, key):
        relay, timer = self.d.pop(key)
        return relay


class Token:
    def __init__(self, name):
        self.name = name

    def __add__(self, other):
        return Token(self.name + other.name)

    def show(self, *args, **kwargs):
        return self.name, args, sorted(kwargs.items())


def join(a, b=0, *rest, **kw):
    return a, b, rest, sorted(kw.items())


def wrapped():
    "doc of wrapped"


def results():
    sink = Sink()
    sink.take(os.urandom(4)).take(base64.b64encode(os.urandom(16)).decode())
    print([len(v) for v in sink.seen], type(sink.seen[1]).__name__)
    sink.take(time.sleep(0))
    print(sink.seen[-1])
    relays = Relays()
    relays.d["k"] = ("relay", "timer")
    print(relays.evict("k"), relays.d)
    try:
        relays.missing("gone")
    except KeyError as error:
        print("KeyError", error)
    sink.take(contextvars.ContextVar("level", default=3))
    print(sink.seen[-1].get())
    sink.take(functools.update_wrapper(lambda: 5, wrapped))
    print(sink.seen[-1](), sink.seen[-1].__name__, sink.seen[-1].__doc__)


def partials():
    sink = Sink()
    extra = {"z": 1}
    sink.take(functools.partial(join, 1)).take(partial(join, 1, b=2))
    sink.take(partial(join, 1, **extra)).take(partial(join, *[7, 8, 9]))
    for call in sink.seen:
        print(call())
    print(sink.seen[2](5, y=2), extra)


def partial_releases():
    token = Token("bound")
    alive = weakref.ref(token)
    call = partial(token.show, 1, key=2)
    print(call(3))
    del token
    print(alive() is None)
    del call
    print(alive() is None)
    argument = Token("argument")
    alive = weakref.ref(argument)
    options = {"value": argument}
    call = partial(join, 1, **options)
    del argument, options
    print(alive() is None)
    del call
    print(alive() is None)


def reductions(offset):
    sink = Sink()
    sink.take(functools.reduce(lambda a, b: a + b, [1, 2, 3]))
    sink.take(reduce(lambda a, b: a * b + offset, (1, 2, 3), 10))
    sink.take(reduce(lambda a, b: a + b, "abc"))
    sink.take(reduce(lambda a, b: a, [], "empty"))
    print(sink.seen)
    try:
        reduce(lambda a, b: a, [])
    except TypeError as error:
        print("TypeError", error)
    try:
        reduce(lambda a, b: a + b, [1, "x"])
    except TypeError:
        print("TypeError")
    names = [Token(c) for c in "xyz"]
    alive = [weakref.ref(t) for t in names]
    total = reduce(lambda a, b: a + b, names)
    alive.append(weakref.ref(total))
    print(total.name)
    del names, total
    print([r() is None for r in alive])


gc.disable()
results()
partials()
partial_releases()
reductions(100)
'''


@pytest.mark.integration
def test_results_survive_their_producers_cleanup(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "results.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    executable = tmp_path / "results"
    python_program_compiler(
        str(source), str(executable), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    ran = subprocess.run([str(executable)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")
