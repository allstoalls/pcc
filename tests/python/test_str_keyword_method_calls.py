"""Keyword operands of str and bytes methods bind natively on every receiver.

Library Reference, "Text Sequence Type -- str" and "Bytes and Bytearray
Operations": ``split(sep=None, maxsplit=-1)``, ``replace(old, new, count=-1)``,
``expandtabs(tabsize=8)``, ``hex(sep, bytes_per_sep)`` and the other methods
accept their documented parameters by name. A statically typed str receiver
whose call had no native helper shape, a keyword operand included, was
routed to the CPython bridge, so ``"  a b ".split(maxsplit=1)`` or
``s.replace("a", "z", count=1)`` with ``s: str`` could not compile without
libpython. Such a call now binds the str type's own member, as an untyped
receiver does. The program below runs keyword calls on literal, typed and
untyped receivers and must print what CPython prints.
"""
from __future__ import annotations

import pytest

from tests.python.test_text_type_members import _run_cpython, _run_pcc


PROGRAM = '''\
def run(label, fn):
    try:
        print(label, repr(fn()))
    except Exception as exc:
        print(label, type(exc).__name__, exc)


def literal():
    run("lit split", lambda: "  a b  c  ".split(maxsplit=1))
    run("lit rsplit", lambda: "  a b  c  ".rsplit(maxsplit=1))
    run("lit split sep", lambda: "a,b,c".split(sep=",", maxsplit=1))
    run("lit replace count", lambda: "aaa".replace("a", "b", count=2))
    run("lit expandtabs", lambda: "a\\tb".expandtabs(tabsize=4))
    run("lit encode", lambda: "x".encode(errors="strict"))
    run("lit splitlines", lambda: "a\\nb".splitlines(keepends=True))
    run("lit format", lambda: "{0}-{a}".format(1, a=2))
    run("lit bad kw", lambda: "ab".split(bogus=1))
    run("lit bytes split", lambda: b"  a b ".split(maxsplit=1))
    run("lit bytes hex", lambda: b"ab".hex(sep=":"))
    run("lit bytes expandtabs", lambda: b"a\\tb".expandtabs(tabsize=2))


def typed(s: str, b: bytes):
    run("str split", lambda: s.split(maxsplit=1))
    run("str rsplit", lambda: s.rsplit(maxsplit=1))
    run("str replace count", lambda: s.replace("a", "z", count=1))
    run("str bad kw", lambda: s.split(bogus=1))
    run("bytes replace count", lambda: b.replace(b"a", b"z", count=1))
    run("bytes decode", lambda: b.decode(errors="strict"))


def untyped(s, b):
    run("dyn split", lambda: s.split(maxsplit=1))
    run("dyn rsplit", lambda: s.rsplit(maxsplit=1))
    run("dyn replace count", lambda: s.replace("a", "z", count=1))
    run("dyn bytes replace", lambda: b.replace(b"a", b"z", count=1))


literal()
typed(" a b  ac ", b" a b  ac ")
untyped(" a b  ac ", b" a b  ac ")
'''


def _write(tmp_path):
    source = tmp_path / "keyword_text_methods.py"
    source.write_text(PROGRAM, encoding="utf-8")
    return source


def test_keyword_text_methods_cpython_reference(tmp_path):
    output = _run_cpython(_write(tmp_path))
    assert "lit split ['a', 'b  c  ']" in output
    assert "str replace count ' z b  ac '" in output


@pytest.mark.pcc_gate(probe="self_backend")
def test_keyword_text_methods_match_cpython(tmp_path):
    source = _write(tmp_path)
    assert _run_pcc(source, tmp_path) == _run_cpython(source)
