"""A read after a join keeps one arm's type only if both name one builtin class.

A local that holds a ``dict`` on one path and ``None`` on another shares one
object slot, so ``_typeconf_join_type`` asks for no widening. The read after
the join then kept the type of the arm inferred last, and
``isinstance(record, dict)`` folded to a constant from it: False for the
dict when ``None`` came last, True for ``None`` when the dict came last.

    try:
        record = json.loads(body)
    except json.JSONDecodeError:
        record = None
    if isinstance(record, dict):      # False natively for a dict

That shape is the Harness's reading of an engine's error body. Reads now
become ``dyn`` when the reaching types differ in builtin class; an optional
class instance keeps its class. The CPython comparison is the
join_keeps_builtin_identity case in test_python_cpython_alignment.py.
"""

from __future__ import annotations

import pytest

from pcc.frontends.python import py_ast as A
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module


def _isinstance_operand_types(source: str) -> list[str]:
    typed = infer_module(parse_and_lift(source, "<join>", "join"))
    found = []

    def visit(node):
        if isinstance(node, A.Call) and getattr(node.func, "ident", None) == "isinstance":
            found.append(type(node.args[0].ty).__name__)
        if isinstance(node, tuple):
            for item in node:
                visit(item)
            return
        if not hasattr(node, "__dataclass_fields__"):
            return
        for field in node.__dataclass_fields__:
            value = getattr(node, field, None)
            if isinstance(value, (tuple, A.Expr, A.Stmt)) or hasattr(value, "__dataclass_fields__"):
                visit(value)

    visit(typed.body)
    return found


JOINED = {
    "if-dict-none": "def f(flag):\n    if flag:\n        r = {'a': 1}\n    else:\n        r = None\n"
    "    return isinstance(r, dict)\n",
    "if-none-dict": "def f(flag):\n    if flag:\n        r = None\n    else:\n        r = {'a': 1}\n"
    "    return isinstance(r, dict)\n",
    "fallthrough-none-dict": "def f(flag):\n    r = None\n    if flag:\n        r = {'a': 1}\n"
    "    return isinstance(r, dict)\n",
    "try-dyn-none": "import json\ndef f(text):\n    try:\n        r = json.loads(text)\n"
    "    except ValueError:\n        r = None\n    return isinstance(r, dict)\n",
    "try-dyn-dict": "import json\ndef f(text):\n    try:\n        r = json.loads(text)\n"
    "    except ValueError:\n        r = {}\n    return isinstance(r, dict)\n",
    "if-list-dict": "def f(flag):\n    if flag:\n        r = [1]\n    else:\n        r = {'a': 1}\n"
    "    return isinstance(r, list)\n",
    "if-set-frozenset": "def f(flag):\n    if flag:\n        r = {1}\n    else:\n        r = frozenset((1,))\n"
    "    return isinstance(r, frozenset)\n",
    "loop-none-list": "def f(n):\n    r = None\n    for i in range(n):\n        r = [i]\n"
    "    return isinstance(r, list)\n",
}


@pytest.mark.parametrize("source", list(JOINED.values()), ids=list(JOINED))
def test_a_read_after_a_join_of_two_builtin_classes_is_dynamic(source):
    assert _isinstance_operand_types(source) == ["DynType"]


KEPT = {
    "same-class": ("def f(flag):\n    if flag:\n        r = {'a': 1}\n    else:\n        r = {'b': 2}\n"
                   "    return isinstance(r, dict)\n", "DictType"),
    "optional-instance": ("class C:\n    pass\n\ndef f(flag):\n    r = None\n    if flag:\n        r = C()\n"
                          "    return isinstance(r, dict)\n", "ClassType"),
    "int-bool-slot": ("def f(flag):\n    if flag:\n        r = 1\n    else:\n        r = True\n"
                      "    return isinstance(r, int)\n", None),
}


@pytest.mark.parametrize("source,expected", list(KEPT.values()), ids=list(KEPT))
def test_a_join_within_one_builtin_class_or_an_optional_instance_keeps_its_type(source, expected):
    types = _isinstance_operand_types(source)
    assert len(types) == 1 and types[0] != "DynType", types
    if expected is not None:
        assert types == [expected]
