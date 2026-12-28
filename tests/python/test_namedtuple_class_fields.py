"""typing.NamedTuple class syntax and tuple behavior (typing spec, NamedTuples)."""
from __future__ import annotations

import subprocess
import sys

import pytest

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_dependency_closure import _source_absolute_imports_for_discovery
from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


SOURCE = """from typing import NamedTuple as NT
import typing as t

class Pair(NT):
    first: int
    second: str

class Factors(t.NamedTuple):
    U: object
    S: object
    Vh: object

item = object()
pair = Pair(second="right", first=42)
print(pair, type(pair) is Pair, isinstance(pair, tuple))
print(pair.first, pair.second, pair[0], pair[-1], tuple(pair))
print(Pair._fields, Pair.__match_args__, Pair.__module__)
print(pair._replace(first=11), pair._asdict())
v = Factors(item, pair, item)
left, middle, right = v
print(v.U is left, middle is pair, v.Vh is item, left is right, len(v))
try:
    Pair(1)
except TypeError:
    print("missing field")
try:
    Pair(1, "x", first=2)
except TypeError:
    print("duplicate field")
"""

BODIES = r'''
# typing.NamedTuple classes with defaults, methods and other class attributes
import copy
import typing
from typing import NamedTuple, Optional


class Point(NamedTuple):
    """A point."""
    x: int
    y: int = 3
    unit = "cm"

    def norm(self):
        return self.x * self.x + self.y * self.y

    def __str__(self):
        return f"<{self.x},{self.y}{self.unit}>"

    @property
    def flipped(self):
        return Point(self.y, self.x)

    @classmethod
    def origin(cls):
        return cls(0, 0)

    @staticmethod
    def dims():
        return 2

    def __add__(self, other):
        return Point(self.x + other.x, self.y + other.y)

    def __bool__(self):
        return self.x != 0


class Item(typing.NamedTuple):
    name: str
    price: float = 1.5
    tags: Optional[list] = None
    parent: "Optional[Item]" = None


p = Point(1)
print(p, repr(p), p.norm(), p.flipped, Point.origin(), Point.dims(), p + Point(x=2, y=2))
print(Point._field_defaults, Point._fields, Point.__doc__, Point.__qualname__, Point.__module__, Point.__name__)
x, y = p
print(x, y, p._replace(x=8), p._asdict(), isinstance(p, tuple), p == (1, 3), hash(p) == hash((1, 3)))
print(bool(p), bool(Point(0)), len(p), p[1], p[-1], list(p), max(Point(1, 9), Point(2, 0)))
print(sorted([Point(3), Point(1, 1), Point(1)]), Point(*[4, 5]), Point(**{"x": 6}), Point._make([7, 8]))
Point._field_defaults["y"] = 99
print("independent defaults", Point(4).y, Point(x=5).y, Point(y=9, x=4).y)
for data in ({"z": 1}, {"x": 2}):
    try:
        Point(1, **data)
    except TypeError as error:
        print("binding", error)
class Field(str):
    pass
print("keyword subclass", Point(**{Field("x"): 7}).y)
item = Item("a", parent=Item("b", 2.5, ["t"]))
print(item, item.parent.price, item.parent.tags, item.tags is None)
print(copy.copy(item) == item, copy.deepcopy(item) == item, type(copy.copy(item)) is Item)
match p:
    case Point(1, y=b):
        print("matched", b)


def local(k):
    class Pair(NamedTuple):
        a: int
        b: int = k

        def total(self):
            return self.a + self.b + k
    return Pair


class Holder:
    class Inner(NamedTuple):
        left: int
        right: int = 2

        def both(self):
            return self.left, self.right

    if True:
        class Other(NamedTuple):
            only: str = "o"


Pair = local(5)
print(Pair(1), Pair(1).total(), Pair.__qualname__, local(6)(1).total())
print(Holder.Inner(1).both(), Holder.Inner.__qualname__, Holder.Other(), Holder.Other.__qualname__)


class Named(Point):
    def norm(self):
        return "named", super().norm()


print(Named(2, 2).norm(), Named(2).y, isinstance(Named(1), Point), Named(1, 2) == Point(1, 2))
for call in (lambda: Point(), lambda: Point(1, 2, 3), lambda: Point(1, x=2), lambda: Point(1, z=2)):
    try:
        call()
    except TypeError:
        print("TypeError")
try:
    class Bad(NamedTuple):
        a: int = 1
        b: int
except TypeError as error:
    print(error)
try:
    class Bad2(NamedTuple):
        a: int = 1

        def _asdict(self):
            return {}
except AttributeError as error:
    print(error)
try:
    p.x = 5
except AttributeError as error:
    print("AttributeError")


class Empty(NamedTuple):
    pass


class Noted:
    def __set_name__(self, owner, name):
        self.seen = owner.__name__, name


class WithHook(NamedTuple):
    a: int
    note = Noted()


print(Empty(), Empty._fields, WithHook.note.seen, WithHook(1).note.seen)

class Hooks(NamedTuple):
    a: int

    def kind(self):
        return self.__class__.__name__


print(Hooks(1).kind())
try:
    class Super(NamedTuple):
        a: int

        def kind(self):
            return super().__repr__()
except TypeError as error:
    print(error)
'''

SHAPES = '''
from typing import NamedTuple


class Size(NamedTuple):
    width: int
    height: int = 10

    def area(self) -> int:
        return self.width * self.height


class Box(NamedTuple):
    size: Size


def make(n) -> Size:
    return Size(n)
'''

CONSUMER = '''
from shapes import Size, make, Box


class Big(Size):
    def area(self):
        return -super().area()


s = make(3)
print(s, s.area(), s.width, Size(1, 2).area(), Size(width=4).height, Big(5, 6).area(), Box(Size(7)).size.area())
w, h = Size(8, 9)
print(w, h, Size.__module__, type(s) is Size)
'''


@pytest.mark.parametrize("header,base", [
    ("from typing import NamedTuple", "NamedTuple"),
    ("from typing import NamedTuple as NT", "NT"),
    ("import typing", "typing.NamedTuple"),
    ("import typing as t", "t.NamedTuple"),
])
def test_namedtuple_fields_keep_order_without_evaluating_the_annotation(header, base):
    source = header + "\nclass Result(" + base + "):\n    z: Array[Any]\n    a: pkg.Array\n"
    module = parse_and_lift(source, "results.py", "results")
    statement = module.body[-1]
    assert isinstance(statement, pa.Assign)
    assert statement.targets[0].ident == "Result"
    assert isinstance(statement.value, pa.Call)
    assert tuple(field.value for field in statement.value.args[1].elems) == ("z", "a")
    assert "collections" in _source_absolute_imports_for_discovery(source)


@pytest.mark.parametrize("source", [
    "from typing import Optional\nclass NamedTuplePair: pass\n",
    "from typing import NamedTuple\nx = 1\n",
    "class NamedTuple: pass\n",
    "from typing import Any\nclass Pair:\n    label = 'NamedTuple'\n",
])
def test_unrelated_annotations_do_not_require_collections(source):
    assert "collections" not in _source_absolute_imports_for_discovery(source)


@pytest.mark.parametrize("source", [
    "class NamedTuple: pass\nclass C(NamedTuple):\n    x: int\n",
    "from typing import NamedTuple as NT\nNT = other\nclass C(NT):\n    x: int\n",
    "class C(NT):\n    x: int\nfrom typing import NamedTuple as NT\n",
    "import typing as t\nclass C(t.NamedTuple):\n    x: int\n    def f(self): return self.x\n",
    "from typing import NamedTuple\nclass C(NamedTuple):\n    x: int = 1\n",
])
def test_unproven_bases_or_body_effects_are_not_dropped(source):
    module = parse_and_lift(source, "results.py", "results")
    assert any(isinstance(node, pa.ClassDef) and node.name == "C" for node in module.body)


@pytest.mark.parametrize("source,lowered", [
    ("from typing import NamedTuple\nclass C(NamedTuple):\n    x: int = 1\n    y: str = ''\n", ("x", "y")),
    ("import typing as t\nclass C(t.NamedTuple):\n    x: int\n    def f(self): return self.x\n", ("x",)),
    ("from typing import NamedTuple\nclass C(NamedTuple):\n    pass\n", ()),
])
def test_a_body_with_effects_runs_and_hands_its_namespace_to_the_factory(source, lowered):
    module = parse_and_lift(source, "results.py", "results")
    statement = module.body[-1]
    assert isinstance(statement, pa.ClassDef) and statement.bases == ()
    assert [key for key, _value in statement.keywords] == ["metaclass", "fields"]
    assert tuple(field.value for field in statement.keywords[1][1].elems) == lowered


@pytest.mark.parametrize("source", [
    "from typing import NamedTuple\nclass C(NamedTuple, object):\n    x: int\n",
    "from typing import NamedTuple\ndef f(NamedTuple):\n    class C(NamedTuple):\n        x: int = 1\n",
])
def test_other_statements_keep_their_base(source):
    statement = parse_and_lift(source, "results.py", "results").body[-1]
    if isinstance(statement, pa.FuncDef):
        statement = statement.body[0]
    assert isinstance(statement, pa.ClassDef) and statement.bases


@pytest.mark.parametrize("head", [
    "from typing import NamedTuple\nclass C(NamedTuple):\n",
    "import typing as t\nclass C(t.NamedTuple):\n",
    "from dataclasses import dataclass\n@dataclass\nclass C:\n",
])
@pytest.mark.parametrize("block", ["if flag:\n        x: int = 1\n", "try:\n        pass\n    finally:\n        x: int\n"])
def test_a_field_that_only_the_running_program_knows_is_refused(head, block):
    with pytest.raises(Exception, match="annotates a field that the class has only when it runs"):
        parse_and_lift(head + "    y: int\n    " + block, "results.py", "results")


def test_a_type_checking_block_declares_no_field():
    source = "from typing import NamedTuple, TYPE_CHECKING\nclass C(NamedTuple):\n    y: int\n    if TYPE_CHECKING:\n        x: int\n"
    statement = parse_and_lift(source, "results.py", "results").body[-1]
    assert isinstance(statement, pa.Assign) and statement.targets[0].ident == "C"
    assert isinstance(statement.value, pa.Call)
    assert [field.value for field in statement.value.args[1].elems] == ["y"]

    # A real method still needs a class namespace. The same field rule applies.
    statement = parse_and_lift(source + "    def read(self): return self.y\n", "results.py", "results").body[-1]
    assert isinstance(statement, pa.ClassDef)
    assert [field.value for field in statement.keywords[1][1].elems] == ["y"]


@pytest.mark.integration
def test_namedtuple_class_bodies_match_cpython(tmp_path, threaded_pcc_runtime_archive):
    run_both(tmp_path, threaded_pcc_runtime_archive, BODIES)


@pytest.mark.integration
def test_namedtuple_class_of_another_module_matches_cpython(tmp_path, threaded_pcc_runtime_archive):
    run_both(tmp_path, threaded_pcc_runtime_archive, CONSUMER, shapes=SHAPES)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_namedtuple_program_matches_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    reference = subprocess.run(
        [sys.executable, "-I", "-c", SOURCE], capture_output=True, text=True, check=True, timeout=10,
    )
    assert not reference.stderr
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        SOURCE, reference.stdout, tmp_path, python_program_compiler, mode,
        explicit_owned_runtime, capfd, provenance_probe="2",
    )
