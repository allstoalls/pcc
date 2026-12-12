"""An instance's __dict__ is live over its fixed fields.

Language Reference 3.3.2.1 (Data model, Custom classes and instances): a
class instance's attribute references are searched in its __dict__
first, obj.__dict__ is that same namespace, and assigning
obj.__dict__ replaces it (it must be a dict). vars(obj) returns
obj.__dict__ (Library Reference, Built-in Functions).

pcc keeps an instance's declared attributes in fixed fields. Reading
obj.__dict__ or vars(obj) moves the bound fields into the instance
dict and marks it, as CPython 3.11+ materializes inline values, so writes,
deletes and clear/update through the dict and through attribute
syntax see one store: py_class._instance_materialize_dict. Covered
here: field and dynamic attributes, class defaults shadowed through the
dict, __slots__ classes without a dict, dataclasses with
dataclasses.replace, copy.copy and copy.deepcopy of a
materialized instance, __dict__ assignment and deletion, and repeated
field reads after materialization.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


SOURCE = '''import copy
from dataclasses import dataclass, replace


class C:
    def __init__(self):
        self.p = 1
        self.q = 2


class Extra:
    def __init__(self, a):
        self.a = a

    def grow(self):
        self.b = self.a + 1


class Slotted:
    __slots__ = ("x", "y")

    def __init__(self):
        self.x = 1
        self.y = 2


@dataclass
class Point:
    x: int
    y: int


class Defaulted:
    kind = "class"

    def __init__(self):
        self.value = 3


def reproducer() -> None:
    c = C()
    print(sorted(c.__dict__), sorted(vars(c)))
    c.__dict__["p"] = 5
    print(c.p, vars(c)["p"])
    vars(c)["q"] = 7
    print(c.q)
    c.r = 3
    print(sorted(c.__dict__.items()))


def live_dict() -> None:
    e = Extra(10)
    e.grow()
    d = e.__dict__
    print(list(d.items()))
    e.a = 11
    print(d["a"], e.a, len(d))
    del d["b"]
    print(hasattr(e, "b"), sorted(d))
    d["c"] = 4
    print(e.c)
    del e.a
    print("a" in d, hasattr(e, "a"))
    try:
        print(e.a)
    except AttributeError:
        print("AttributeError a")
    e.a = 12
    print(d["a"], e.a, d is e.__dict__ is vars(e))
    d.update(a=13, z=26)
    print(e.a, e.z)
    d.clear()
    print(hasattr(e, "a"), hasattr(e, "c"), e.__dict__)
    e.a = 14
    print(e.a, e.__dict__)


def defaults() -> None:
    o = Defaulted()
    print(o.__dict__, o.kind)
    o.__dict__["kind"] = "instance"
    print(o.kind, Defaulted.kind)
    del o.__dict__["kind"]
    print(o.kind)
    o.__dict__["value"] = 30
    print(o.value)


def slotted() -> None:
    s = Slotted()
    try:
        print(s.__dict__)
    except AttributeError:
        print("AttributeError __dict__")
    try:
        print(vars(s))
    except TypeError:
        print("TypeError vars")
    print(s.x, s.y)


def dataclasses_and_copies() -> None:
    p = Point(1, 2)
    print(p.__dict__)
    p.__dict__["x"] = 10
    print(p, p.x)
    q = replace(p, y=20)
    print(q, q.__dict__, p)
    q.x = 11
    print(p.x, q.x)
    r = copy.copy(p)
    r.y = 99
    print(r, p, r.__dict__)
    s = copy.deepcopy(p)
    s.x = 7
    print(s, p)
    print(p == Point(10, 2), p == s)


def assignment() -> None:
    c = C()
    c.__dict__ = {"p": 40, "z": 41}
    print(c.p, c.z, hasattr(c, "q"), sorted(vars(c)))
    c.q = 42
    print(sorted(c.__dict__.items()))
    shared = {"p": 1}
    a = C()
    b = C()
    a.__dict__ = shared
    b.__dict__ = shared
    a.p = 50
    print(b.p, a.__dict__ is b.__dict__)
    try:
        c.__dict__ = 5
    except TypeError:
        print("TypeError assign")
    try:
        del c.__dict__
    except TypeError:
        print("TypeError delete")


def many_reads() -> None:
    c = C()
    d = c.__dict__
    total = 0
    for i in range(1000):
        c.p = i
        total = total + c.p + d["q"]
    print(total)


reproducer()
live_dict()
defaults()
slotted()
dataclasses_and_copies()
assignment()
many_reads()
'''

EXPECTED = '''['p', 'q'] ['p', 'q']
5 5
7
[('p', 5), ('q', 7), ('r', 3)]
[('a', 10), ('b', 11)]
11 11 2
False ['a']
4
False False
AttributeError a
12 12 True
13 26
False False {}
14 {'a': 14}
{'value': 3} class
instance class
class
30
AttributeError __dict__
TypeError vars
1 2
{'x': 1, 'y': 2}
Point(x=10, y=2) 10
Point(x=10, y=20) {'x': 10, 'y': 20} Point(x=10, y=2)
10 11
Point(x=10, y=99) Point(x=10, y=2) {'x': 10, 'y': 99}
Point(x=7, y=2) Point(x=10, y=2)
True False
40 41 False ['p', 'z']
[('p', 40), ('q', 42), ('z', 41)]
50 True
TypeError assign
501500
'''


def test_reference_output_matches_cpython(tmp_path):
    source = tmp_path / "instance_dict_materialization.py"
    source.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_instance_dict_materialization_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "instance_dict_materialization.py"
    binary = tmp_path / "instance_dict_materialization"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
