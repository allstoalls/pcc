"""Special methods a class keeps only in its namespace, run against CPython.

Implicit special-method lookup reads the type, not the instance
(https://docs.python.org/3/reference/datamodel.html#special-method-lookup).
A class built by three-argument ``type()``
(https://docs.python.org/3/library/functions.html#type) and a class whose
member is assigned after creation keep that member only in the class
namespace, never in the method table a class statement fills.

``py_protocol_runtime`` reaches ``__index__``
(https://docs.python.org/3/reference/datamodel.html#object.__index__),
``__round__`` and ``__missing__`` through ``_special_call`` /
``py_user_special_dispatch`` and checks presence with
``py_obj_special_present``; both read every MRO owner's namespace before its
native table. The program covers operator.index, hex and bin, sequence
subscripts and stores, slice bounds, sequence repetition, text method bounds,
round() with and without digits, an inherited and a subclass member, an
assigned member, a dict subclass's defined, assigned and absent __missing__
and the absent-member errors. The compiled program must print
exactly what CPython prints.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.python.test_text_type_members import _run_cpython, _run_pcc


PROGRAM = '''\
import operator


def t(label, fn):
    try:
        print(label, repr(fn()))
    except Exception as e:
        print(label, type(e).__name__, e)


def index(self):
    return 1


def rounder(self, digits=None):
    return ("round", digits)


T = type("T", (), {"__index__": index, "__round__": rounder})
x = T()
t("operator.index", lambda: operator.index(x))
t("hex", lambda: hex(x))
t("bin", lambda: bin(x))
t("list get", lambda: [10, 20][x])
t("tuple get", lambda: (10, 20)[x])
t("str get", lambda: "ab"[x])
t("bytes get", lambda: b"ab"[x])
t("range get", lambda: range(5)[x])
t("slice", lambda: [1, 2, 3][x:])
t("slice step", lambda: "abcd"[::x])
t("repeat", lambda: [0] * x)
t("str repeat", lambda: "ab" * x)
t("find bound", lambda: "abab".find("a", x))
t("round", lambda: round(x))
t("round digits", lambda: round(x, 2))


def list_set():
    values = [1, 2]
    values[x] = 9
    del values[x]
    return values


t("list set del", list_set)


class Base:
    pass


U = type("U", (Base,), {"__index__": index})
t("subclass index", lambda: [1, 2][U()])
V = type("V", (T,), {})
t("inherited index", lambda: [1, 2][V()])
t("inherited round", lambda: round(V(), 1))
W = type("W", (), {})
t("absent index", lambda: [1, 2][W()])
t("absent operator.index", lambda: operator.index(W()))
t("absent round", lambda: round(W()))


class C:
    pass


C.__index__ = index
t("assigned index", lambda: [1, 2][C()])
t("assigned operator.index", lambda: operator.index(C()))


class D(dict):
    def __missing__(self, key):
        return ("missing", key)


class E(dict):
    pass


class F(dict):
    pass


E.__missing__ = lambda self, key: ("assigned missing", key)
t("dict hit", lambda: D(a=1)["a"])
t("dict missing", lambda: D()["b"])
t("dict assigned missing", lambda: E()["b"])
t("dict absent missing", lambda: F()["b"])
'''


@pytest.mark.pcc_gate(probe="self_backend")
def test_namespace_special_methods_match_cpython(tmp_path: Path):
    source = tmp_path / "namespace_special_methods.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "operator.index 1" in expected
    assert "inherited round ('round', 1)" in expected
    assert "absent index TypeError list indices must be integers or slices, not W" in expected
    assert "assigned index 2" in expected
    assert "dict assigned missing ('assigned missing', 'b')" in expected
    assert _run_pcc(source, tmp_path) == expected
