"""Class bases that only running the class statement knows, compared with CPython.

A base is any expression. One whose value is no class stands for the classes
its ``__mro_entries__`` returns (Language Reference 3.3.3.1), and the class
keeps what the header wrote as ``__orig_bases__``.
"""

from __future__ import annotations

import pytest

from tests.python.test_class_body_name_lookup import _run_both, _write

PROGRAMS = {
    "parameters": r'''
def f(flag, kind):
    class X(kind if flag else tuple):
        pass
    return X


def g(kind):
    class X(kind):
        pass
    return X


def h(table):
    class X(table["base"]):
        def get(self):
            return super().get("a")
    return X


print(f(True, dict).__mro__[1].__name__, f(False, dict).__mro__[1].__name__)
print(g(dict).__mro__[1].__name__, h({"base": dict}).__mro__[1].__name__, h({"base": dict})(a=1).get())
''',
    "class_attributes": r'''
class Holder:
    base = dict
    class Inner:
        base = tuple
        def hi(self):
            return "hi"
class E(Holder.base):
    pass
class F(Holder.Inner.base):
    pass
class G(Holder.Inner):
    pass
print([X.__mro__[1].__name__ for X in (E, F, G)], G().hi())
''',
    "expressions": r'''
table = {"base": dict}
flag = True
class A(table["base"]):
    pass
class B(dict if flag else tuple):
    pass
class D(flag and dict):
    pass


def make():
    return list


class E(make()[int]):
    pass


print([X.__mro__[1].__name__ for X in (A, B, D, E)], E.__orig_bases__)
''',
    "local_attributes": r'''
import types


class Holder:
    base = dict

    def make(self):
        class Mine(self.base):
            pass
        return Mine


def f(space, items):
    class X(space.base):
        pass

    class Y(items[0]):
        pass

    class Z(X, *items):
        pass
    return X, Y, Z


class P:
    pass


print(Holder().make().__mro__[1].__name__)
X, Y, Z = f(types.SimpleNamespace(base=dict), [P])
print([c.__name__ for c in X.__mro__], [c.__name__ for c in Y.__mro__], [c.__name__ for c in Z.__mro__])
''',
    "entries": r'''
# bases that only running the class statement knows
import types
from typing import Generic, TypeVar

T = TypeVar("T")
calls = []


def note(value):
    calls.append(getattr(value, "__name__", "?"))
    return value


class Box(Generic[T]):
    kind = "box"


class Entries:
    def __init__(self, *classes):
        self.classes = classes

    def __mro_entries__(self, bases):
        calls.append(len(bases))
        return self.classes


Alias = Box[int]
table = {"box": Box[str], "none": Entries(), "two": Entries(dict, Box)}


class A(Alias):
    pass


class B(table["box"]):
    pass


class C(table["none"]):
    pass


class D(note(int), table["none"]):
    pass


class E(Generic[T], note(dict)):
    pass


class F(*[Box], Generic[T]):
    pass


class G(*(Box, dict)):
    x = 1


class H(table["two"]):
    __slots__ = ("one",)


def names(cls):
    return cls.__name__, [c.__name__ for c in cls.__bases__]


for cls in (A, B, C, D, E, F, G, H):
    print(names(cls), "__orig_bases__" in cls.__dict__)
print(A.__orig_bases__ == (Box[int],), E.__orig_bases__[0] == Generic[T], len(F.__orig_bases__))
print(calls)
print(A().kind, H().kind, D(5) + 1, G(a=1)["a"])


class Bad:
    def __mro_entries__(self, bases):
        return [dict]


class Broken:
    def __mro_entries__(self, bases):
        raise KeyError("no entries")


for value in (Bad(), Broken(), 5, None, "text"):
    try:
        class X(value):
            pass
    except (TypeError, KeyError) as error:
        print(type(error).__name__, error if isinstance(value, (Bad, Broken)) else "")
    try:
        class X(*[value]):
            pass
    except (TypeError, KeyError) as error:
        print(type(error).__name__, error if isinstance(value, (Bad, Broken)) else "")


def local(space, items):
    import enum
    import collections

    class P(space.base):
        def own(self):
            return super().__len__()

    class Q(P if items else dict, *items):
        pass

    class R(P[int] if hasattr(P, "missing") else P):
        pass

    class S(collections.OrderedDict):
        pass

    class Color(enum.Enum):
        RED = 1

    class V(enum.IntEnum):
        ONE = 1
    return P, Q, R, S, Color, V


P, Q, R, S, Color, V = local(types.SimpleNamespace(base=dict), [Box])
print([names(c) for c in (P, Q, R, S, Color, V)], P(a=1).own(), Q(b=2).own(), Color.RED.value, V.ONE + 1)
''',
}

HELPER = r'''
class Holder:
    class Inner:
        def __init__(self):
            self.n = 3

        def hi(self):
            return self.n
    kinds = {"d": dict}

    @staticmethod
    def make():
        return Holder.Inner


Colors = 1


class Sub(Holder.Inner):
    def more(self):
        return self.n + 1


class Table({"d": dict}["d"]):
    def size(self):
        return len(self)
'''

IMPORTED = r'''
import helper
from helper import Holder, Colors


class A(Holder.Inner):
    pass


class B(helper.Holder.Inner):
    pass


class C(helper.Holder.kinds["d"]):
    pass


class D(Holder.make()):
    pass


print([[b.__name__ for b in c.__mro__] for c in (A, B, C, D)], A().hi(), B().n, C(a=1), D().hi())
'''

INHERITED = r'''
from helper import Sub, Table


class Last(Sub):
    def __init__(self):
        super().__init__()
        self.m = 9


x = Last()
print(x.n, x.m, x.more(), Table(q=1).size())
'''


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_computed_bases_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    _run_both(tmp_path, _write(tmp_path, "same", PROGRAMS[name], ""), threaded_pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("program", (IMPORTED, INHERITED), ids=("imported", "inherited"))
def test_bases_of_another_module_match_cpython(tmp_path, threaded_pcc_runtime_archive, program):
    _run_both(tmp_path, _write(tmp_path, "helper", program, HELPER), threaded_pcc_runtime_archive)
