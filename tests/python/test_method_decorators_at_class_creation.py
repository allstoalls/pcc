"""A method's general decorators apply when its class is created.

class_gen lowered only staticmethod, classmethod, the property family and a
few no-op decorators on a method; any other decorator -- @unittest.skip(...),
@support.cpython_only, a functools.wraps wrapper -- stopped compilation with
"Layer 1 does not handle decorator", which kept most CPython Lib/test modules
from compiling. py_lift now splits such a method into its undecorated
function (a class-body temporary) and the assignment m = dec(m), so the
decorators run in source order on the function object at class creation and
every access goes through the bound name. A kind around such a decorator,
@staticmethod over @deco, is applied with it. Compared with CPython; the
split itself is checked on the lifted AST.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.method_decorators import (
    HIDDEN_METHOD_PREFIX,
    native_method_decorator,
    split_general_method_decorators,
)


PROGRAM = r'''
import functools
import unittest

registry = []


def register(func):
    registry.append(func.__name__)
    return func


def wrap(tag):
    def decorator(func):
        @functools.wraps(func)
        def inner(self, *args):
            return (tag, func(self, *args))
        return inner
    return decorator


def constant(func):
    return 42


class Callable:
    def __init__(self, func):
        self.func = func

    def __call__(self, *args):
        return ("called", len(args))


class Base:
    @register
    def plain(self, x):
        return x * 10

    @wrap("outer")
    @wrap("inner")
    def stacked(self, x):
        return x + 1

    @constant
    def answer(self):
        return 0

    @Callable
    def obj(self):
        return 0

    def use(self):
        return self.plain(1), self.stacked(2), self.answer, self.obj(1, 2)


class Child(Base):
    @wrap("child")
    def plain(self, x):
        return ("super", super().plain(x))


class Tests(unittest.TestCase):
    @unittest.skip("not today")
    def test_skipped(self):
        raise AssertionError("never")

    @unittest.skipIf(False, "kept")
    def test_kept(self):
        return "kept ran"


b = Base()
print(registry)
print(b.use())
print(Base.plain(b, 3), getattr(b, "stacked")(4))
print(Base.plain.__name__, hasattr(Base, "__pcc_decorated__plain"))
c = Child()
print(c.plain(5), c.use()[0])
t = Tests("test_skipped")
print(getattr(Tests.test_skipped, "__unittest_skip__", False), getattr(Tests.test_skipped, "__unittest_skip_why__", ""))
try:
    t.test_skipped()
except unittest.SkipTest as error:
    print("SkipTest", error)
print(Tests("test_kept").test_kept())
'''


MIXED = r'''
log = []


def deco(f):
    log.append(getattr(f, "__name__", type(f).__name__))

    def inner(*args):
        return "d", f(*args)

    inner.__name__ = f.__name__
    return inner


def keep(value):
    log.append(type(value).__name__)
    return value


class C:
    def __init__(self):
        self._v = 1

    @staticmethod
    @deco
    def s(v):
        return v * 2

    @classmethod
    @deco
    def c(cls, v):
        return cls.__name__, v

    @property
    @deco
    def p(self):
        return self._v

    @p.setter
    @deco
    def p(self, v):
        self._v = v

    @p.deleter
    def p(self):
        self._v = "gone"

    @keep
    @staticmethod
    def outer(v):
        return v + 1

    @keep
    @property
    def q(self):
        return "q", self._v


class D(C):
    @classmethod
    @deco
    def c(cls, v):
        return "D", super().c(v)


o = C()
print(C.s(4), o.s(5), C.c(1), o.c(2), D.c(3), C.s.__name__, C.c.__name__)
print(o.p, o.outer(1), C.outer(2), o.q)
o.p = 9
print(o.p, o.q)
del o.p
print(o.p)
print(log)
print(type(C.__dict__["s"]).__name__, type(C.__dict__["c"]).__name__, type(C.__dict__["p"]).__name__)
'''


def _class_body(source):
    from pcc.frontends.python.py_lift import parse_and_lift
    module = parse_and_lift(source, "split.py", "split")
    for stmt in module.body:
        if isinstance(stmt, pa.ClassDef):
            return stmt.body
    raise AssertionError("no class")


def test_general_decorators_become_a_class_body_assignment():
    body = _class_body(
        "import functools\n"
        "def deco(f):\n    return f\n"
        "class C:\n"
        "    @deco\n"
        "    @functools.wraps(len)\n"
        "    def m(self):\n        return 1\n"
        "    @staticmethod\n"
        "    def s():\n        return 2\n"
        "    @staticmethod\n"
        "    @deco\n"
        "    def mixed(x):\n        return 3\n"
        "    @abstractmethod\n"
        "    @deco\n"
        "    def required(self):\n        return 4\n"
        "    @deco\n"
        "    def __eq__(self, other):\n        return True\n"
        "    @deco\n"
        "    def __init_subclass__(cls):\n        pass\n"
        "    @deco\n"
        "    def unreceived():\n        return 5\n"
    )
    names = [stmt.name if isinstance(stmt, pa.FuncDef) else type(stmt).__name__ for stmt in body]
    assert names == [HIDDEN_METHOD_PREFIX + "m", "Assign", "s",
                     HIDDEN_METHOD_PREFIX + "mixed", "Assign",
                     HIDDEN_METHOD_PREFIX + "required", "Assign",
                     HIDDEN_METHOD_PREFIX + "__eq__", "Assign", "__init_subclass__",
                     HIDDEN_METHOD_PREFIX + "unreceived", "Assign"]
    hidden, assign = body[0], body[1]
    assert hidden.decorators == ()
    assert [target.ident for target in assign.targets] == ["m"]
    outer = assign.value
    assert isinstance(outer, pa.Call) and outer.func.ident == "deco"
    inner = outer.args[0]
    assert isinstance(inner, pa.Call) and isinstance(inner.func, pa.Call)
    assert inner.args[0].ident == HIDDEN_METHOD_PREFIX + "m"
    # A list mixing a kind with a general decorator applies both, in order.
    mixed = body[4].value
    assert [mixed.func.ident, mixed.args[0].func.ident] == ["staticmethod", "deco"]
    # It has no parameter for a receiver, so the hidden method is static.
    assert [decorator.ident for decorator in body[3].decorators] == ["staticmethod"]
    # An abstract marker among general decorators runs with them: the value
    # reads its own abstractness.
    required = body[6].value
    assert [required.func.ident, required.args[0].func.ident] == ["abstractmethod", "deco"]
    assert body[5].decorators == ()
    # Without a parameter for the receiver the hidden function is a static
    # method, and the decorator gets the function it holds.
    assert [dec.ident for dec in body[10].decorators] == ["staticmethod"]
    argument = body[11].value.args[0]
    assert (argument.name, argument.obj.ident) == ("__func__", HIDDEN_METHOD_PREFIX + "unreceived")
    # A dunder method is split like any other; a kind alone and the implicit
    # class methods, which type.__new__ wraps only when they are functions,
    # keep their decorators.
    assert len(body[2].decorators) == 1
    assert [target.ident for target in body[8].targets] == ["__eq__"]
    assert len(body[9].decorators) == 1


MIXED_PROGRAM = r'''
import contextlib
import functools


def tag(name):
    def decorator(func):
        @functools.wraps(func)
        def inner(*args):
            return (name, func(*args))
        return inner
    return decorator


class Address:
    calls = 0

    def __init__(self, value):
        self.value = value

    @property
    @functools.lru_cache()
    def is_private(self):
        "private?"
        Address.calls += 1
        return self.value > 10

    @property
    @tag("get")
    def level(self):
        return self.value

    @level.setter
    @tag("set")
    def level(self, value):
        self.value = value

    @level.deleter
    def level(self):
        self.value = None

    @property
    def plain(self):
        return self.value

    @plain.setter
    @tag("plain")
    def plain(self, value):
        self.value = value * 2

    @classmethod
    @contextlib.contextmanager
    def opened(cls, value):
        yield cls(value)
        print("closed")

    @staticmethod
    @tag("static")
    def join(a, b):
        return a + b

    @tag("over")
    @staticmethod
    def over(a):
        return a

    @functools.cached_property
    @tag("cached")
    def once(self):
        print("computing")
        return self.value


class Child(Address):
    @property
    @tag("child")
    def level(self):
        return super().level


a = Address(11)
print(a.is_private, a.is_private, Address.calls, Address.is_private.__doc__)
print(a.level)
a.level = 3
print(a.level, a.value)
a.plain = 4
print(a.plain)
del a.level
print(a.value)
with Address.opened(5) as opened:
    print(type(opened).__name__, opened.value)
with Child.opened(6) as opened:
    print(type(opened).__name__, opened.level)
print(Address.join(1, 2), a.join("a", "b"), Address.over(1))
b = Address(9)
print(b.once, b.once, "once" in b.__dict__)
print(type(Address.__dict__["level"]).__name__, type(Address.__dict__["opened"]).__name__,
      type(Address.__dict__["join"]).__name__)
print(sorted(name for name in vars(Address) if "pcc" in name))
'''


@pytest.mark.integration
def test_mixed_method_decorators_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "mixed.py"
    source.write_text(MIXED_PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "mixed"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")


@pytest.mark.parametrize("name,native", (
    ("staticmethod", True), ("classmethod", True), ("property", True),
    ("functools.cached_property", False), ("abc.abstractmethod", True),
    ("functools.lru_cache", False), ("functools.cache", False), ("lru_cache", False),
    ("memory.cache", True), ("value.setter", True), ("np.errstate", True),
    ("unittest.skip", False), ("support.cpython_only", False), ("functools.wraps", False),
    ("register", False),
))
def test_native_method_decorators_match_class_gen(name, native):
    if "." in name:
        owner, attr = name.split(".", 1)
        dec = pa.Attr(None, pa.DynType("dyn"), pa.Name(None, pa.DynType("dyn"), owner), attr)
    else:
        dec = pa.Name(None, pa.DynType("dyn"), name)
    assert native_method_decorator(dec) is native
    assert native_method_decorator(pa.Call(None, pa.DynType("dyn"), dec, ())) is native


@pytest.mark.integration
@pytest.mark.parametrize("program", (PROGRAM, MIXED), ids=("general", "mixed"))
def test_decorated_methods_match_cpython(
    tmp_path, program, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "method_decorators.py"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "method_decorators"
    python_program_compiler(
        str(source), str(binary), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert ran.stdout == expected.stdout


OVERLOADS = r'''
import typing
from typing import overload as variant


class Box:
    def __init__(self, values):
        self._values = list(values)

    @variant
    def __getitem__(self, key: int) -> int:
        ...

    @variant
    def __getitem__(self, key: slice) -> list:
        ...

    def __getitem__(self, key):
        return self._values[key]

    @typing.overload
    def pick(self, key: int) -> int:
        ...

    def pick(self, key):
        return self._values[key] * 10


@variant
def twice(x: int) -> int:
    ...


def twice(x):
    return x + x


box = Box([1, 2, 3])
print(box[1], box[0:2], box.pick(2), twice(4), twice("ab"))
'''


def test_overload_stubs_a_later_def_replaces_are_dropped():
    # protobuf's containers.py overloads __getitem__; class_gen stopped at
    # "does not handle decorator 'overload'" on it. Only the last def of a
    # name is ever bound.
    from pcc.frontends.python.py_lift import parse_and_lift

    module = parse_and_lift(OVERLOADS, "overloads.py", "overloads")
    box = next(stmt for stmt in module.body if isinstance(stmt, pa.ClassDef))
    methods = [(stmt.name, len(stmt.decorators)) for stmt in box.body if isinstance(stmt, pa.FuncDef)]
    assert methods == [("__init__", 0), ("__getitem__", 0), ("pick", 0)]
    functions = [stmt.name for stmt in module.body if isinstance(stmt, pa.FuncDef)]
    assert functions == ["twice"]
    # A stub nothing replaces stays, and overload is applied to it as
    # CPython applies it.
    alone = _class_body("from typing import overload\nclass C:\n    @overload\n    def __len__(self):\n        ...\n")
    assert [(stmt.name, len(stmt.decorators)) for stmt in alone if isinstance(stmt, pa.FuncDef)] == [
        (HIDDEN_METHOD_PREFIX + "__len__", 0)]
    assert [stmt.targets[0].ident for stmt in alone if isinstance(stmt, pa.Assign)] == ["__len__"]


@pytest.mark.integration
def test_overloaded_methods_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "overloads.py"
    source.write_text(OVERLOADS, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "overloads"
    python_program_compiler(
        str(source), str(binary), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert ran.stdout == expected.stdout == "2 [1, 2] 30 8 abab\n"
