"""Sequence subscripts with int, ``__index__`` and non-index keys, run against CPython.

``seq[key]``, ``seq[key] = v`` and ``del seq[key]`` convert the key as the
Python data model's sequence protocol does
(https://docs.python.org/3/reference/datamodel.html#object.__getitem__,
https://docs.python.org/3/reference/datamodel.html#object.__index__):

- an int, a bool or an object with ``__index__`` names a position; a value
  outside the platform index range raises IndexError
  ``cannot fit 'T' into an index-sized integer`` (CPython's
  ``PyNumber_AsSsize_t(key, PyExc_IndexError)``);
- any other key raises the type's TypeError: ``list indices must be integers
  or slices, not str``, ``tuple indices ...``, ``string indices must be
  integers, not 'str'``, ``byte indices ...`` and ``bytearray indices ...``;
- ``del lst[i]`` out of range raises ``list assignment index out of range``.

The runtime owner is ``py_protocol_runtime.py_sequence_index_i64``, used by
``py_obj_getitem`` / ``py_obj_setitem`` / ``py_obj_delitem``, the str and
bytes accessors and the list-subclass container members. The program reaches
it through dynamic receivers, annotated (typed) receivers, a list subclass
and its ``__getitem__`` member, and prints every result or exception; the
compiled program must print exactly what CPython prints.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.python.test_text_type_members import _run_cpython, _run_pcc


PROGRAM = '''\
class K:
    pass


class I:
    def __index__(self):
        return 1


class Big:
    def __index__(self):
        return 2 ** 70


class Bad:
    def __index__(self):
        return 1.5


class L(list):
    pass


def t(label, fn):
    try:
        print(label, repr(fn()))
    except Exception as e:
        print(label, type(e).__name__, e)


def dyn(o, k):
    return o[k]


def store(o, k):
    o[k] = 0
    return o


def delete(o, k):
    del o[k]
    return o


def typed_list(o: list, k):
    return o[k]


def typed_tuple(o: tuple, k):
    return o[k]


def typed_str(o: str, k):
    return o[k]


for k in ("a", None, 1.5, K(), I(), True, 2 ** 100, -(2 ** 100)):
    name = type(k).__name__
    for o in ([1, 2], (1, 2), "ab", b"ab", bytearray(b"ab"), L([1, 2])):
        t(type(o).__name__ + " get " + name, lambda: dyn(o, k))
    t("list set " + name, lambda: store([1, 2], k))
    t("bytearray set " + name, lambda: store(bytearray(b"ab"), k))
    t("list del " + name, lambda: delete([1, 2], k))
    t("typed list " + name, lambda: typed_list([1, 2], k))
    t("typed tuple " + name, lambda: typed_tuple((1, 2), k))
    t("typed str " + name, lambda: typed_str("ab", k))
t("list del range", lambda: delete([1, 2], 5))
t("list del neg", lambda: delete([1, 2], -3))
t("list del ok", lambda: delete([1, 2], -1))
t("bytearray del", lambda: delete(bytearray(b"ab"), 0))
t("bytearray del str", lambda: delete(bytearray(b"ab"), "a"))
t("subclass range", lambda: dyn(L([1, 2]), 5))
t("subclass neg", lambda: dyn(L([1, 2]), -1))
t("subclass member get", lambda: L([1, 2]).__getitem__(K()))
t("index big", lambda: dyn([1], Big()))
t("index big str", lambda: dyn("a", Big()))
t("index bad result", lambda: dyn([1], Bad()))
t("index ok", lambda: [1, 2, 3][I()])
t("tuple big negative", lambda: (1,)[-(2 ** 100)])
'''


@pytest.mark.pcc_gate(probe="self_backend")
def test_sequence_index_keys_match_cpython(tmp_path: Path):
    source = tmp_path / "sequence_index_keys.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "list get str TypeError list indices must be integers or slices, not str" in expected
    assert "typed tuple NoneType TypeError tuple indices must be integers or slices, not NoneType" in expected
    assert "L get K TypeError list indices must be integers or slices, not K" in expected
    assert "list del range IndexError list assignment index out of range" in expected
    assert _run_pcc(source, tmp_path) == expected
