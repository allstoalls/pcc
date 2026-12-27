"""Threads that bind and delete the methods of a class, while others call them.

The class has the only reference to each method, so a method that a writer
displaced is freed at once. The method table once followed the class after the
transaction that displaced it, and a lookup in between took a reference to a
freed function (pcc/proof/class_table.py).
"""

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

PROGRAM = '''
import threading


class Base:
    def size(self):
        return 1

    def __len__(self):
        return 1

    def __add__(self, other):
        return 1


class Switch(Base):
    pass


done = threading.Event()
wrong = []
finished = []


def make(number):
    """A new function each time; the class has the only reference to it."""
    return lambda self, other=None: number


def asks(value):
    for _ in range(6000):
        if value.size() < 1 or len(value) < 1 or value + 1 < 1 or Switch.size(value) < 1:
            wrong.append(1)
    finished.append(1)


def switches(first):
    turn = first
    while not done.is_set():
        for name in ("size", "__len__", "__add__"):
            setattr(Switch, name, make(turn))
            if turn % 3 == 0:
                try:
                    delattr(Switch, name)
                except AttributeError:
                    pass
        turn += 1


workers = [threading.Thread(target=asks, args=(Switch(),)) for _ in range(3)]
helpers = [threading.Thread(target=switches, args=(number,)) for number in (1, 2)]
for thread in helpers + workers:
    thread.start()
for thread in workers:
    thread.join()
done.set()
for thread in helpers:
    thread.join()
print(len(finished), len(wrong))
'''


def test_a_displaced_method_is_never_called(tmp_path, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    program, binary = tmp_path / "writers.py", tmp_path / "writers.out"
    program.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(program)], capture_output=True, text=True, timeout=120)
    assert (expected.returncode, expected.stdout, expected.stderr) == (0, "3 0\n", "")
    compile_python(str(program), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(threaded_pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}) * 3:
        native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, ""), values
