"""The host model loader binds what production bodies read."""
from __future__ import annotations

from runtime_body_model import load_functions

from pcc.runtime.py import py_abi_constants


def test_load_functions_binds_generated_abi_constants_the_model_left_unbound(tmp_path):
    module = tmp_path / "abi_reader.py"
    module.write_text(
        "from pcc.runtime.py.py_abi_constants import (\n"
        "    PYOBJECTHEADER_TYPE_TAG_OFFSET,\n"
        "    PY_FLAG_IMMORTAL as IMMORTAL,\n"
        ")\n"
        "\n"
        "def layout():\n"
        "    return PYOBJECTHEADER_TYPE_TAG_OFFSET, IMMORTAL\n",
        encoding="utf-8",
    )
    namespace = load_functions(module, {"layout"}, {})
    assert namespace["layout"]() == (
        py_abi_constants.PYOBJECTHEADER_TYPE_TAG_OFFSET,
        py_abi_constants.PY_FLAG_IMMORTAL,
    )
    # A model's own binding of the name wins.
    namespace = load_functions(module, {"layout"}, {"IMMORTAL": 99})
    assert namespace["layout"]() == (py_abi_constants.PYOBJECTHEADER_TYPE_TAG_OFFSET, 99)


def test_the_same_bodies_are_compiled_once_and_run_in_each_namespace(tmp_path):
    source = tmp_path / "bodies.py"
    source.write_text(
        "LIMIT = 3\n"
        "def helper():\n    return state\n"
        "def read():\n    return [helper(), LIMIT]\n",
        encoding="utf-8",
    )
    first = load_functions(source, {"read"}, {"state": "first"})
    second = load_functions(source, {"read"}, {"state": "second"})
    assert first["read"].__code__ is second["read"].__code__
    assert first["read"].__globals__ is first
    assert (first["read"](), second["read"]()) == (["first", 3], ["second", 3])
    # A model's own double and its own value of the constant stay.
    third = load_functions(
        source, {"read"}, {"state": "third", "helper": lambda: "double", "LIMIT": 9})
    assert third["read"]() == ["double", 9]


def test_a_constant_of_another_module_keeps_its_own_value(tmp_path):
    one, two = tmp_path / "one.py", tmp_path / "two.py"
    one.write_text("LIMIT = 1\ndef first():\n    return LIMIT\n", encoding="utf-8")
    two.write_text("LIMIT = 2\ndef second():\n    return LIMIT\n", encoding="utf-8")
    alone = load_functions(two, {"second"}, {})
    both = load_functions(two, {"second"}, load_functions(one, {"first"}, {}))
    assert alone["second"]() == 2
    assert (both["first"](), both["second"]()) == (1, 2)
