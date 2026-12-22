"""A loop that an exception leaves releases its iterator before the handler runs."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

PROGRAM = '''
events = []
class Item:
    def __init__(self, name):
        self.name = name
    def __del__(self):
        events.append(self.name)
class Cursor:
    def __init__(self, name):
        self.index = 0
        self.name = name
    def __iter__(self):
        return self
    def __next__(self):
        if self.index == 3:
            raise StopIteration
        self.index += 1
        return self.index
    def __del__(self):
        events.append(self.name)
class Source:
    def __init__(self, name):
        self.name = name
    def __iter__(self):
        return Cursor(self.name)
def stop():
    raise ValueError("x")
def show(name):
    print(name, events)
    events.clear()
def user_iterator():
    try:
        for a in Source("user"):
            stop()
    except ValueError:
        pass
    show("user_iterator")
def pairs():
    try:
        for a, b in zip(Cursor("z1"), Cursor("z2")):
            stop()
    except ValueError:
        pass
    show("zip")
def numbered():
    try:
        for a, b in enumerate(Cursor("en")):
            stop()
    except ValueError:
        pass
    show("enumerate")
def mapped():
    try:
        for a in map(str, Cursor("map")):
            stop()
    except ValueError:
        pass
    show("map")
def in_generator():
    try:
        for a in Cursor("gen"):
            yield a
            stop()
    except ValueError:
        pass
    show("generator")
    yield 9
def thrown():
    try:
        for a in Cursor("thrown"):
            yield a
    except ValueError:
        pass
    show("thrown")
    yield 9
def comprehension():
    try:
        [stop() for a in Cursor("comp")]
    except ValueError:
        pass
    show("comprehension")
def genexp():
    try:
        sum(stop() for a in Cursor("genexp"))
    except ValueError:
        pass
    show("genexp")
def listing():
    try:
        for a in [Item("l1"), Item("l2")]:
            a = None
            stop()
    except ValueError:
        pass
    show("list")
def keyed():
    try:
        for a in {"k": Item("d1")}:
            stop()
    except ValueError:
        pass
    show("dict")
def valued():
    try:
        for a in {"k": Item("v1")}.values():
            a = None
            stop()
    except ValueError:
        pass
    show("values")
def itemed():
    try:
        for k, a in {"k": Item("i1")}.items():
            a = None
            stop()
    except ValueError:
        pass
    show("items")
def tupled():
    try:
        for a in (Item("t1"), Item("t2")):
            a = None
            stop()
    except ValueError:
        pass
    show("tuple")
def with_finally():
    try:
        try:
            for a in Cursor("fin"):
                stop()
        finally:
            show("finally")
    except ValueError:
        pass
def with_else():
    for b in Cursor("outer"):
        try:
            for a in Cursor("inner"):
                stop()
        except ValueError:
            show("nested handler")
            break
    show("nested after")
def failing_next():
    class Bad:
        def __iter__(self): return self
        def __next__(self): raise ValueError("n")
        def __del__(self): events.append("bad")
    try:
        for a in Bad():
            pass
    except ValueError:
        pass
    show("failing next")
def unpack_error():
    try:
        for a, b in Cursor("unpack"):
            pass
    except TypeError:
        pass
    show("unpack")
def body_with():
    try:
        while True:
            for a in Cursor("while"):
                stop()
    except ValueError:
        pass
    show("while")
user_iterator(); pairs(); numbered(); mapped()
g = in_generator(); next(g); next(g); g = None
g = thrown(); next(g); g.throw(ValueError("t")); g = None
comprehension(); genexp(); listing(); keyed(); valued(); itemed(); tupled(); with_finally(); with_else()
failing_next(); unpack_error(); body_with()
try:
    for a in Cursor("module"):
        stop()
except ValueError:
    pass
show("module")
'''


def test_error_exits_release_loop_iterators_like_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "loop_exits.py"
    binary = tmp_path / "loop_exits"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                            runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30, env=dict(os.environ))
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
