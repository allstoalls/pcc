"""An inferred float or bool type holds while every store of the module has it."""

import pytest

from pcc.frontends.python.field_stores import FieldStores
from pcc.frontends.python.item_stores import mixed_item_names
from pcc.frontends.python.py_ast import BoolType, FloatType, IntType
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module

FLOAT, BOOL, INT = FloatType(name="float"), BoolType(name="bool"), IntType(name="int")


def _stores(body: str, start: str = "0.0") -> FieldStores:
    source = f"class A:\n    def __init__(self):\n        self.x = {start}\n" + body
    return FieldStores(parse_and_lift(source, "m.py", "m"))


@pytest.mark.parametrize("body, kept", [
    ("    def move(self, dt: float):\n        self.x += dt\n", True),
    ("    def move(self, dt):\n        self.x = self.x + 0.5 * dt\n", True),
    ("    def move(self, dt):\n        self.x = dt\n", False),
    ("    def move(self):\n        self.x = None\n", False),
    ("    def move(self):\n        self.x = 0\n", False),
    ("    def move(self):\n        self.y, self.x = 1, 2.0\n", True),
    ("    def move(self, pair):\n        self.y, self.x = pair\n", False),
    ("class B(A):\n    def move(self):\n        self.x = 'far'\n", False),
    ("class B:\n    def move(self):\n        self.x = 'far'\n", True),
    ("class B(A):\n    x = None\n", False),
    ("def move(a):\n    a.x = None\n", False),
    ("def move(a):\n    for a.x in 'abc':\n        pass\n", False),
    ("def move(a):\n    setattr(a, 'x', None)\n", False),
    ("import math\ndef move(a):\n    a.x = math.sqrt(2)\n", True),
])
def test_float_field_type_holds_for_every_store(body, kept):
    assert _stores(body).keeps("A", "x", FLOAT) is kept


@pytest.mark.parametrize("value, kept", [
    ("True", True), ("not other", True), ("other is None", True), ("other == 1", False),
    ("other", False), ("None", False), ("1", False),
])
def test_bool_field_type_holds_for_every_store(value, kept):
    stores = _stores(f"    def set(self, other):\n        self.x = {value}\n", "False")
    assert stores.keeps("A", "x", BOOL) is kept


@pytest.mark.parametrize("value, kept", [
    ("other", True), ("self.x + other", True), ("self.x / 2", False), ("None", False), ("1.5", False),
])
def test_int_field_keeps_its_object_until_a_store_is_known_to_differ(value, kept):
    stores = _stores(f"    def set(self, other):\n        self.x = {value}\n", "0")
    assert stores.keeps("A", "x", INT) is kept


def test_private_names_are_mangled():
    source = "class A:\n    def __init__(self):\n        self.__x = 0.0\n    def drop(self):\n        self.__x = None\n"
    stores = FieldStores(parse_and_lift(source, "m.py", "m"))
    assert not stores.keeps("A", "_A__x", FLOAT)


@pytest.mark.parametrize("store, mixed", [
    ("xs.append(2.5)", False), ("xs.append(None)", True), ("xs.insert(0, 1)", True), ("xs[0] = 'a'", True),
    ("xs[0] = xs[0] * 2", False), ("xs.extend([1.5, None])", True), ("xs[:] = [None]", False),
])
def test_items_of_another_type_are_found_by_their_stores(store, mixed):
    module = infer_module(parse_and_lift(f"def f():\n    xs = [1.5]\n    ys = xs[0]\n    {store}\n    return ys\n", "m.py", "m"))
    declared = module.body[0].body[0].targets[0].ty.elem
    assert (declared.name == "dyn") is mixed
    assert mixed_item_names(module.body[0].body) == set()
