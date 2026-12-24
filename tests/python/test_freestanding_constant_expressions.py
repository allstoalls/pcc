"""Integer constant expressions at module scope in freestanding modules."""
import pytest

from pcc.frontends.python.freestanding_constants import (
    collect_module_int_constants,
    constant_int_value,
    fold_module_int_constants,
)
from pcc.frontends.python.py_ast import Assign
from pcc.frontends.python.py_lift import lift_module
from pcc.frontends.python.py_parse import parse


def _constants(source: str):
    text = "__pcc_freestanding__ = True\n" + source
    return collect_module_int_constants(lift_module(parse(text, filename="m.py"), "m.py", "m"))


@pytest.mark.parametrize("expression", [
    "7", "-7", "~7", "0o17", "0xFF", "3 + 4", "3 - 9", "-6 * 7", "-7 // 2", "-7 % 3", "7 % -3",
    "12 & 10", "12 | 3", "12 ^ 10", "1 << 12", "-256 >> 4", "1 << 62", "(1 << 62) - 1 + (1 << 62)",
    "-(1 << 62) * 2", "BASE", "BASE + 4 * SIZE", "-BASE", "~(BASE | SIZE)", "+SIZE", "SIZE << 3 & -16",
])
def test_value_matches_python(expression):
    names = {"BASE": 4096, "SIZE": 24}
    constants = _constants("BASE = 4096\nSIZE = 24\nVALUE = " + expression + "\n")
    assert constants["VALUE"] == eval(expression, {}, names)


@pytest.mark.parametrize("expression", [
    "LATER", "UNKNOWN + 1", "1 // 0", "1 % 0", "1 << 64", "1 << -1", "1 << 63", "(1 << 62) * 2", "(1 << 62) * 2 - 1",
    "-(1 << 62) * 2 - 1", "2 ** 3", "1 / 1", "1.5", "f(1)", "'a'",
])
def test_other_values_are_not_constants(expression):
    constants = _constants("VALUE = " + expression + "\nLATER = 1\n")
    assert constants == {"LATER": 1}


def test_rebound_name_is_not_a_constant():
    assert _constants("A = 1\nA = 2\nB = 3\n") == {"B": 3}


def test_unknown_expression_has_no_value():
    assert constant_int_value(object(), {}) is None


def test_runtime_port_defines_a_computed_constant_with_its_value():
    """A port has no module init that could compute it."""
    source = (
        "__pcc_runtime_port__ = True\nBASE = 8\nLONG = 1 << 56\nBOTH: int = LONG | BASE\nWORD = 'a'\n"
        "def read():\n    return LONG\n"
    )
    module = fold_module_int_constants(lift_module(parse(source, filename="m.py"), "m.py", "m"))
    values = {statement.targets[0].ident: statement.value for statement in module.body if isinstance(statement, Assign)}
    assert (values["BASE"].value, values["LONG"].value, values["BOTH"].value) == (8, 1 << 56, 1 << 56 | 8)
    assert values["WORD"].value == "a"
