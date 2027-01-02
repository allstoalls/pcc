"""``__name__`` and ``__qualname__`` belong to the type, type.__new__ makes static
and class methods of some functions, and builtin types take no attributes,
compared with CPython."""

from __future__ import annotations

import pytest

from tests.python.cpython_comparison import run_both

PROGRAMS = {
    "names": r'''
def attempt(label, f):
    try:
        print(label, f())
    except Exception as error:
        print(label, type(error).__name__, error)


class A:
    class Inner:
        pass


T = type("T", (A,), {})
I = type("I", (A.Inner,), {})
attempt("inherit", lambda: (T.__qualname__, I.__qualname__, A.Inner.__qualname__))
attempt("instance", lambda: A().__qualname__)
attempt("dynamic instance", lambda: T().__qualname__)
attempt("dir", lambda: ("__qualname__" in dir(A), "__qualname__" in dir(A())))
attempt("own", lambda: ("__qualname__" in A.__dict__, "__qualname__" in T.__dict__))
attempt("hasattr", lambda: (hasattr(A, "__qualname__"), hasattr(A(), "__qualname__")))


def assign(cls, value):
    cls.__qualname__ = value
    return cls.__qualname__


def delete(cls):
    del cls.__qualname__


attempt("set", lambda: assign(T, "x.T"))
attempt("number", lambda: assign(T, 5))
attempt("builtin", lambda: assign(int, "x"))
attempt("delete", lambda: delete(T))
attempt("bad", lambda: type("B", (), {"__qualname__": 3}))


class Q:
    __qualname__ = "own.Q"
    seen = __qualname__


attempt("body", lambda: (Q.__qualname__, Q.seen, Q))
T.__name__ = "Renamed"
attempt("renamed", lambda: (T.__name__, T.__qualname__))
I.__name__ = "J"
attempt("renamed dynamic", lambda: (I.__name__, I.__qualname__, I))


class U(T):
    pass


class N:
    __name__ = "body name"


attempt("derived", lambda: (U.__name__, U.__qualname__, U))
attempt("body name", lambda: (N.__name__, N().__name__, N.__dict__["__name__"]))
attempt("instance name", lambda: U().__name__)


def rename(cls, value):
    cls.__name__ = value
    return cls.__name__


def unname(cls):
    del cls.__name__


attempt("rename N", lambda: (rename(N, "Other"), N().__name__, N.__qualname__, type(N()).__name__, N))
attempt("rename number", lambda: rename(N, 5))
attempt("rename nul", lambda: rename(N, "a\0b"))
attempt("rename builtin", lambda: rename(int, "x"))
attempt("unname", lambda: unname(N))
attempt("message", lambda: N() + 1)
attempt("missing", lambda: N.nothing)


class Sub(str):
    pass


attempt("sub", lambda: (Sub.__qualname__, Sub.__name__, str.__qualname__, str.__name__, type.__qualname__, object.__qualname__))
attempt("dynamic sub", lambda: (type("S2", (Sub,), {}).__qualname__, type("S3", (int,), {}).__qualname__))
attempt("meta", lambda: (type("M2", (type,), {}).__qualname__, type("M2", (type,), {})("k", (), {}).__qualname__))
attempt("immutable", lambda: setattr(int, "foo", 1))
''',
    "stores": r'''
def attempt(label, f):
    try:
        print(label, f())
    except Exception as error:
        print(label, type(error).__name__, error)


import collections, enum, abc


class E(enum.Enum):
    A = 1


class P(abc.ABC):
    pass


def put(cls):
    cls.extra = 5
    return cls.extra


def gone(cls):
    del cls.extra
    return hasattr(cls, "extra")


for cls in (int, str, dict, object, type, ValueError, collections.Counter, E, P, abc.ABC, abc.ABCMeta, property):
    attempt(cls.__name__, lambda: put(cls))
    attempt(cls.__name__, lambda: gone(cls))
''',
    "qualified names": r"""
import abc, dataclasses, gc, threading, typing


def entries(cls):
    return cls.__name__, cls.__qualname__, cls, sorted(name for name in vars(cls) if name[0] != "_" or "name" in name)


class Outer:
    class Inner:
        seen = __qualname__
        if True:
            inside = __qualname__

        def method(self):
            return __class__.__qualname__


def make(name=None):
    class Plain:
        pass

    class Given:
        __qualname__ = name or "own.Given"
        seen = __qualname__

    @dataclasses.dataclass
    class Spot:
        x: int = 1

    class Sized(typing.Protocol):
        size: int

        def go(self): ...

    class Abstract(abc.ABC):
        class Inside:
            pass

    return Plain, Given, Spot, Sized, Abstract, Abstract.Inside


print(*entries(Outer), *entries(Outer.Inner), Outer.Inner.seen, Outer.Inner.inside, Outer.Inner().method())
for cls in make():
    print(*entries(cls), "__qualname__" in dir(cls), hasattr(cls(), "__qualname__") if cls.__name__ != "Sized" else "")
print(make()[2](), sorted(make()[3].__protocol_attrs__))
try:
    make(7)
except TypeError as error:
    print(error)

# A class made from the namespace of another one has its own name.
Plain = make()[0]
print(*entries(type("Copy", (), dict(vars(Plain)))), *entries(type("Copy", (), {"__qualname__": "a.Copy"})))

view = vars(Plain)
for name, value in (("__qualname__", "a.b"), ("__name__", "New"), ("__qualname__", "x\0y"), ("__name__", "Other"), ("__qualname__", ""),
                    ("__qualname__", "Other"), ("__name__", "Third"), ("__qualname__", "caf\u00e9.\U0001f600")):
    setattr(Plain, name, value)
    print(*entries(Plain))
Plain.later = 1
print(view["later"], "__qualname__" in view)

# Readers find the two names of one assignment while another thread changes them.
stop, seen = [], set()


def read():
    found = set()
    while not stop:
        found.add((Plain.__name__, Plain.__qualname__))
    seen.update(found)


Plain.__name__, Plain.__qualname__ = "a", "x"
threads = [threading.Thread(target=read) for _ in range(2)]
for thread in threads:
    thread.start()
for turn in range(4000):
    Plain.__name__ = "abc"[turn % 3] * (turn % 50 + 1)
    Plain.__qualname__ = "xyz"[turn % 3] * (turn % 70 + 1)
stop.append(1)
for thread in threads:
    thread.join()
print(all(len(set(text)) == 1 for names in seen for text in names), Plain.__name__, Plain.__qualname__)
del Plain, view, cls
gc.collect()
""",
    "implicit methods": r"""
import dataclasses, enum, inspect, pickle

SPECIAL = ("__new__", "__init_subclass__", "__class_getitem__")


def kinds(cls):
    return [type(vars(cls)[name]).__name__ for name in SPECIAL if name in vars(cls)]


class Base:
    def __new__(cls, *args):
        made = object.__new__(cls)
        made.args = args
        return made

    def __init_subclass__(cls, **keywords):
        cls.hooked = keywords

    def __class_getitem__(cls, item):
        return cls.__name__, item


class Child(Base, extra=1):
    def __new__(cls, first):
        return super().__new__(cls, first, first)


print(kinds(Base), kinds(Child), Child(4).args, Child.hooked, Child[2])
print(type(Base.__new__).__name__, Base.__new__ is vars(Base)["__new__"].__func__)
print(vars(Child)["__new__"](Child, 9).args, vars(Child)["__new__"].__get__(None, Child)(Child, 8).args)
print(Child.__new__(Child, 7).args, Base.__new__(Child, 7).args, [item.kind for item in inspect.classify_class_attrs(Base) if item.name in SPECIAL])


def plain_new(cls, *args):
    made = object.__new__(cls)
    made.by = "plain"
    return made


def plain_hook(cls, **keywords):
    cls.by = "hook"


class Assigned:
    __new__ = plain_new
    __init_subclass__ = plain_hook
    __class_getitem__ = lambda cls, item: (cls.__name__, item)


class Under(Assigned):
    pass


class Conditional:
    if Under:
        def __new__(cls):
            return plain_new(cls)


class Static:
    @staticmethod
    def __new__(cls):
        return plain_new(cls)


class Later:
    pass


Later.__new__ = plain_new
print(kinds(Assigned), Assigned().by, Under.by, Under[3], Assigned.__new__ is plain_new)
print(kinds(Conditional), Conditional().by, kinds(Static), Static().by, kinds(Later), Later().by)


class Meta(type):
    def __new__(meta, name, bases, namespace):
        return super().__new__(meta, name, bases, namespace)


class Text(str):
    def __new__(cls, value):
        return super().__new__(cls, value.upper())


class Number(int):
    def __new__(cls, value):
        return int.__new__(cls, value + 1)


class Pair(tuple):
    def __new__(cls, *items):
        return tuple.__new__(cls, items)


class Oops(Exception):
    def __new__(cls, *args):
        made = super().__new__(cls, *args)
        made.extra = len(args)
        return made


print(Meta("M", (), {}).__name__, Text("a"), Number(4), Pair(1, 2), Oops(1, 2).extra, [kinds(cls) for cls in (Meta, Text, Number, Pair, Oops)])


class Shade(enum.Enum):
    RED = 1

    def __new__(cls, value):
        made = object.__new__(cls)
        made._value_ = value * 2
        return made


@dataclasses.dataclass
class Point:
    x: int = 0

    def __new__(cls, *args, **keywords):
        return object.__new__(cls)

    def __getnewargs__(self):
        return (self.x,)


print(Shade.RED.value, Shade(2) is Shade.RED, Point(3), kinds(Point), pickle.loads(pickle.dumps(Point(5))))
""",
}


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_type_attributes_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAMS[name])
