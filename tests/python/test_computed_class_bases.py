"""Class bases that only running the class statement knows, compared with CPython.

A base is any expression. One whose value is no class stands for the classes
its ``__mro_entries__`` returns (Language Reference 3.3.3.1), and the class
keeps what the header wrote as ``__orig_bases__``.
"""

from __future__ import annotations

import pytest

from tests.python.cpython_comparison import run_both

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
    "containers": r'''
def show(label, f):
    try:
        print(label, f())
    except Exception as e:
        print(label, type(e).__name__, e)


def h(base):
    class X(base):
        def get(self):
            return super().get("a")

        def n(self):
            return len(self), super().__len__(), list(super().keys())
    return X


def st(base):
    class X(base):
        def n(self):
            return len(self), 1 in self
    return X


class D(dict):
    pass


class Y(dict):
    def get(self):
        return super().get("a")


show("Y", lambda: Y(a=1).get())
show("dict", lambda: h(dict)(a=1).get())
show("dict n", lambda: h(dict)(a=1).n())
show("D", lambda: h(D)(a=1).get())
show("D n", lambda: h(D)(a=1).n())


show("set", lambda: (st(set)([1, 2]).n(), st(set)([3])))


def failed(base):
    class X(base):
        pass
    return X


show("args", lambda: (failed(ValueError)(1, 2).args, failed(KeyError)("k")))


def t(base):
    class X(base):
        def first(self):
            return super().__getitem__(0), len(self), super().index(2)
    return X


show("tuple", lambda: t(tuple)((1, 2)).first())
show("list", lambda: t(list)([1, 2]).first())
show("bytes", lambda: t(bytes)(b"\x01\x02").first())


def s(base):
    class X(base):
        def up(self):
            return super().upper(), len(self), self + "x"
    return X


show("str", lambda: s(str)("ab").up())


def i(base):
    class X(base):
        def plus(self):
            return super().__add__(1), self * 2
    return X


show("int", lambda: i(int)(4).plus())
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
    "class_getitem": r'''
from typing import Generic, TypeVar

T = TypeVar("T")


class Custom:
    made = []

    def __class_getitem__(cls, item):
        cls.made.append(item)
        return type(f"{cls.__name__}_{item.__name__}", (cls,), {"item": item})


class Alias:
    def __class_getitem__(cls, item):
        return cls


class X(Custom[int]):
    def kind(self):
        return self.item


class Y(Alias[int, str]):
    pass


class Box(Generic[T]):
    pass


class IntBox(Box[int]):
    pass


print(X.__mro__, X().kind(), Custom.made, X.__bases__)
print(Y.__mro__)
print(IntBox.__mro__[1] is Box, IntBox.__orig_bases__ if hasattr(IntBox, "__orig_bases__") else None)


def local(n):
    class Z(Custom[str]):
        value = n
    return Z


print(local(3).item, local(4).value, Custom.made)


class Child(Custom):
    pass


class W(Child[float]):
    pass


print(W.__mro__)
''',
}

UNBOUND = r'''
try:
    class Bad(missing_base):
        pass
except NameError as error:
    print("module", error)


def f():
    try:
        class Bad(missing_base):
            pass
    except NameError as error:
        print("function", error)


f()


class Outer:
    try:
        class Bad(missing_base):
            pass
    except NameError as error:
        print("body", error)


class Second:
    if True:
        try:
            class Bad(int, missing_other):
                pass
        except NameError as error:
            print("body", error)


try:
    from helper import *
except ImportError:
    pass


class A(Base):
    pass


print(A.kind, A.__mro__[1].__name__)


def install():
    global Late

    class Late:
        kind = "late"


install()


class B(Late):
    pass


print(B.kind)
if (Named := type("Named", (), {"kind": "walrus"})):
    class C(Named):
        pass
print(C.kind)
globals()["Dynamic"] = type("Dynamic", (), {"kind": "dynamic"})


class D(Dynamic):
    pass


print(D.kind, D.__mro__[1].__name__)
try:
    class E(missing.Base):
        pass
except NameError as error:
    print(error)
'''

UNBOUND_HELPER = r'''
class Base:
    kind = "star"


value = 3
'''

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

HOOKED_HELPER = r'''
class Custom:
    made = []

    def __class_getitem__(cls, item):
        cls.made.append(item)
        return type(f"{cls.__name__}_{item.__name__}", (cls,), {"item": item})


class Child(Custom):
    pass
'''

HOOKED = r'''
import helper
from helper import Custom, Child


class X(Custom[int]):
    pass


class W(Child[float]):
    pass


class Q(helper.Child[str]):
    pass


print(X.__mro__)
print(W.__mro__)
print(Q.__mro__, Custom.made)
'''

GENERIC_HELPER = r'''
from typing import Generic, TypeVar
T = TypeVar("T")


class Box(Generic[T]):
    def __init__(self, v, w=2):
        self.v = v
        self.w = w

    def total(self):
        return self.v + self.w


class IntBox(Box[int]):
    extra = 1

    def more(self):
        self.z = 9
        return self.total() + self.z
'''

GENERIC = r'''
from helper import IntBox


class Sub(IntBox):
    def __init__(self, v):
        super().__init__(v, 5)
        self.own = v * 2

    def all(self):
        return self.v, self.w, self.own, self.more(), self.z


b = IntBox(3)
print(b.v, b.w, b.total(), b.more(), b.z)
s = Sub(4)
print(s.all(), s.v, sorted(s.__dict__.items()), Sub.__mro__)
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


VALUES = r'''
import helper
import mid
from helper import table, Pair


class A(helper.table["base"]):
    def n(self):
        return len(self)


class B(table["own"]):
    pass


class E(Pair[int]):
    pass


class F(mid.Mid):
    def __init__(self):
        super().__init__({"x": 1})
        self.more = self.tag + "!"


class G(mid.Tab):
    pass


class H(helper.Kinded):
    pass


print([[b.__name__ for b in c.__mro__] for c in (A, B, E, F, G, H, helper.Direct)])
print(A([1, 2]).n(), B.kinds, E().hi(), F(), F().more, G([3]), H(q=1).size(), helper.Direct.n)
'''

VALUES_HELPER = r'''
class Holder:
    kinds = {"d": dict}


table = {"base": list, "own": Holder}


class Pair:
    def __class_getitem__(cls, item):
        return cls

    def hi(self):
        return "pair"


class Direct(table["own"]):
    n = 3


class Kinded(Holder.kinds["d"]):
    def size(self):
        return len(self)
'''

VALUES_MIDDLE = r'''
import helper


class Mid(helper.Holder.kinds["d"]):
    def __init__(self, *args):
        super().__init__(*args)
        self.tag = "mid"


class Tab(helper.table["base"]):
    pass
'''


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_computed_bases_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAMS[name])


@pytest.mark.integration
@pytest.mark.parametrize("program", (IMPORTED, INHERITED), ids=("imported", "inherited"))
def test_bases_of_another_module_match_cpython(tmp_path, threaded_pcc_runtime_archive, program):
    run_both(tmp_path, threaded_pcc_runtime_archive, program, helper=HELPER)


@pytest.mark.integration
def test_values_of_another_module_match_cpython(tmp_path, threaded_pcc_runtime_archive):
    run_both(tmp_path, threaded_pcc_runtime_archive, VALUES, helper=VALUES_HELPER, mid=VALUES_MIDDLE)


@pytest.mark.integration
def test_a_base_nothing_binds_raises_as_in_cpython(tmp_path, threaded_pcc_runtime_archive):
    run_both(tmp_path, threaded_pcc_runtime_archive, UNBOUND, helper=UNBOUND_HELPER)


@pytest.mark.integration
@pytest.mark.parametrize("program,helper", ((HOOKED, HOOKED_HELPER), (GENERIC, GENERIC_HELPER)),
                         ids=("own-class-getitem", "generic"))
def test_subscripted_classes_of_another_module_match_cpython(tmp_path, threaded_pcc_runtime_archive, program, helper):
    run_both(tmp_path, threaded_pcc_runtime_archive, program, helper=helper)
