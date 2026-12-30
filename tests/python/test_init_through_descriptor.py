"""A class whose ``__init__`` is not a plain function binds it as any attribute.

A descriptor, a staticmethod, a partialmethod or a callable instance takes
part in construction, also for a metaclass, and a class statement without
bases hands its metaclass none.
"""

import os
import subprocess
import sys


PROGRAM = r'''
import functools


class Callable:
    def __init__(self, tag):
        self.tag = tag

    def __call__(self, *args, **kwargs):
        print(self.tag, len(args), args[-1:], kwargs)


class Binds:
    def __init__(self, tag):
        self.tag = tag

    def __get__(self, instance, owner):
        def call(*args, **kwargs):
            instance.tag = (self.tag, args, kwargs, type(instance) is owner)
        return call


class Returns(Binds):
    def __get__(self, instance, owner):
        return lambda *args: 5


class Plain:
    __init__ = Callable("plain")


class Bound:
    __init__ = Binds("bound")


class Base:
    def setup(self, *args, **kwargs):
        self.args = args, kwargs
    __init__ = functools.partialmethod(setup, "first", key=1)


class Child(Base):
    pass


class Static:
    @staticmethod
    def __init__(*args):
        print("static", args)


class Of:
    @classmethod
    def __init__(cls, *args):
        print("class", cls.__name__, args)


def show(cls, *args, **kwargs):
    try:
        made = cls(*args, **kwargs)
        print(cls.__name__, sorted(vars(made).items()))
    except Exception as error:
        print(cls.__name__, type(error).__name__, error)


for cls in (Plain, Bound, Base, Child, Static, Of):
    show(cls)
    show(cls, 1, 2)
    if cls not in (Static, Of):
        show(cls, 1, k=2)
Plain(3)
print(Bound(3).tag, Child(3).args)
Static(4)
Of(5)
Made = type("Made", (), {"__init__": Binds("made"), "__call__": Callable("called")})
show(Made, 7)
Made(8)(9)
Wrong = type("Wrong", (), {"__init__": Returns("wrong")})
show(Wrong, 7)
Late = type("Late", (), {})
Late.__init__ = Binds("late")
show(Late, 7)
NoInit = type("NoInit", (), {"__init__": None})
show(NoInit)
show(NoInit, 1)
meta = type("Meta", (type,), {"__init__": Callable("meta")})
print(meta("x", (), {}).__name__)
class New:
    __new__ = Callable("new")
print(New(1))
class Partial:
    __new__ = functools.partial(object.__new__)
print(type(Partial()).__name__)
class Named(dict):
    __init__ = Binds("dict")
print(Named(a=1).tag, Named(a=1))
class Failed(Exception):
    __init__ = Binds("exc")
print(Failed(1, 2).tag, Failed(1, 2).args)


class Number(int):
    __init__ = Binds("int")


class Items(list):
    __init__ = Binds("list")


class Pair(tuple):
    __init__ = Binds("tuple")


class Text(str):
    __init__ = Binds("str")


print(Number(5).tag, Number(5), Items([1]).tag, Items([1]), Pair([1, 2]).tag, Pair([1, 2]), Text("t").tag, Text("t"))


class Over(Base):
    def __init__(self, value):
        self.value = value


class Under(Over):
    __init__ = Binds("under")


print(vars(Over(1)), vars(Under(1)), vars(Child(1)))
Over.__init__ = Binds("later")
print(vars(Over(1)), vars(Under(1)))
del Over.__init__
print(vars(Over(1)), vars(Under(1)))


class Meta(type):
    __init__ = Binds("statement")


class Made(metaclass=Meta):
    x = 1


tag, args, kwargs, exact = Made.tag
print(tag, args[:2], args[2]["x"], kwargs, exact)


class Shows(type):
    def __init__(cls, name, bases, namespace, **kwargs):
        print(name, bases, kwargs, "x" in namespace)
        super().__init__(name, bases, namespace)


class First(metaclass=Shows):
    x = 1


class Second(object, metaclass=Shows):
    pass


class Third(First):
    pass
'''


def test_init_binds_like_any_attribute(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "program.py", tmp_path / "program.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, "")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60,
                                env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, ""), values
        assert native.stdout.splitlines() == expected.stdout.splitlines(), values
