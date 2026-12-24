"""A class body whose metaclass receives the namespace.

Every statement of the body, an ``if`` or a loop included, has stored its
names before the metaclass is called, and the class is created once. The
statements use the mapping ``__prepare__`` returned, and what the metaclass
changes in it stays changed.
"""
import os

import pytest

from tests.python.test_unproven_receiver_field_access import _functions, _run_both, _write


PROGRAMS = {
    "compound_statements": r'''
# compound statements before the metaclass's __new__
class Meta(type):
    def __new__(mcls, name, bases, ns):
        print("new", name, sorted(k for k in ns if not k.startswith("__")))
        cls = type.__new__(mcls, name, bases, dict(ns))
        print("made", name, hasattr(cls, "a"), hasattr(cls, "c"))
        return cls

class Base(metaclass=Meta):
    def __init_subclass__(cls):
        super().__init_subclass__()
        print("init_subclass", cls.__name__, getattr(cls, "c", None))

FLAG = True

class Kid(Base, metaclass=Meta):
    a = 1
    if FLAG:
        c = a + 1
        def f(self):
            return self.c
    else:
        d = 4
    for i in range(3):
        last = i
    x = y = [1]
    p, q = 3, 4
    r = [p, q]
    r[0] = 9
    s, (t, u) = c, (a, 5)
    c += 10
    del p

print(Kid.a, Kid.c, Kid().f(), Kid.i, Kid.last, Kid.x is Kid.y, Kid.q, Kid.r, Kid.s, Kid.t, Kid.u)
print(hasattr(Kid, "p"), hasattr(Kid, "d"))
print(sorted(k for k in vars(Kid) if not k.startswith("__")))
''',
    "changed_namespace": r'''
# the metaclass changes the namespace; the statement must not undo it
class Meta(type):
    def __new__(mcls, name, bases, ns):
        ns = dict(ns)
        ns["a"] = "changed"
        ns.pop("b", None)
        ns["f"] = lambda self: "wrapped"
        ns.pop("g", None)
        ns.pop("s", None)
        ns.pop("pr", None)
        ns["extra"] = 7
        return super().__new__(mcls, name, bases, ns)

class K(metaclass=Meta):
    a = 1
    b = 2
    def f(self):
        return "plain"
    def g(self):
        return "g"
    @staticmethod
    def s():
        return "s"
    @classmethod
    def c(cls):
        return cls.__name__
    @property
    def pr(self):
        return "pr"
    @property
    def q(self):
        return "q"

k = K()
print(K.a, hasattr(K, "b"), k.f(), hasattr(K, "g"), hasattr(K, "s"), hasattr(K, "pr"), K.extra, K.c(), k.q)
print(sorted(x for x in vars(K) if not x.startswith("__")))
''',
    "header_keywords": r'''
# class-header keywords reach __prepare__ and __new__ with the whole body
def say(x):
    print("body", x)
    return x

class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases, **kw):
        print("prepare", name, kw)
        return {"from_prepare": 1}
    def __new__(mcls, name, bases, ns, **kw):
        print("new", name, kw, sorted(k for k in ns if not k.startswith("__")))
        cls = super().__new__(mcls, name, bases, ns)
        cls.flag = kw.get("flag")
        return cls
    def __init__(cls, name, bases, ns, **kw):
        print("init", name, kw)
        super().__init__(name, bases, ns)

class K(metaclass=Meta, flag=say(1)):
    a = say(2)
    if a:
        b = 3
    def f(self):
        return self.flag

print(K.a, K.b, K().f(), K.from_prepare)
''',
    "rebound_methods": r'''
class A:
    def f(self):
        return 1

    def f(self):
        return 2


print(A().f())


class B:
    def f(self):
        return 1

    g = f

    def f(self, x=3):
        return x


print(B().f(), B().g())


class Seen(dict):
    def __init__(self):
        super().__init__()
        self.log = []

    def __setitem__(self, key, value):
        if not key.startswith("__"):
            self.log.append(key)
        super().__setitem__(key, value)


class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        return Seen()

    def __new__(mcls, name, bases, ns):
        print(name, ns.log)
        return super().__new__(mcls, name, bases, dict(ns))


class C(metaclass=Meta):
    def f(self):
        return 1

    g = f

    def f(self):
        return 2

    f = 5


print(C.f, C().g())
''',
    "mapping_namespace": r'''
class Small:
    # only what a class body needs
    def __init__(self):
        self.log = []
        self.data = {}

    def __getitem__(self, key):
        self.log.append("get " + key)
        return self.data[key]

    def __setitem__(self, key, value):
        self.log.append("set " + key)
        self.data[key] = value

    def __delitem__(self, key):
        self.log.append("del " + key)
        del self.data[key]


class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        return Small()

    def __new__(mcls, name, bases, ns):
        cls = super().__new__(mcls, name, bases, ns.data)
        cls.log = [x for x in ns.log if "__" not in x]
        return cls


G = "global"


class K(metaclass=Meta):
    a = 1
    b = a
    if b:
        c = a + b
        c += 1
        del b
    try:
        del nope
    except NameError as e:
        why = str(e)
    g = G
    rows = [a for _ in range(a)] if False else [x for x in (a, c)]

    def f(self, v=c):
        return v

    if True:
        def h(self, v=c, *, w=a):
            return v, w
    t = [G for _ in range(2)]


for line in K.log:
    print(line)
print(K.why, K.g, K.rows, K().f(), K().h(), K.t)


class Count(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        return {"len": lambda x: "mapped", "G": "mapped G"}

    def __new__(mcls, name, bases, ns):
        return super().__new__(mcls, name, bases, dict(ns))


class L(metaclass=Count):
    n = len([1])
    g = G
    if True:
        m = len([2])
        h = G
        k = [G for _ in range(1)]
    for G in ("bound",):
        pass
    i = G


print(L.n, L.g, L.m, L.h, L.k, L.i, G, len([1]))
''',
    "declarations_and_scopes": r'''
class Meta(type):
    def __new__(mcls, name, bases, ns):
        cls = super().__new__(mcls, name, bases, ns)
        cls.keys = sorted(k for k in ns if not k.startswith("__"))
        return cls


count = 0


class A(metaclass=Meta):
    global count
    count = 5
    if count == 5:
        count += 1
        x = count


print(A.keys, count, A.x)


def outer():
    total = 1
    label = "outer"

    class B(metaclass=Meta):
        nonlocal total
        total = 10
        if total:
            total += 1
            y = total
        tag = label + " inner"
        if True:
            both = tag

        def get(self):
            return total, label
    return B, total, label


b, total, label = outer()
print(b.keys, total, label, b.y, b.tag, b.both, b().get())


class W(metaclass=Meta):
    p = (q := 3)
    r = [s := 4, s + 1]
    x: int = 1
    y: int
    if q:
        z: int = 9
    while True:
        u = 1
        break
    else:
        never = 1
    with open("/dev/null") as fh:
        pass
    assert q == 3
    f = lambda self, n=q: n
    print("in body", p, q)


print(W.keys, W.p, W.q, W.r, W.z, W().f())


class Q(metaclass=Meta):
    @property
    def a(self):
        return self._a

    @a.setter
    def a(self, v):
        self._a = v

    @a.deleter
    def a(self):
        del self._a
        print("gone")

    b = a
    if True:
        @property
        def c(self):
            return "c"

        @staticmethod
        def s(x):
            return x

        @classmethod
        def k(cls):
            return cls.__name__


q = Q()
q.a = 4
print(q.a, q.b, q.c, q.s(1), q.k(), Q.keys)
del q.a
print(hasattr(q, "a"))
''',
    "abstract_methods": r'''
from abc import ABCMeta, abstractmethod
import abc


class Reg(ABCMeta):
    def __new__(mcls, name, bases, ns, **kw):
        cls = super().__new__(mcls, name, bases, ns)
        cls.tag = name.lower()
        return cls


class Deeper(Reg):
    pass


class Shape(metaclass=Deeper):
    @property
    @abstractmethod
    def area(self):
        ...

    if True:
        @abstractmethod
        def name(self):
            ...

    @staticmethod
    @abstractmethod
    def make():
        ...


print(sorted(Shape.__abstractmethods__), Shape.tag, type(Shape).__name__)


class Sq(Shape):
    area = 4

    if True:
        def name(self):
            return "sq"

    @staticmethod
    def make():
        return Sq()


print(Sq.make().name(), Sq.tag, isinstance(Sq(), Shape), sorted(Sq.__abstractmethods__))
print(isinstance(3, Shape), issubclass(Sq, Shape))


class Std(abc.ABCMeta):
    def __new__(mcls, name, bases, ns):
        return abc.ABCMeta.__new__(mcls, name, bases, ns)


class T(metaclass=Std):
    if True:
        x = 1


print(T.x)
''',
    "spread_header": r'''
from dataclasses import dataclass


class Meta(type):
    def __new__(mcls, name, bases, ns, **kw):
        print("new", name, [b.__name__ for b in bases], sorted(kw.items()))
        cls = super().__new__(mcls, name, bases, ns)
        return cls

    def __init__(cls, name, bases, ns, **kw):
        super().__init__(name, bases, ns)


opts = {"metaclass": Meta, "one": 1}


class A(**opts, two=2):
    if True:
        x = 1


print(type(A).__name__, A.x, opts["metaclass"] is Meta)


class D(dict, metaclass=Meta):
    if True:
        kind = "dict"

    def put(self, v):
        self["k"] = v
        return len(self)


d = D(a=1)
print(d.put(3), d["k"], d["a"], D.kind, isinstance(d, dict))


class Err(ValueError, metaclass=Meta):
    if True:
        code = 7


try:
    raise Err("bad")
except ValueError as e:
    print(type(e).__name__, e, e.code)


class Hooks(metaclass=Meta):
    seen = []

    def __init_subclass__(cls, **kw):
        cls.seen.append(cls.__name__)

    def __class_getitem__(cls, key):
        return cls.__name__, key


class Sub(Hooks):
    if True:
        def f(self, a=1, *b, c=2, **k):
            return a, b, c, k


print(Hooks.seen, Hooks[3], Sub[4], Sub().f(5, 6, c=7, d=8))


@dataclass
class P(metaclass=Meta):
    """point"""
    x: int
    y: int = 3


@dataclass
class Q(P):
    z: int = 4


print(P.__doc__, P(1), Q(1, 2), P(1) == P(1, 3), Q(5).z)


class Outer(metaclass=Meta):
    n = 1

    class Inner(metaclass=Meta):
        n = 2
        if True:
            m = n + 1

    if Inner.m == 3:
        got = Inner.n


print(Outer.got, Outer.Inner.m, Outer.Inner.__qualname__)
''',
    "frozen_dataclass": r'''
from dataclasses import dataclass, field


class Meta(type):
    def __init__(cls, name, bases, ns):
        super().__init__(name, bases, ns)
        cls.seen = True


@dataclass(frozen=True)
class E(metaclass=Meta):
    x: int
    y: int = 5
    z: list = field(default_factory=list)


e = E(3)
print(e, E.seen)
try:
    e.x = 1
except AttributeError as err:
    print(type(err).__name__, err)
''',
    "errors_and_function_metaclass": r'''
def attempt(tag, f):
    try:
        print(tag, f())
    except BaseException as e:
        print(tag, type(e).__name__, e, type(e.__context__).__name__)


class M1(type):
    def __new__(mcls, name, bases, ns):
        return super().__new__(mcls, name, bases, ns)


class M2(type):
    def __new__(mcls, name, bases, ns):
        return super().__new__(mcls, name, bases, ns)


class A(metaclass=M1):
    pass


def conflict():
    class C(A, metaclass=M2):
        if True:
            x = 1
    return C


attempt("conflict", conflict)


class NoMap(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        return 5


def nomap():
    class C(metaclass=NoMap):
        x = 1
    return C


attempt("nomap", nomap)


class Drops(type):
    def __new__(mcls, name, bases, ns):
        ns = {k: v for k, v in ns.items() if k != "__classcell__"}
        return super().__new__(mcls, name, bases, ns)


def drops():
    class C(metaclass=Drops):
        def f(self):
            return __class__
    return C


attempt("drops", drops)


class Raises(type):
    def __new__(mcls, name, bases, ns):
        raise KeyError(name)


def raises():
    class C(metaclass=Raises):
        if True:
            x = 1
    return C


attempt("raises", raises)


class InitRaises(type):
    def __new__(mcls, name, bases, ns):
        return super().__new__(mcls, name, bases, ns)

    def __init__(cls, name, bases, ns):
        raise ValueError("init " + name)


def initraises():
    class C(metaclass=InitRaises):
        x = 1
    return C


attempt("initraises", initraises)


def badslots():
    class C(metaclass=M1):
        __slots__ = ("a", 3)
    return C


attempt("badslots", badslots)


def body(n):
    class C(metaclass=M1):
        a = 1
        if n == 0:
            b = 1 // n
        elif n == 1:
            b = undefined
        elif n == 2:
            del missing
        else:
            b = "ok"
    return C.b


for i in range(4):
    attempt("body" + str(i), lambda: body(i))


def handled():
    class C(metaclass=M1):
        try:
            raise KeyError("k")
        except KeyError:
            del nothing
    return C


attempt("handled", handled)


def callable_meta(name, bases, ns, **kw):
    return name, bases, sorted(k for k in ns if not k.startswith("__")), kw


class F(metaclass=callable_meta, tag=1):
    if True:
        q = 1

    def m(self):
        pass


print(F)
''',
}


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_metaclass_sees_the_whole_class_body(tmp_path, threaded_pcc_runtime_archive, name):
    _run_both(tmp_path, _write(tmp_path, "same", PROGRAMS[name].replace("/dev/null", os.devnull), ""), threaded_pcc_runtime_archive)


def test_metaclass_is_called_once_after_the_body(tmp_path):
    program = '''
class Meta(type):
    def __new__(mcls, name, bases, ns):
        return super().__new__(mcls, name, bases, ns)


def make(flag):
    class Made(metaclass=Meta):
        if flag:
            a = 1
        b = 2
    return Made
'''
    body = _functions(tmp_path, _write(tmp_path, "same", program, ""))["user_main_make"]
    assert body.count("@py_metaclass_prepare(") == 1
    assert body.count("@py_metaclass_call(") == 1
    call = body.index("@py_metaclass_call(")
    assert "@py_obj_setitem(" in body[:call]
    assert "@py_class_new" not in body
