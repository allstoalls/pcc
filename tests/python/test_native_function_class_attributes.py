"""Functions that become methods without a ``def`` in the class body.

Python Data Model, "Instance methods" and "Custom classes": a function found
in a class's namespace is a method however it got there, whether by
``type(name, bases, namespace)``, by an assignment in the class body or by one
on the class. A method whose first parameter is ``*args`` gets the receiver as
the first of them. A class that ``type`` makes from an exception, dict, list
or set class behaves as its base does.

Each program is compiled with pcc's self backend and its output compared with
CPython's.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

_PROLOGUE = '''
def show(call):
    try:
        print(call())
    except Exception as error:
        print(type(error).__name__, error)
'''

_PROGRAMS = {
    "leading_varargs": '''
def make(tag):
    def function(*args, **kwargs):
        return tag, len(args), args[1:], sorted(kwargs.items())
    return function


def star(*args):
    return "star", len(args), args[1:]


def self_star(self, *args, **kwargs):
    return "self_star", args, sorted(kwargs.items())


C = type("C", (), {"m": make("type"), "s": star, "ss": self_star})
c = C()
show(lambda: c.s(1))
show(lambda: c.ss(1, k=2))
show(lambda: c.m(1, k=2))
show(lambda: c.m())
bound = c.m
show(lambda: bound(5))


class D:
    m = make("body")
    s = star

    def d(*args, **kwargs):
        return "def", len(args), kwargs


d = D()
show(lambda: d.m(3))
show(lambda: d.s(3))
show(lambda: d.d(3, z=1))
D.late = make("late")
show(lambda: d.late(1, 2))
P = type("P", (), {
    "p": property(make("property")),
    "s": staticmethod(make("static")),
    "c": classmethod(make("class")),
})
show(lambda: P().p)
show(lambda: P.s(1))
show(lambda: P.c(1))
show(lambda: P().c(1))
''',
    "constructors": '''
def init(self, a):
    self.a = a


def init_star(*args, **kwargs):
    args[0].v = args[1:], sorted(kwargs.items())


Z = type("Z", (), {"__init__": init})
show(lambda: Z(2).a)
show(lambda: Z())
show(lambda: type("Y", (Z,), {})(11).a)
I = type("I", (), {"__init__": init_star, "x": 1})
show(lambda: I(1, 2, k=3).v)


class Body:
    __init__ = init


class BodyStar:
    __init__ = init_star


class Def:
    def __init__(*args):
        args[0].v = args[1:]


show(lambda: Body(5).a)
show(lambda: BodyStar(1, k=2).v)
show(lambda: Def(1, 2).v)
''',
    "dunders": '''
def text(*args):
    return "R%d" % len(args)


def size(*args):
    return len(args) + 5


def item(*args):
    return args[1]


N = type("N", (), {"__repr__": text, "__len__": size, "__getitem__": item})
show(lambda: (repr(N()), str(N()), len(N()), N()[4]))


class O:
    __repr__ = text
    __len__ = size


show(lambda: (repr(O()), str(O()), len(O())))
''',
    "builtin_bases": '''
E = type("E", (Exception,), {})
show(lambda: (E("q").args, repr(E("q", 2)), str(E("z"))))


class F(Exception):
    pass


def count(self, *args):
    self.n = len(args)


show(lambda: type("G", (F,), {})("q").args)
H = type("H", (ValueError,), {"__init__": count})
show(lambda: (H("q").args, H(1, 2).n))
try:
    raise H("raised")
except ValueError as error:
    print(error.args, str(error), error.n)


def size(self):
    return len(self)


D = type("D", (dict,), {"size": size})


def use_dict():
    d = D(b=2)
    d["a"] = 1
    return d["a"], len(d), d.size(), sorted(d), isinstance(d, dict), repr(d)


show(use_dict)
L = type("L", (list,), {"size": size})


def use_list():
    items = L([4])
    items.append(1)
    return items[1], len(items), items.size(), isinstance(items, list), repr(items)


show(use_list)
show(lambda: len(type("L2", (L,), {})([1, 2])))
S = type("S", (set,), {"size": size})


def use_set():
    items = S([1])
    items.add(2)
    return sorted(items), items.size(), isinstance(items, set)


show(use_set)
show(lambda: type("I", (int,), {})(5) + 1)
show(lambda: type("T", (str,), {"size": size})("abc").size())
''',
}


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_function_attributes_are_methods(tmp_path, name):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(_PROLOGUE + _PROGRAMS[name], encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, (native.stdout, native.stderr)
    assert native.stdout == expected.stdout
