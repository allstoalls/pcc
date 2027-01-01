"""Calls with ``*`` and ``**`` operands hand over the slots of their operands, in Python's order."""
from __future__ import annotations

import re

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module

ENTRY = "py_obj_call_unpacked_roots"


def emitted(source: str) -> str:
    module = infer_module(parse_and_lift(source, "calls.py", "calls"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    codegen._skip_program_main = True
    return str(codegen.generate(module))


def body_of(text: str, name: str) -> str:
    return re.search(r"^define [^\n]*@user_calls_" + name + r"\(.*?^}", text, re.S | re.M).group(0)


def called(body: str) -> list[str]:
    """The runtime entries that decide about the call, in order."""
    wanted = (ENTRY, "py_call_hold_star", "py_obj_call_slots", "py_obj_call", "py_call_merge_kwargs_for_call",
              "py_tuple_loop_source", "py_load_method_roots", "py_obj_getattr", "py_format_item", "py_obj_min_max_args", "py_obj_subscript")
    return [name for name in re.findall(r"\bcall [^\n@]*@(\w+)\(", body) if name in wanted]


def shape(body: str) -> tuple[int, int, int]:
    """Positional operands, keyword operands, and the bits of the stars."""
    word = int(re.search(r"@" + ENTRY + r"\([^\n]*?, i64 (\d+), ptr [^\n]*\)", body).group(1))
    return word & 255, word >> 8 & 255, word >> 16


PROBE = '''
class Plain:
    def m(self, *items, **names):
        return items


def target(*items, **names):
    return items


def probe(f, a, t, u, d, o: Plain):
    return CALL
'''


@pytest.mark.parametrize(("call", "expected"), [
    ("f(*t)", (1, 0, 1)),
    ("f(a, *t)", (2, 0, 2)),
    ("f(*t, a, *u)", (3, 0, 5)),
    ("f(**d)", (0, 1, 0)),
    ("f(a, *t, k=a, **d)", (2, 2, 2)),
    ("target(*t, **d)", (1, 1, 1)),
])
def test_bound_operands_stay_in_their_slots(call, expected):
    body = body_of(emitted(PROBE.replace("CALL", call)), "probe")
    assert called(body) == [ENTRY]
    assert shape(body) == expected


@pytest.mark.parametrize("call", ["f(*t, a())", "f(a, *t, k=a())", "f(a, *t, **a())", "f(*t, *a())", "f(*t, a.b)"])
def test_an_operand_that_runs_something_comes_after_the_unpacking(call):
    body = body_of(emitted(PROBE.replace("CALL", call)), "probe")
    assert called(body)[0] == "py_call_hold_star" and called(body)[-1] == ENTRY
    hold = body.index("@py_call_hold_star(")
    later = re.search(r"@(?:py_obj_call_value_roots|py_obj_getattr\w*|py_attr_load\w*)\(", body[hold:])
    assert later is not None


def test_the_only_positional_operand_waits_for_the_keywords():
    body = body_of(emitted(PROBE.replace("CALL", "f(*t, k=a())")), "probe")
    assert "py_call_hold_star" not in called(body) and called(body)[-1] == ENTRY


def test_keywords_that_could_change_are_merged_where_they_stand():
    body = body_of(emitted(PROBE.replace("CALL", "f(**d, k=a())")), "probe")
    assert "py_call_merge_kwargs_for_call" in called(body) and called(body)[-1] == ENTRY
    assert shape(body) == (0, 1, 0)


def test_a_method_gets_the_slots_too():
    # Text output keeps the plain attribute lookup; an object file loads the
    # method without binding it (tests/fixtures/native/star_calls.py runs it).
    for receiver in ("o", "a"):
        body = body_of(emitted(PROBE.replace("CALL", receiver + ".m(*t, **d)")), "probe")
        assert called(body) == ["py_obj_getattr", ENTRY] and shape(body) == (1, 1, 1)


def test_a_generator_keeps_the_tuple():
    source = "def probe(f, t):\n    got = yield 1\n    yield f(*t, got)\n"
    assert not re.search(r"\bcall [^\n]*@" + ENTRY, emitted(source))


def test_a_decorated_function_is_called_with_its_slots():
    source = "def keep(f):\n    return lambda *a: f(*a)\n@keep\ndef target(a, b):\n    return a\ndef probe(a, b):\n    return target(a, b)\n"
    body = body_of(emitted(source), "probe")
    assert "py_tuple_new" not in body and not called(body)
    assert "@py_obj_call_value_roots(" in body or "@py_obj_call_vector_borrowed_roots(" in body


@pytest.mark.parametrize(("call", "expected"), [
    ("'{} {}'.format(*t)", ["py_tuple_loop_source", "py_format_item", "py_format_item"]),
    ("'{}{}'.format(a, *t)", ["py_call_hold_star", "py_format_item"]),
    ("'{x}'.format(**d)", ["py_call_merge_kwargs_for_call", "py_obj_subscript"]),
    ("max(*t)", ["py_tuple_loop_source", "py_obj_min_max_args"]),
    ("min(a, *t)", ["py_obj_min_max_args"]),
])
def test_known_callables_take_the_operands_directly(call, expected):
    names = called(body_of(emitted(PROBE.replace("CALL", call)), "probe"))
    assert [name for name in names if name not in ("py_obj_getattr",)] == expected


@pytest.mark.parametrize("call", ["'{} {}'.format(*t, a)", "'{:{}}'.format(*t)", "'{x[0]}'.format(**d)", "'{x}{y}'.format(y=a, **d)"])
def test_other_templates_take_the_method(call):
    assert called(body_of(emitted(PROBE.replace("CALL", call)), "probe"))[-1] == ENTRY
