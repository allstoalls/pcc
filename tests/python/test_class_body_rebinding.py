"""The last binding of a name in a class body is the one the class keeps.

class_gen keeps one method for a name. ``def m`` written twice kept the first
``m``, and ``b = m`` between them had no function to read. py_lift now runs
every ``def`` a later one replaces through an assignment, as it does for a
decorated one, and an alias of a name bound twice is an ordinary attribute.

``b = f`` in a subclass, or a decorated ``def b``, hides an inherited method
``b``; a call used to go straight to the inherited one. The programs compare
with CPython.
"""
from __future__ import annotations

import pytest

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.codegen.class_override_index import (
    CLASS_ATTRIBUTE_NAMES,
    DESCENDANT_METHODS,
    annotate_descendant_class_facts,
    class_attribute_names,
)
from pcc.frontends.python.method_decorators import (
    HIDDEN_METHOD_PREFIX,
    hidden_definition_name,
    public_method_name,
)
from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.test_unproven_receiver_field_access import _run_both, _write


_REBOUND = '''
import sys

log = []


def note(value):
    log.append(value)
    return value


def wrap(function):
    def inner(self, *args):
        return "w" + str(function(self, *args))
    return inner


def call(obj):
    return obj.m()


class Twice:
    def m(self):
        return 1

    def m(self):
        return 2


print(Twice().m(), call(Twice()), Twice.m(None), getattr(Twice(), "m")(), Twice.__dict__["m"](None))


class Between:
    def m(self):
        return "first"
    old = m

    def m(self):
        return "second " + self.old()
    both = [m, old]


print(Between().m(), [function(Between()) for function in Between.both], Between.old.__name__)


class Defaults:
    def m(self, a=note(1)):
        return a

    def m(self, a=note(2)):
        return a


print(Defaults().m(), log)


class Decorated:
    @wrap
    def m(self):
        return "one"

    @wrap
    def m(self):
        return "two"

    def n(self):
        return "plain"

    @wrap
    def n(self):
        return "wrapped"

    @wrap
    def k(self):
        return "wrapped"

    def k(self):
        return "plain"


print(Decorated().m(), Decorated().n(), Decorated().k())
print([name for name in dir(Decorated) if name.startswith("__pcc")])


class Table:
    handlers = {}

    def case(key, table=handlers):
        def register(function):
            table[key] = function
            return function
        return register

    @case(1)
    def _(self):
        return "one"

    @case(2)
    def _(self):
        return "two"

    @case(3)
    def _(self):
        return "three"


print([Table.handlers[key](None) for key in (1, 2, 3)], Table.handlers[2].__name__, Table._.__name__)


class Special:
    def __init__(self):
        self.a = 1

    def __init__(self, a, b=3):
        self.a = a
        self.b: int = b

    def __eq__(self, other):
        return False

    def __eq__(self, other):
        return "eq"

    def __init_subclass__(cls):
        cls.tag = 1

    def __init_subclass__(cls):
        cls.tag = 2

    def total(self):
        return self.a + self.b


class SpecialChild(Special):
    pass


def total(item: Special):
    return item.total() + item.b


print(Special(5).a, Special(1) == Special(2), SpecialChild.tag, total(Special(5)), Special(1, 2).total())


class Kinds:
    @staticmethod
    def s(x, y=2):
        return x + y
    old_s = s

    @staticmethod
    def s():
        return "s"

    @staticmethod
    def t():
        return "static"

    def t(self):
        return "instance"

    @classmethod
    def c(cls, x):
        return cls.__name__, x
    old_c = c

    @classmethod
    def c(cls):
        return cls.__name__

    def g(self):
        yield 1

    def g(self):
        yield 2
        yield 3

    def __p(self):
        return 1

    def __p(self):
        return 2

    def private(self):
        return self.__p()


print(Kinds.s(), Kinds().s(), Kinds.old_s(1), Kinds().old_s(1, 1), Kinds().t())
print(Kinds.c(), Kinds.old_c(3), list(Kinds().g()), Kinds().private())


class Properties:
    @property
    def p(self):
        return self._p

    @p.setter
    def p(self, value):
        self._p = value

    @p.deleter
    def p(self):
        self._p = "gone"
    old = p

    @property
    def p(self):
        return "new", self._p

    @p.setter
    def p(self, value):
        self._p = value * 2

    @property
    def q(self):
        return self._q

    @q.setter
    def q(self, value):
        self._q = value

    @q.setter
    def q(self, value):
        self._q = value * 3

    def r(self):
        return "method"

    @property
    def r(self):
        return "property"


item = Properties()
item.p = 4
item.q = 5
print(item.p, item.old, item.q, item.r)
item.old = 9
print(item.p)
del item.old
print(item.p)


class Mixed:
    x = 1
    y = x

    def x(self):
        return "x"

    def z(self):
        return "z"
    z = 3

    def deleted(self):
        return 1
    del deleted

    def deleted(self):
        return 2

    def cond(self):
        return 1
    if len(sys.argv) > 0:
        def cond(self):
            return 2

    def own(self):
        return "own"
    own = wrap(own)


print(Mixed().x(), Mixed.y, Mixed.z, Mixed().deleted(), Mixed().cond(), Mixed().own())


class Aliases:
    def a(self):
        return 1
    b = a

    def b(self):
        return 2

    def c(self):
        return 3
    d = e = c
    c = 5


print(Aliases().a(), Aliases().b(), Aliases.c, Aliases().d(), Aliases().e())


class Base:
    def m(self):
        return "base"


class Super(Base):
    def m(self):
        return "x" + super().m()
    old = m

    def m(self):
        return "y" + self.old() + super().m() + __class__.__name__


print(Super().m())


class Chained:
    a = b = note([1])
    x, y = note((2, 3))
    d = e, f = note((4, 5))
    g = h = []


Chained.g.append(6)
print(log, Chained.a is Chained.b, Chained.x, Chained.y, Chained.d, Chained.e, Chained.f, Chained.h)
'''

_BASES = '''
import functools


def deco(function):
    @functools.wraps(function)
    def inner(self, *args):
        return "deco " + str(function(self, *args))
    return inner


def free(self):
    return "free"


class Base:
    def b(self) -> int:
        return 1

    def n(self):
        return 2

    def call(self):
        return self.b(), self.n()

    @staticmethod
    def s():
        return "base s"

    @classmethod
    def k(cls):
        return "base k"

    @property
    def p(self):
        return "base p"

    def __eq__(self, other):
        return "base"

    def __len__(self):
        return 1

    def __getitem__(self, index):
        return "base"

    def __iter__(self):
        return iter([1])

    def __call__(self):
        return "base"

    def __add__(self, other):
        return "base"

    def __bool__(self):
        return True

    def __enter__(self):
        return "base"

    def __exit__(self, *details):
        return False

    def __hash__(self):
        return 1


class Child(Base):
    @deco
    def b(self):
        return 10
    n = lambda self: [3]


def typed(item: Base):
    x = item.b()
    return x, item.n(), item.call()
'''

_OVERRIDES = '''
import sys


class Below(Child):
    pass


class Again(Child):
    def b(self):
        return "again"


class Free(Base):
    b = free
    n = None
    s = staticmethod(lambda: "free s")
    k = classmethod(lambda cls: "free k " + cls.__name__)
    p = property(lambda self: "free p")


class Conditional(Base):
    if len(sys.argv) > 0:
        def b(self):
            return "conditional"
    if len(sys.argv) > 100:
        def n(self):
            return "never"


class Mixin:
    b = free


class Before(Mixin, Base):
    pass


class After(Base, Mixin):
    pass


class Operators(Base):
    @deco
    def __eq__(self, other):
        return "child"

    @deco
    def __getitem__(self, index):
        return "child"

    @deco
    def __call__(self):
        return "child"

    @deco
    def __add__(self, other):
        return "child"

    @deco
    def __enter__(self):
        return "child"
    __len__ = lambda self: 2
    __iter__ = lambda self: iter([2])
    __bool__ = lambda self: False
    __hash__ = lambda self: 2


def operators(item: Base):
    with item as entered:
        return (item == 1, len(item), item[0], list(item), item(), item + 1, bool(item),
                hash(item), entered)


def here(item: Base):
    return item.b()


text = Child().b()
print(text, text + "t", Child().n(), Child().call(), super(Below, Below()).b())
for cls in (Child, Below, Again, Conditional, Before, After, Base):
    print(cls.__name__, cls().b(), cls().n(), cls().call(), typed(cls()), here(cls()))
print(Below().b(), Below().call(), Again().b(), Again().call(), Before().b(), Before().call())
print(Free().b(), Free.s(), Free().s(), Free.k(), Free().k(), Free().p, here(Free()))
print(Conditional().b(), Conditional().n(), After().b(), After().call())
try:
    Free().call()
except TypeError as error:
    print(error)
child = Operators()
print(child == 1, len(child), child[0], list(child), child(), child + 1, bool(child), hash(child))
print(operators(child))
print(operators(Base()))
'''


def _body(source):
    module = parse_and_lift(source, "probe.py", "probe")
    return [statement for statement in module.body if isinstance(statement, pa.ClassDef)][-1].body


def _names(body):
    names = []
    for statement in body:
        if isinstance(statement, pa.FuncDef):
            names.append("def " + statement.name)
        elif isinstance(statement, pa.Assign):
            names.append(" = ".join(target.ident for target in statement.targets))
    return names


def test_a_replaced_def_is_bound_by_an_assignment():
    second = hidden_definition_name(1, "m")
    assert public_method_name(second) == "m"
    assert _names(_body("class C:\n    def m(self): pass\n    def m(self): pass\n")) == [
        "def " + HIDDEN_METHOD_PREFIX + "m", "m", "def m"]
    # Each decorated function has a hidden name of its own.
    assert _names(_body("class C:\n    @d\n    def m(self): pass\n    @d\n    def m(self): pass\n")) == [
        "def " + HIDDEN_METHOD_PREFIX + "m", "m", "def " + second, "m"]


def test_the_accessors_of_one_property_stay_methods():
    body = _body(
        "class C:\n"
        "    @property\n    def p(self): return 1\n"
        "    @p.setter\n    def p(self, v): pass\n"
        "    @p.deleter\n    def p(self): pass\n"
    )
    assert _names(body) == ["def p"] * 3


def test_a_chained_assignment_evaluates_its_value_once():
    literal = _body("class C:\n    a = b = 1\n")
    assert _names(literal) == ["a = b"]
    called = _body("class C:\n    a = b = f()\n")
    assert _names(called) == ["def " + hidden_definition_name(1000, "run")]


def test_the_last_binding_of_a_class_body_name_counts():
    body = _body(
        "class C:\n"
        "    a = 1\n"
        "    def a(self): pass\n"
        "    def b(self): pass\n"
        "    b = 1\n"
        "    @d\n    def c(self): pass\n"
        "    (e, f) = (1, 2)\n"
        "    if x:\n        g = 1\n"
        "    __h = 1\n"
        "    i: int\n"
    )
    assert sorted(class_attribute_names("C", body)) == ["_C__h", "b", "c", "e", "f", "g"]


def test_an_exported_attribute_overrides_the_methods_of_its_bases():
    def record(name, bases, methods, attributes=()):
        info = {"kind": "class", "class_name": name, "owning_module": "m", "base_names": bases,
                "methods": tuple({"name": method, "kind": "instance"} for method in methods)}
        if attributes:
            info[CLASS_ATTRIBUTE_NAMES] = attributes
        return info

    exports = {"m": {"Base": record("Base", (), ("b", "n")),
                     "Child": record("Child", ("Base",), (), ("b",))}}
    annotate_descendant_class_facts(exports)
    assert exports["m"]["Base"][DESCENDANT_METHODS] == ("b",)
    assert exports["m"]["Child"][DESCENDANT_METHODS] == ()


@pytest.mark.integration
def test_rebound_names_match_cpython(tmp_path, threaded_pcc_runtime_archive):
    _run_both(tmp_path, _write(tmp_path, "same", _REBOUND, ""), threaded_pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_an_attribute_overrides_an_inherited_method(tmp_path, threaded_pcc_runtime_archive, layout):
    names = _write(tmp_path, layout, _OVERRIDES, _BASES, "Base, Child, deco, free, typed")
    _run_both(tmp_path, names, threaded_pcc_runtime_archive, ("functools",))
