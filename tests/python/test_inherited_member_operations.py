"""The numbers by which a builtin type's methods are called on the value that an instance keeps."""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import load_functions

RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py"
MEMBERS = RUNTIME / "py_inherited_members.py"
FROZENSET = -6


def _numbers(path):
    return {
        node.targets[0].id: node.value.value
        for node in ast.parse(path.read_text(encoding="utf-8")).body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Constant)
    }


def _model(namespace):
    noted = []
    values = dict(vars(abi), **_numbers(MEMBERS))
    values.update({
        "_FROZENSET_CLASS_TAG": FROZENSET, "null": lambda: None, "ptr_is_null": lambda value: value is None,
        "cstr": lambda text: text, "strlen": len, "py_str_new": lambda text, size: text[:size],
        "py_dict_get": lambda table, key: table.get(key), "py_decref": lambda value: None, "py_err_occurred": lambda: 0,
        "_note_number": lambda member, number: noted.append((member, number)),
    })
    load_functions(MEMBERS, {
        "_container_operation_name", "_list_operation_name", "_dict_operation_name", "_set_operation_name",
        "_owner_block", "_note_operation", "pcc_inherited_members_note", "pcc_inherited_initializer_note",
    }, values, local_helpers=False)
    return values, noted


@pytest.mark.parametrize("kind, tag", [(list, abi.PY_TYPE_LIST), (dict, abi.PY_TYPE_DICT), (set, abi.PY_TYPE_SET), (frozenset, FROZENSET)])
def test_each_operation_is_one_method_of_its_type(kind, tag):
    namespace = {name: name for name in vars(kind)}
    values, noted = _model(namespace)
    assert values["pcc_inherited_members_note"](namespace, tag) == 0
    names = [name for name, _ in noted]
    block = values["_owner_block"](tag)
    numbers = [number - block for _, number in noted]
    assert len(set(names)) == len(names) == len(set(numbers)) and all(0 < number < values["_OWNER_BLOCK"] for number in numbers)
    assert (("__init__", block + values["_INIT"]) in noted) == ("__init__" in vars(kind)) == (kind is not frozenset)
    ordinary = {name for name in vars(kind) if not name.startswith("_") and callable(getattr(kind, name))}
    assert ordinary - set(names) == ({"fromkeys"} if kind is dict else set())


def test_each_exception_initializer_has_the_number_of_its_class():
    members = {
        "py_exc_builtin_class_if_made": lambda tag: tag, "global_load_ptr": lambda name: name, "global_addr": lambda name: name,
        **dict(vars(abi)), "null": lambda: None, "ptr_is_null": lambda value: value is None,
        **_numbers(RUNTIME / "py_class_members.py"),
    }
    load_functions(RUNTIME / "py_class_members.py", {"_exception_namespace_tag"}, members, local_helpers=False)
    tags = [tag for index in range(members["_UNICODE_ERROR_NAMESPACE"] + 3) if (tag := members["_exception_namespace_tag"](index)) >= 0]
    # BaseException, and the classes with members of their own or a __str__.
    assert sorted(tags) == [0, 4, 6, 8, 10, 14, 20, 49, 53, 58, 59, 60]
    for tag in tags:
        for namespace in ({"__init__": "found"}, {}):
            values, noted = _model(namespace)
            assert values["pcc_inherited_initializer_note"](namespace, tag) == 0
            number = values["_OF_EXCEPTION"] + tag
            assert noted == ([("found", number)] if namespace else [])
            assert values["_OF_STR"] + values["_OWNER_BLOCK"] <= number < values["_OF_EXCEPTION"] + 2 * values["_OWNER_BLOCK"]


def test_tuple_and_str_keep_the_numbers_of_their_own_modules():
    own = _numbers(MEMBERS)
    values = dict(vars(abi), cstr=lambda text: text, null=lambda: None, **_numbers(RUNTIME / "py_class_special.py"))
    load_functions(RUNTIME / "py_class_special.py", {"_tuple_method_name"}, values, local_helpers=False)
    for name, number in own.items():
        if match := re.fullmatch(r"_TUPLE_([A-Z]+)", name):
            text = match[1].lower()
            assert values["_tuple_method_name"](number) in (text, f"__{text}__")
    assert own["_STR_LEN"] == _numbers(RUNTIME / "py_class_builtin_types.py")["_STR_METHOD_LEN"]


def test_the_table_has_a_descriptor_for_every_number():
    own = _numbers(MEMBERS)
    words = re.search(r'define_global_null_ptr_array\("pcc_inherited_member_descriptors", (\d+)\)', MEMBERS.read_text(encoding="utf-8"))
    blocks = [number for name, number in own.items() if name.startswith("_OF_")]
    # The exceptions, the last, have two blocks.
    assert len(set(blocks)) == 7 and max(blocks) == own["_OF_EXCEPTION"]
    assert int(words[1]) == 2 * (own["_OF_EXCEPTION"] + 2 * own["_OWNER_BLOCK"])
    # No vector call takes as many arguments, so it leaves such a function alone.
    calls = _numbers(RUNTIME / "py_class_create.py") | _numbers(RUNTIME / "py_func.py")
    assert own["_MEMBER_FORMALS"] == 255 > calls["_VECTOR_FRAME_MAX_ARGS"]
