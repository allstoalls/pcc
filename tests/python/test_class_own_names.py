"""``__name__`` and ``__qualname__`` belong to the type and builtin types take
no attributes, compared with CPython."""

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
}


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_type_attributes_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAMS[name])
