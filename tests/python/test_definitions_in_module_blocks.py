"""Definitions in the blocks of a module get closures like top-level ones.

Hoisting visited only the direct statements of a module. A function nested in
a function under a module-level ``if`` kept no captures and raised NameError
when it ran, and a class nested there stopped the compile. The programs run
natively in test_binding_programs_match_cpython.py.
"""

from pathlib import Path

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift

PROGRAMS = Path(__file__).resolve().parents[1] / "fixtures" / "native"


def _generate(source, name="m"):
    module = type_infer.infer_module(parse_and_lift(source, name + ".py", name))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    return codegen, codegen.generate(module)


@pytest.mark.parametrize("name", [
    "definitions_in_module_blocks",
    "global_definitions",
])
def test_program_compiles(name):
    _codegen, text = _generate((PROGRAMS / (name + ".py")).read_text(encoding="utf-8"), name)
    assert "strict.nolib.stub" not in text


@pytest.mark.parametrize("header, footer", [
    ("if flag:", ""),
    ("if flag:\n    pass\nelse:", ""),
    ("while flag:", "    break\n"),
    ("for flag in (1,):", ""),
    ("with flag:", ""),
    ("try:", "finally:\n    pass\n"),
    ("try:\n    pass\nexcept KeyError:", ""),
    ("try:\n    pass\nexcept KeyError:\n    pass\nelse:", ""),
    ("try:\n    pass\nfinally:", ""),
])
def test_every_block_is_visited(header, footer):
    codegen, _text = _generate(
        "flag = None\n" + header + "\n"
        "    def outer(a):\n"
        "        def inner():\n"
        "            return a\n"
        "        return inner\n"
        "    class Holder:\n"
        "        class Member:\n"
        "            pass\n"
        "        def make(self):\n"
        "            class Local:\n"
        "                owner = self\n"
        "            return Local\n" + footer
    )
    assert codegen._hoisted_capture_params["__nested_inner"] == ("a",)
    assert "Local" in codegen._hoisted_class_capture_params
    assert codegen._hoisted_qualnames["Local"] == "Holder.make.<locals>.Local"
    assert codegen._hoisted_qualnames["Member"] == "Holder.Member"


def test_boxed_parameters_belong_to_one_owner():
    """A method's parameter is not a cell because a function's is."""
    codegen, _text = _generate(
        "def step(value):\n"
        "    def advance():\n"
        "        nonlocal value\n"
        "        value += 1\n"
        "    advance()\n"
        "    return value\n"
        "class Plain:\n"
        "    def step(self, value):\n"
        "        return value\n"
        "class Pair:\n"
        "    @property\n"
        "    def item(self):\n"
        "        def read():\n"
        "            nonlocal self\n"
        "            self = 1\n"
        "        read()\n"
        "        return self\n"
        "    @item.setter\n"
        "    def item(self, value):\n"
        "        self.kept = value\n"
    )
    boxed = codegen._closure_boxed_params
    assert boxed["step"] == ("value",)
    assert boxed["Plain.step"] == ()
    assert boxed["Pair.item"] == ("self",)
