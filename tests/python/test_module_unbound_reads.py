"""A module variable that is read before the module binds it raises NameError."""

import os
import subprocess
import sys

import pytest

from pcc.frontends.python.codegen.module_unbound_reads import (
    local_class_names_read_outside, possibly_unbound_globals,
)
from pcc.frontends.python.py_lift import parse_and_lift


@pytest.mark.parametrize("source,expected", [
    ("X = 1\ndef f(): return X\nf()\n", set()),
    ("def f(): return X\nX = 1\nf()\n", set()),
    ("def f(): return X\nf()\nX = 1\n", {"X"}),
    ("def f(): return X\nX = f()\n", {"X"}),
    ("lazy = lambda: X\nY = lazy()\nX = 2\n", {"X"}),
    ("def f(): return X\n@f\ndef g(): pass\nX = 1\n", {"X"}),
    ("def f(): return X\ndef g(a=f()): pass\nX = 1\n", {"X"}),
    ("class C:\n    def m(self): return X\nX = frozenset(('a', 'b'))\nC().m()\n", set()),
    ("if c():\n    X = 1\ndef f(): return X\n", {"X"}),
    ("if c():\n    X = 1\nelse:\n    X = 2\ndef f(): return X\n", set()),
    ("try:\n    import a as X\nexcept ImportError:\n    X = None\ndef f(): return X\n", set()),
    ("def g():\n    global X\n    X = 1\ndef f(): return X\ng()\nf()\n", {"X"}),
    ("print(X)\nX = 1\n", {"X"}),
    ("for i in range(3): s = i\nprint(s)\n", {"s"}),
    ("s = 0\nfor i in range(3): s += i\nprint(s)\n", set()),
    ("a = [1]\nb = [i + Z for i in a]\nZ = 1\n", {"Z"}),
    ("def f(): return print, len, Never\n", set()),
    ("from abc import D, B\n@D\nclass C(B): pass\ndef f(): return D, B\n", set()),
])
def test_only_reads_that_can_come_too_early_are_checked(source, expected):
    assert possibly_unbound_globals(parse_and_lift(source, "m.py", "m").body)[0] == expected


@pytest.mark.parametrize("source,expected", [
    ("def f():\n    class C: pass\n    return C\nf()\n", ()),
    ("def f():\n    class C: pass\n    return C\nprint(C)\n", ("C",)),
    ("def f():\n    class C: pass\n    return C\ndef g(): return C\n", ("C",)),
    ("def f():\n    class C: pass\n    return lambda: C\ndef g(C): return C\nh = lambda C: C\n", ()),
    ("def f():\n    class C:\n        def m(self): return C\n    class D(C): pass\n    return D\n", ()),
    ("class C: pass\nprint(C)\n", ()),
])
def test_names_of_local_classes_that_other_code_reads(source, expected):
    assert local_class_names_read_outside(parse_and_lift(source, "m.py", "m").body) == expected


@pytest.mark.parametrize("source,expected", [
    ("class C: pass\ndef f(): return C\nf()\n", set()),
    ("def f(): return C\nclass C: pass\nf()\n", set()),
    ("def f(): return C\nf()\nclass C: pass\n", {"C"}),
    ("if c():\n    class C: pass\nC\n", {"C"}),
    ("try:\n    class C: raise ValueError\nexcept ValueError: pass\nC\n", {"C"}),
    ("def f():\n    class C: pass\n    return C\nf()\n", set()),
])
def test_only_classes_that_may_not_exist_yet_are_checked(source, expected):
    assert possibly_unbound_globals(parse_and_lift(source, "m.py", "m").body)[1] == expected


PROGRAM = '''\
import helper


def attempt(label, f):
    try:
        print(label, f())
    except NameError as error:
        print(label, "NameError:", error)


def plain():
    return Missing


def packed():
    return (1, Missing)


def added():
    return Missing + 1


def typed():
    return Count + 1, Ratio * 2, Text


def called():
    return Function(1)


def attribute():
    return Items.append


def nested():
    def inner():
        return [Missing for _ in range(2)]
    return inner()


class Holder:
    def value(self):
        return Missing


def assigned():
    global Late
    Late = 5


def late():
    return Late


readers = (plain, packed, added, typed, called, attribute, nested, Holder().value, late, lambda: Missing)
for reader in readers:
    attempt("before", reader)
attempt("argument", lambda: helper.call(plain))
Missing = 3
Count: int = 4
Ratio: float = 1.5
Text = "text"
Function = abs
Items = [1]
assigned()
for reader in readers:
    print("after", reader() if reader is not attribute else reader().__name__)
if Missing > 5:
    Rare = 1


def rare():
    return Rare


attempt("conditional", rare)
del Missing
attempt("deleted", plain)
for step in range(0):
    Last = step
attempt("empty loop", lambda: Last)
'''
HELPER = "def call(f):\n    return f()\n"


def test_program_agrees_with_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "early.py"
    source.write_text(PROGRAM, encoding="utf-8")
    (tmp_path / "helper.py").write_text(HELPER, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "early"
    built = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "-o", str(binary), str(source)],
        capture_output=True, text=True, timeout=600,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive)),
    )
    assert built.returncode == 0, built.stdout + built.stderr
    done = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout) == (0, expected.stdout), done.stderr
