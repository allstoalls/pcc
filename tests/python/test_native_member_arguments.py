"""Argument errors of native str, bytes, bytearray, int and float methods, run against CPython.

CPython's built-in methods are method descriptors whose argument errors
follow the calling convention Argument Clinic gives each signature
(https://docs.python.org/3/howto/clinic.html; Python/getargs.c):

- METH_NOARGS: ``str.upper() takes no arguments (1 given)``;
- METH_O: ``str.join() takes exactly one argument (0 given)``;
- positional-only parameters (``_PyArg_CheckPositional``):
  ``strip expected at most 1 argument, got 2``;
- keyword-capable parameters (``_PyArg_UnpackKeywords``):
  ``split() takes at most 2 arguments (3 given)``, ``argument for split()
  given by name ('sep') and position (1)``, ``replace() takes at least 2
  positional arguments (0 given)``;
- keywords to a positional-only method: ``str.find() takes no keyword
  arguments``; no receiver: ``unbound method str.upper() needs an argument``.

A call through a bound method object names the receiver's type
(``bool.conjugate()``, ``S.upper()`` for a str subclass); a direct call names
the defining type. pcc's binder (py_func._member_signature_error, with
py_class.py_native_member_owner naming the member's type) derives the
convention from the signature the members already carry; the compile-time
binders of str.encode, int.to_bytes and int.from_bytes use the same rules
(codegen/clinic_arguments.py). The compiled program must print exactly what
CPython prints.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.python.test_text_type_members import _run_cpython, _run_pcc


PROGRAM = '''\
def t(label, fn):
    try:
        print(label, repr(fn()))
    except Exception as e:
        print(label, type(e).__name__, e)


class S(str):
    pass


s = "ab"
t("upper 1", lambda: s.upper(1))
t("upper kw", lambda: s.upper(x=1))
t("str.upper()", lambda: str.upper())
t("str.upper 1", lambda: str.upper(s, 1))
t("str.upper int", lambda: str.upper(1))
t("isdigit 1", lambda: s.isdigit(1))
t("strip 2", lambda: s.strip(1, 2))
t("strip kw", lambda: s.strip(chars="a"))
t("split 3", lambda: s.split(1, 2, 3))
t("split kw", lambda: s.split(x=1))
t("split dup", lambda: s.split("a", sep="a"))
t("split keywords", lambda: "a b".split(maxsplit=1, sep=" "))
t("partition 0", lambda: s.partition())
t("partition 2", lambda: s.partition(1, 2))
t("join 0", lambda: s.join())
t("join kw", lambda: s.join(iterable=[]))
t("replace 0", lambda: s.replace())
t("replace 4", lambda: s.replace(1, 2, 3, 4))
t("replace kw", lambda: s.replace("a", "b", x=1))
t("replace count", lambda: "aaa".replace("a", "b", count=2))
t("find 0", lambda: s.find())
t("find 4", lambda: s.find(1, 2, 3, 4))
t("find kw", lambda: s.find(sub="a"))
t("count 0", lambda: s.count())
t("startswith kw", lambda: s.startswith(prefix="a"))
t("index 0", lambda: s.index())
t("rjust 0", lambda: s.rjust())
t("rjust 3", lambda: s.rjust(1, 2, 3))
t("zfill 0", lambda: s.zfill())
t("encode 3", lambda: s.encode(1, 2, 3))
t("encode kw", lambda: s.encode(x=1))
t("encode dup", lambda: s.encode("utf-8", encoding="utf-8"))
t("encode keywords", lambda: s.encode(errors="strict", encoding="utf-8", x=1))
t("splitlines 2", lambda: s.splitlines(1, 2))
t("splitlines kw", lambda: s.splitlines(keepends=1, x=2))
t("expandtabs 2", lambda: s.expandtabs(1, 2))
t("format_map 0", lambda: s.format_map())
t("str.find()", lambda: str.find())
t("str.find kw", lambda: str.find(x=1))
t("str.split()", lambda: str.split())
t("bound upper", lambda: getattr(s, "upper")(1))
t("bound join", lambda: getattr(s, "join")())
t("bound strip", lambda: getattr(s, "strip")(1, 2))
t("bound find kw", lambda: getattr(s, "find")(x=1))
t("bound find 0", lambda: getattr(s, "find")())
t("subclass bound upper", lambda: getattr(S("a"), "upper")(1))
t("subclass upper", lambda: S("a").upper(1))
t("str.upper subclass", lambda: str.upper(S("a"), 1))
b = b"ab"
t("bytes upper 1", lambda: b.upper(1))
t("bytes.upper()", lambda: bytes.upper())
t("bytes strip 2", lambda: b.strip(1, 2))
t("bytes split 3", lambda: b.split(1, 2, 3))
t("bytes join 0", lambda: b.join())
t("bytes replace 0", lambda: b.replace())
t("bytes decode 3", lambda: b.decode(1, 2, 3))
t("bytes hex 3", lambda: b.hex(1, 2, 3))
t("bytes hex kw", lambda: b.hex(sep=1, x=2))
t("bytes find 0", lambda: b.find())
t("bytearray upper 1", lambda: bytearray(b).upper(1))
n = 5
t("bit_length 1", lambda: n.bit_length(1))
t("bit_length kw", lambda: n.bit_length(x=1))
t("conjugate 1", lambda: n.conjugate(1))
t("to_bytes 4", lambda: n.to_bytes(1, "big", 1, 2))
t("to_bytes kw", lambda: n.to_bytes(x=1))
t("to_bytes too many", lambda: n.to_bytes(1, "big", signed=1, x=2))
t("to_bytes dup", lambda: n.to_bytes(1, length=1))
t("from_bytes 0", lambda: int.from_bytes())
t("from_bytes 3", lambda: int.from_bytes(b"a", "big", 1))
t("from_bytes dup", lambda: int.from_bytes(b"a", bytes=b"a"))
t("from_bytes kw", lambda: int.from_bytes(b"a", x=1))
t("as_integer_ratio 1", lambda: n.as_integer_ratio(1))
f = 1.5
t("is_integer 1", lambda: f.is_integer(1))
t("hex 1", lambda: f.hex(1))
t("float conjugate 1", lambda: f.conjugate(1))
t("bound bool conjugate", lambda: getattr(True, "conjugate")(1, 2))
t("bound bool kw", lambda: getattr(True, "bit_length")(x=1))
int_type = int
t("int type bit_length()", lambda: int_type.bit_length())
'''


@pytest.mark.pcc_gate(probe="self_backend")
def test_native_member_argument_errors_match_cpython(tmp_path: Path):
    source = tmp_path / "native_member_arguments.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "upper 1 TypeError str.upper() takes no arguments (1 given)" in expected
    assert "join 0 TypeError str.join() takes exactly one argument (0 given)" in expected
    assert "strip 2 TypeError strip expected at most 1 argument, got 2" in expected
    assert "split dup TypeError argument for split() given by name ('sep') and position (1)" in expected
    assert "str.upper() TypeError unbound method str.upper() needs an argument" in expected
    assert "bound bool conjugate TypeError bool.conjugate() takes no arguments (2 given)" in expected
    assert _run_pcc(source, tmp_path) == expected
