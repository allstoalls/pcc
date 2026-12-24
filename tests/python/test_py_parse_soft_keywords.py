from __future__ import annotations

import re

import pytest

from pcc.frontends.python import py_lift, py_parse


def test_match_soft_keyword_can_be_plain_assignment():
    mod = py_parse.parse(
        "match = 1\n" "case = match + 2\n",
        filename="<soft-keyword>",
    )

    assert len(mod.body) == 2
    assert all(type(stmt).__name__ == "_Assign" for stmt in mod.body)


def test_match_statement_still_parses_as_compound_statement():
    mod = py_parse.parse(
        "value = 1\n" "match value:\n" "    case 1:\n" "        result = 10\n",
        filename="<match-stmt>",
    )

    assert any(type(stmt).__name__ == "_If" for stmt in mod.body)


def test_closed_world_function_parameter_kinds_follow_separators():
    raw = py_parse.parse(
        "def f(a, /, b, *args, c, **kwargs):\n" "    pass\n",
        filename="<parameter-kinds>",
    )
    module = py_lift.lift_module(raw, "<parameter-kinds>", "sample")
    args = [arg for arg in module.body[0].args if arg.name]

    assert [(arg.name, arg.kind) for arg in args] == [
        ("a", "pos_only"),
        ("b", "pos"),
        ("args", "*args"),
        ("c", "kw_only"),
        ("kwargs", "**kwargs"),
    ]


@pytest.mark.parametrize("source", [
    "def f(x: pcc.i64, x: pcc.i64) -> pcc.i64:\n    return x\n",
    "def f(x, /, x): pass\n",
    "def f(x, *, x): pass\n",
    "def f(x, *x): pass\n",
    "async def f(x, **x): pass\n",
    "f = lambda x, /, *, x: x\n",
])
def test_parameter_names_are_unique_across_kinds(source):
    with pytest.raises(SyntaxError, match="duplicate"):
        compile(source, "duplicate.py", "exec")
    with pytest.raises(py_parse.ParseError, match=r"duplicate parameter 'x'"):
        py_parse.parse(source, filename="duplicate.py")


def test_parameter_separators_are_not_duplicate_names():
    source = "def f(x, /, y, *, z): return z\nf2 = lambda a, /, *, b: a\n"
    compile(source, "parameters.py", "exec")
    assert len(py_lift.parse_and_lift(source, "parameters.py", "parameters").body) == 2


@pytest.mark.parametrize("parameters", ["/, x", "x, /, y, /", "x, *, y, /", "x, *args, /"])
def test_misplaced_positional_only_separator_is_rejected(parameters):
    source = f"def f({parameters}): pass\n"
    with pytest.raises(SyntaxError) as expected:
        compile(source, "slash.py", "exec")
    with pytest.raises(py_parse.ParseError, match=re.escape(expected.value.msg)):
        py_parse.parse(source, filename="slash.py")
