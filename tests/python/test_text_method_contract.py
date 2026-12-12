"""The argument contracts that gate the per-name native str/bytes routes.

The compiler serves ``text.partition(sep)``, ``data.startswith(prefix)`` and
the other str and bytes methods it knows by name with runtime helpers that
trust their operands. CPython checks every argument (Library Reference,
"Text Sequence Type -- str" / "String Methods" and "Bytes and Bytearray
Operations"): the type of each operand, an empty separator (ValueError), a
fill that is not exactly one character or byte, a byte value outside
``range(256)``. ``text_method_operands_proven`` lets a call take its native
route only when the static types and literal values prove CPython accepts
it; every other call binds the type's own validating member. Executed
programs that compare each shape with CPython are in
``test_text_type_members.py`` (``test_text_method_arguments_match_cpython``).
"""

from __future__ import annotations

import pytest

from pcc.frontends.python.codegen import string_method_lowering
from pcc.frontends.python.codegen.method_call_expression_lowering import (
    _BYTES_METHOD_NATIVE as EXPRESSION_BYTES_NATIVE,
    _STR_METHOD_NATIVE as EXPRESSION_STR_NATIVE,
)
from pcc.frontends.python.codegen.text_method_contract import (
    BYTES_METHOD_CONTRACTS,
    STR_METHOD_CONTRACTS,
    text_method_operands_proven,
)
from pcc.frontends.python.py_ast import (
    Attr,
    BoolLit,
    BytesLit,
    BytesType,
    Call,
    DictType,
    DynType,
    FloatType,
    IntLit,
    IntType,
    ListExpr,
    ListType,
    Name,
    NoneLit,
    NoneType,
    SourceSpan,
    StrLit,
    StrType,
    TupleExpr,
    TupleType,
)

_SPAN = SourceSpan("<test>", 1, 0, 1, 0)
_STR = StrType(name="str")
_BYTES = BytesType(name="bytes")
_INT = IntType(name="int")
_DYN = DynType(name="dyn")


def _s(value):
    return StrLit(_SPAN, _STR, value)


def _b(value):
    return BytesLit(_SPAN, _BYTES, value)


def _i(value):
    return IntLit(_SPAN, _INT, value)


def _name(ty):
    return Name(_SPAN, ty, "x")


def _call(method, *args, kwargs=(), receiver=_STR):
    func = Attr(_SPAN, _DYN, Name(_SPAN, receiver, "v"), method)
    return Call(_SPAN, _DYN, func, tuple(args), tuple(kwargs))


def test_every_native_method_name_has_a_contract():
    """A route named in any native table must be gated."""
    str_names = string_method_lowering._STR_METHOD_NATIVE | EXPRESSION_STR_NATIVE
    bytes_names = string_method_lowering._BYTES_METHOD_NATIVE | EXPRESSION_BYTES_NATIVE
    assert str_names <= set(STR_METHOD_CONTRACTS)
    assert bytes_names <= set(BYTES_METHOD_CONTRACTS)
    # The static bytes routes of method_call_fallback_lowering.
    assert {
        "rfind", "find", "count", "startswith", "endswith", "decode", "join", "hex",
        "upper", "lower", "ljust", "rjust", "strip", "lstrip", "rstrip", "split",
        "rsplit", "partition", "translate", "replace",
    } <= set(BYTES_METHOD_CONTRACTS)


@pytest.mark.parametrize("call", [
    _call("startswith", _s("A")),
    _call("startswith", TupleExpr(_SPAN, _DYN, (_s("x"), _s("A")))),
    _call("startswith", _name(TupleType(name="tuple", elems=(_STR, _STR)))),
    _call("endswith", _s("d"), _i(0), NoneLit(_SPAN, NoneType(name="None"))),
    _call("find", _name(_STR), _name(_INT)),
    _call("split"),
    _call("split", _s(",")),
    _call("split", NoneLit(_SPAN, NoneType(name="None")), _i(1)),
    _call("split", kwargs=(("maxsplit", _i(1)),)),
    # The split helpers raise CPython's separator errors themselves.
    _call("split", _s("")),
    _call("split", _name(_DYN)),
    _call("rsplit", _i(5), _i(1)),
    _call("partition", _s(",")),
    _call("ljust", _i(9)),
    _call("ljust", _i(9), _s("*")),
    _call("join", ListExpr(_SPAN, _DYN, (_s("a"), _name(_STR)))),
    _call("join", _name(ListType(name="list", elem=_STR))),
    # py_str_join checks each item with CPython's message.
    _call("join", ListExpr(_SPAN, _DYN, (_i(1),))),
    _call("join", _name(ListType(name="list", elem=_DYN))),
    _call("replace", _s("b"), _s("z"), kwargs=(("count", _i(1)),)),
    _call("translate", _name(DictType(name="dict", key=_INT, value=_STR))),
    # py_str_translate looks each character up and raises CPython's errors.
    _call("translate", _i(5)),
    _call("translate", _name(_DYN)),
    _call("splitlines", BoolLit(_SPAN, _DYN, True)),
    _call("encode", kwargs=(("errors", _s("strict")),)),
    _call("encode", _i(5)),
    # The encode route binds its own arguments, a bad keyword included.
    _call("encode", kwargs=(("bogus", _s("x")),)),
    _call("upper"),
    _call("format", _name(_DYN)),  # no per-name route: left to its lowering
])
def test_str_operands_proven(call):
    assert text_method_operands_proven(call, "str")


@pytest.mark.parametrize("call", [
    _call("startswith", _i(65)),  # read as a str: segmentation fault
    _call("startswith", _b(b"A")),
    _call("startswith", TupleExpr(_SPAN, _DYN, (_s("x"), _i(1)))),
    _call("startswith", TupleExpr(_SPAN, _DYN, ())),
    _call("startswith", _name(_DYN)),
    _call("find", _s("b"), _s("x")),  # a str bound
    _call("count", _s("b"), _name(FloatType(name="float"))),
    _call("join", _i(1)),
    _call("join", _name(_DYN)),  # py_str_join reads only a list or tuple
    _call("ljust", _i(9), _s("ab")),  # two-character fill
    _call("ljust", _i(9), _name(_STR)),  # fill length unknown
    _call("ljust", _s("9")),
    _call("partition", _s("")),  # empty separator: ValueError
    _call("partition", _name(_STR)),
    _call("split", _s(","), _name(_DYN)),  # maxsplit not proven an int
    _call("removeprefix", _b(b"x")),
    _call("replace", _s("b"), _i(5)),
    _call("splitlines", _s("x")),
    _call("upper", _s("x")),  # too many arguments
    _call("split", kwargs=(("bogus", _i(1)),)),
    _call("split", _s(","), kwargs=(("sep", _s(",")),)),  # bound twice
    _call("replace", _s("b"), kwargs=(("count", _i(1)),)),  # new missing
])
def test_str_operands_not_proven(call):
    assert not text_method_operands_proven(call, "str")


@pytest.mark.parametrize("call", [
    _call("startswith", _b(b"A"), receiver=_BYTES),
    _call("find", _i(98), receiver=_BYTES),
    _call("find", _name(_BYTES), _i(1), receiver=_BYTES),
    _call("ljust", _i(9), _b(b"*"), receiver=_BYTES),
    _call("split", _b(b","), receiver=_BYTES),
    _call("partition", _b(b","), receiver=_BYTES),
    _call("join", ListExpr(_SPAN, _DYN, (_b(b"a"),)), receiver=_BYTES),
    _call("translate", _name(_BYTES), receiver=_BYTES),
    _call("translate", _name(_BYTES), _b(b"-"), receiver=_BYTES),
    _call("decode", _s("ascii"), receiver=_BYTES),
    # The codec helpers check the encoding and errors names themselves.
    _call("decode", _i(1), receiver=_BYTES),
    _call("decode", kwargs=(("errors", _name(_DYN)),), receiver=_BYTES),
    _call("hex", receiver=_BYTES),
    # py_bytes_split_full validates its separator and maxsplit itself.
    _call("split", _s(","), receiver=_BYTES),
    _call("rsplit", _b(b""), receiver=_BYTES),
])
def test_bytes_operands_proven(call):
    assert text_method_operands_proven(call, "bytes")


@pytest.mark.parametrize("call", [
    _call("startswith", _s("A"), receiver=_BYTES),  # returned True
    _call("startswith", _i(65), receiver=_BYTES),
    _call("ljust", _i(9), _s("x"), receiver=_BYTES),
    _call("rjust", _i(9), _i(5), receiver=_BYTES),
    _call("find", _i(1000), receiver=_BYTES),  # ValueError: byte range
    _call("find", _name(_INT), receiver=_BYTES),  # range unknown
    _call("count", _s("b"), receiver=_BYTES),
    _call("partition", _b(b""), receiver=_BYTES),
    _call("replace", _s("b"), _b(b"z"), receiver=_BYTES),
    _call("join", _i(1), receiver=_BYTES),
    # py_bytes_join's item error has no index: the member reports it.
    _call("join", ListExpr(_SPAN, _DYN, (_s("a"),)), receiver=_BYTES),
    _call("translate", NoneLit(_SPAN, NoneType(name="None")), receiver=_BYTES),
    _call("hex", _s(":"), receiver=_BYTES),  # separator: the member checks it
    _call("strip", _s("A"), receiver=_BYTES),
])
def test_bytes_operands_not_proven(call):
    assert not text_method_operands_proven(call, "bytes")
