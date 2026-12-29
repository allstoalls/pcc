"""Classes defined in a class body, compared with CPython.

A nested class statement runs where it stands: in a compound statement, after
the statements before it, with the names of the outer class in its header.
Only a class whose early creation cannot show is still declared with the
module's own classes; the test below names that choice.
"""

from __future__ import annotations

import pytest

from pcc.frontends.python.class_body_statements import run_call_parts
from pcc.frontends.python.py_ast import ClassDef
from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.cpython_comparison import run_both

PROGRAMS = {
    "sibling_headers": r'''
# header reads of names the outer class body binds
class Outer:
    base = dict
    class A:
        tag = 'A'
    class B(A):
        pass
    class C(base):
        pass
    kinds = [A, B]


print(Outer.B.__mro__[1] is Outer.A, Outer.B.tag, Outer.C.__mro__[1] is dict)
print(Outer.B.__qualname__, Outer.C.__name__, Outer.C.__module__)
print([k.__name__ for k in Outer.kinds])
''',
    "source_order": r'''
# order of the nested class body against the outer body
log = []


class Outer:
    log.append('before')

    class Inner:
        log.append('inner')

    log.append('after')


print(log)
''',
    "conditional": r'''
import sys


class Outer:
    if sys.version_info >= (3, 0):
        class Inner:
            """doc"""
            kind = 'new'

            def where(self):
                return type(self).__qualname__, self.kind

            def make(self):
                return Outer.Inner()
    else:
        class Inner:
            kind = 'old'
    try:
        class Bad(missing_base):
            pass
    except NameError as error:
        message = str(error)
        class Bad(Exception):
            code = 7
    found = Inner


print(Outer.Inner.__name__, Outer.Inner.__qualname__, Outer.Inner.__doc__)
print(Outer.Inner().where(), type(Outer.Inner().make()) is Outer.Inner)
print(Outer.found is Outer.Inner, Outer.message)
try:
    raise Outer.Bad('x')
except Outer.Bad as error:
    print(error.code, error, type(error).__qualname__)
print(sorted(n for n in vars(Outer) if not n.startswith('__')))
''',
    "loop_and_decorators": r'''
# a class per iteration, decorators, private names, inherited from an earlier one
def tag(cls):
    cls.tagged = cls.__name__
    return cls


class Outer:
    made = []
    for number in range(3):
        @tag
        class Step:
            value = 10

            def get(self):
                return self.value

            @property
            def twice(self):
                return self.value * 2

            @classmethod
            def name(cls):
                return cls.__name__
        Step.value = number
        made.append(Step)
    if made:
        class __Hidden(Step):
            pass

        class Last(__Hidden, metaclass=type):
            def get(self):
                return super().get() + 100
        last = Last


print([c().get() for c in Outer.made], len(set(map(id, Outer.made))))
print([c.tagged for c in Outer.made], Outer.made[1]().twice, Outer.made[2].name())
print(Outer.last().get(), Outer.last.__qualname__, Outer._Outer__Hidden.__name__, Outer._Outer__Hidden.__qualname__)
''',
    "metaclass_and_function": r'''
# in a function, in another nested class, and under a metaclass
class Meta(type):
    def __new__(mcls, name, bases, ns):
        cls = super().__new__(mcls, name, bases, ns)
        cls.seen = sorted(k for k in ns if not k.startswith('__'))
        return cls


def build(flag, word):
    class Local(metaclass=Meta):
        if flag:
            class Inner:
                text = word

                def read(self):
                    return word + self.text
        other = 1

        class Deep:
            if flag:
                class Leaf:
                    depth = 2
    return Local


a = build(True, 'hi')
b = build(False, 'no')
print(a.seen, b.seen)
print(a.Inner().read(), a.Inner.__qualname__, a.Deep.Leaf.depth, a.Deep.Leaf.__qualname__, hasattr(b, 'Inner'))
''',
    "in_function_class": r'''
def build(word):
    class Local:
        before = word

        class Inner:
            text = word

            def read(self):
                return word + self.text

        class Next(Inner):
            pass
        after = Inner
    return Local


a = build('hi')
print(a.Inner().read(), a.Next().read(), a.after is a.Inner, a.Inner.__qualname__)
''',
    "dataclass_and_enum": r'''
import enum
from dataclasses import dataclass, field

FULL = True


class Outer:
    limit = max(3, 4)
    if FULL:
        @dataclass
        class Point:
            x: int
            y: int = 2
            tags: list = field(default_factory=list)

        class Color(enum.Enum):
            RED = 1
            BLUE = enum.auto()

        class Failure(ValueError):
            def __str__(self):
                return 'failed ' + self.args[0]

    class After(enum.IntEnum):
        LOW = len('ab')
        HIGH = LOW + 1


print(Outer.Point(1), Outer.Point(1) == Outer.Point(1, 2), Outer.Point(5, 6).tags)
print(Outer.Color.RED, Outer.Color.BLUE.value, Outer.Color(2), [c.name for c in Outer.Color])
try:
    raise Outer.Failure('here')
except ValueError as error:
    print(error, type(error).__qualname__)
print(Outer.After.HIGH + 0, Outer.After.HIGH > Outer.After.LOW, Outer.limit)
''',
    # The body of a class with an inherited metaclass runs over the mapping of
    # its __prepare__, so each builtin it calls must be found as a value.
    "builtins_in_enum_bodies": r'''
import enum


class Sizes(enum.IntEnum):
    LOW = len('ab')
    HIGH = max(LOW, 7)


class Words(enum.Enum):
    LEFT = str(5)
    RIGHT = abs(-2)


class Later(Words.__class__.__mro__[-1]):
    pass


print([(item.name, item.value) for kind in (Sizes, Words) for item in kind], Sizes.HIGH + 1, Later.__name__)
''',
    "global_and_rebound": r'''
# headers with assignment expressions, global names, and a name bound twice
events = []


def note(value):
    events.append(value)
    return value


class Base:
    def __init_subclass__(cls, **kwargs):
        events.append('sub ' + cls.__name__)


class A:
    origin = 'module'


class Outer:
    global Shared
    first = note('first')

    class Inner((picked := Base)):
        pass
    second = note('second')

    class Shared:
        kind = 'global'

    class A:
        origin = 'nested'

    class FromNested(A):
        pass
    A = note(A)

    class FromRebound(A):
        note('body')
    del Inner

    class Inner:
        again = True


print(events[0], events[1], events[2], events[4], len(events))
print(Outer.picked is Base, Shared.kind, Shared.__qualname__, hasattr(Outer, 'Shared'))
print(Outer.FromNested.origin, Outer.FromRebound.origin, A.origin, Outer.Inner.again)
''',
    "declared_names": r'''
def f():
    global K, g

    class K:
        def m(self):
            return K

    def g():
        return 1
    return K


made = f()
print(made is K, K.__qualname__, K.m.__qualname__, g.__qualname__, K().m() is K)


kind = tuple


def choose(kind, own):
    class C:
        if own:
            kind = dict

        class D(kind):
            pass
    return C.D.__mro__[1]


# The class binds kind, so its scope skips the parameter.
print(choose(list, True).__name__, choose(list, False).__name__)


def outer():
    count = 0

    class C:
        nonlocal count
        count = 5

        class count:
            pass
    return count.__name__, count.__qualname__, hasattr(C, 'count')


print(outer())
''',
}


@pytest.mark.parametrize("before,nested,early", (
    ("x = 1", "class Inner:\n        y = 2", True),
    ("x = f()", "class Inner(Exception):\n        def m(self): return f()", True),
    ("x = f()", "class Inner:\n        y = f()", False),
    ("x = f()", "class Inner(Unknown):\n        pass", False),
    ("x = 1", "class Inner(Unknown):\n        y = f()", True),
    ("class Base: pass", "class Inner(Base):\n        pass", True),
    ("Base = dict", "class Inner(Base):\n        pass", False),
))
def test_a_nested_class_is_made_early_only_when_that_cannot_show(before, nested, early):
    source = "class Outer:\n    " + before + "\n    " + nested + "\n"
    outer = parse_and_lift(source, "main.py", "main").body[0]
    assert any(isinstance(item, ClassDef) and item.name == "Inner" for item in outer.body) == early
    runs = [parts for parts in map(run_call_parts, outer.body) if parts is not None]
    assert [names for _function, names, _hidden in runs] == ([] if early else [("Inner",)])


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_nested_classes_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAMS[name])
