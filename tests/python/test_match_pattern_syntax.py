"""pcc accepts the patterns that CPython accepts and refuses the others with its message."""

import textwrap

import pytest

from pcc.frontends.python import py_parse


def _refusal(parse, source):
    try:
        parse(source)
    except (SyntaxError, py_parse.ParseError) as error:
        return getattr(error, "msg", None) or str(error)
    return None


def _cpython(source):
    return _refusal(lambda text: compile(text, "case.py", "exec"), source)


def _pcc(source):
    return _refusal(lambda text: py_parse.parse(text, "case.py"), source)


@pytest.mark.parametrize("pattern", [
    "x", "_", "x,", "*x,", "*x, y", "1 | 2, 3", "(x)", "(x,)", "()", "[]", "[1, 2,]", "[_, _]",
    "(1 | 2) as z", "(a as b, c)", "[a, [b, *c], {'k': (1 | 2) as d}]",
    "1", "-1", "+1", "1.5 - 2.5j", "-1j", "- 1 - 2j", "'a' 'b'", "None", "True | False",
    "a.b", "a.b.c()", "E()", "E(1, x=2)", "E(1,)",
    "{}", "{'a': 1,}", "{-1: x}", "{1+2j: x}", "{None: x}", "{a.b: x}", "{'a': x, **rest}",
])
def test_pattern_is_accepted(pattern):
    source = f"match s:\n    case {pattern}:\n        pass\n"
    assert _cpython(source) is None
    assert _pcc(source) is None


@pytest.mark.parametrize("pattern", [
    "x | 1", "1 | x | 2", "_ | 1", "1 | x", "[x] | [y]", "[x, x]", "x as x",
    "[*a, *b]", "1 as _", "1 as x.y",
    "f'a'", "1+2", "1j+2j", "1 + x", "- x", "not x", "*x", "(*x)",
    "{'a': x, 'a': y}", "{1: x, True: y}", "{0x1: x, 1: y}", "{**r, 'a': 1}", "{**_}",
    "{x: 1}", "{f(): 1}",
    "E(x=1, 2)", "E(x=1, x=2)", "E(x=)", "E(**x)", "E(*x)",
])
def test_pattern_is_refused_with_cpythons_message(pattern):
    source = f"match s:\n    case {pattern}:\n        pass\n"
    expected = _cpython(source)
    assert expected is not None
    assert expected in (_pcc(source) or "accepted")


@pytest.mark.parametrize("pattern", ["1 as x as y", "x if x else y"])
def test_text_after_a_pattern_is_refused(pattern):
    source = f"match s:\n    case {pattern}:\n        pass\n"
    assert _cpython(source) is not None
    assert _pcc(source) is not None


@pytest.mark.parametrize("cases", [
    ("_", "1"), ("x", "_"), ("1 | _", "2"), ("(x as y)", "1"),
])
def test_a_case_after_one_that_always_matches_is_refused(cases):
    source = "match s:\n" + "".join(f"    case {case}:\n        pass\n" for case in cases)
    expected = _cpython(source)
    assert expected is not None and "unreachable" in expected
    assert expected in (_pcc(source) or "accepted")


def test_a_guard_makes_a_case_conditional():
    source = "match s:\n    case x if x:\n        pass\n    case _:\n        pass\n"
    assert _cpython(source) is None
    assert _pcc(source) is None


@pytest.mark.parametrize("source", [
    "match = 1\nmatch[0] = 2\n",
    "match[x]: int = 3\n",
    "match (x)\n",
    "match(x, y)\n",
    "match -x:\n    case 1: pass\n",
    "match x, y:\n    case 1, 2: pass\n",
    "match *x, y:\n    case 1, 2: pass\n",
    "match [1]:\n    case 1: pass\n",
    "match {}:\n    case {}: pass\n",
    "case = match\nprint(case, match)\n",
])
def test_match_is_a_name_outside_the_statement(source):
    assert _cpython(textwrap.dedent(source)) is None
    assert _pcc(textwrap.dedent(source)) is None
