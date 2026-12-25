"""Programs of several modules: names and classes that cross a module boundary, against CPython."""
import os
import subprocess
import sys

import pytest


SHADOWED_IMPORT = {
    "main.py": """from shp import user

h = user.Holder()
print(user.move(h, [1]))
print(user.move_plain(h, [1]))
print(user.move_thing(h, [1]))
print(user.move_value(h, [1]))
print(user.parameter(h.transpose, 2), user.loop([h.transpose, len], "ab"), user.nested(h, 3), user.comprehension([len], "abc"))
print(user.use(4))
print(user.local_import(1), user.conditional_import(True, 1), user.conditional_import(False, 1), user.rebound(h, 1))
""",
    "shp/__init__.py": """""",
    "shp/deco.py": """import functools


def dispatch(dispatcher, module=None):
    def decorator(implementation):
        @functools.wraps(implementation)
        def public(*args, **kwargs):
            dispatcher(*args, **kwargs)
            return implementation(*args, **kwargs)
        if module is not None:
            public.__module__ = module
        return public
    return decorator
""",
    "shp/source.py": """import functools

from . import deco

__all__ = ["transpose", "plain", "VALUE", "Thing"]
VALUE = 7


def _dispatcher(a, axes=None):
    return (a,)


dispatch = functools.partial(deco.dispatch, module="shp")


@dispatch(_dispatcher)
def transpose(a, axes=None):
    return ("source.transpose", a, axes)


def plain(a):
    return ("source.plain", a)


class Thing:
    def __init__(self, x):
        self.x = x
""",
    "shp/user.py": """class Holder:
    def transpose(self, order):
        return ("Holder.transpose", order)

    plain = transpose
    Thing = transpose
    VALUE = transpose


def move(a, order):
    try:
        transpose = a.transpose
    except AttributeError:
        transpose = None
    return transpose(order)


def move_plain(a, order):
    plain = a.plain
    return plain(order)


def move_thing(a, order):
    Thing = a.Thing
    return Thing(order)


def move_value(a, order):
    VALUE = a.VALUE
    return VALUE(order)


def parameter(transpose, order):
    return transpose(order)


def loop(functions, order):
    out = []
    for transpose in functions:
        out.append(transpose(order))
    return out


def nested(a, order):
    transpose = a.transpose

    def inner():
        return transpose(order)
    return inner()


def comprehension(functions, order):
    return [transpose(order) for transpose in functions]


def local_import(order):
    from .source import transpose
    return transpose(order)


def conditional_import(flag, order):
    if flag:
        from .source import transpose
    else:
        def transpose(order):
            return ("inner", order)
    return transpose(order)


def rebound(a, order):
    from .source import transpose
    first = transpose(order)
    transpose = a.transpose
    return first, transpose(order)


def use(order):
    return transpose(order), plain(order), Thing(order).x, VALUE


from . import source
from .source import *
""",
}

RECEIVER_CLASS = {
    "main.py": """from pb.base import Base
from pb.poly import Cheb, Poly

p = Poly([1, 2])
print(type(p).__name__, (p + p).coef, type(p + p).__name__, type(p.copy()).__name__)
print(type(Poly.make([1])).__name__, Poly.basis(3).coef, type(p.convert()).__name__, type(p.convert(Cheb)).__name__, Poly.domain, p.domain)
try:
    Base([1])
except TypeError as error:
    print(error)
""",
    "pb/__init__.py": """""",
    "pb/base.py": """import abc


class Base(abc.ABC):
    __hash__ = None
    maxpower = 100

    @property
    @abc.abstractmethod
    def domain(self):
        pass

    @staticmethod
    @abc.abstractmethod
    def _add(c1, c2):
        pass

    def __init__(self, coef, symbol="x"):
        self.coef = list(coef)
        self._symbol = symbol

    def __add__(self, other):
        return self.__class__(self._add(self.coef, other.coef), self._symbol)

    def copy(self):
        return self.__class__(self.coef)

    @classmethod
    def make(cls, coef):
        return cls(coef)

    @classmethod
    def basis(cls, deg):
        return cls([0] * deg + [1])

    def convert(self, kind=None):
        if kind is None:
            kind = self.__class__
        return kind(self.coef)
""",
    "pb/poly.py": """from .base import Base


def add(c1, c2):
    return [a + b for a, b in zip(c1, c2)]


class Poly(Base):
    _add = staticmethod(add)
    domain = (0, 1)


class Cheb(Base):
    _add = staticmethod(add)
    domain = (-1, 1)
""",
}

IMPORT_FUNCTION = {
    "main.py": """import builtins


def compiled():
    import pack.leaf, pack.other, pack.sub.deep


load = getattr(builtins, "__import__")
print(load("pack.sub").__name__, load("pack.sub", fromlist=("deep",)).__name__)
print(load("pack", {}, {}, ["leaf"]).leaf.VALUE)
print(load("pack", fromlist=["*"]).other.VALUE)
inside = {"__package__": "pack.sub", "__name__": "pack.sub.deep"}
print(load("deep", inside, None, ("VALUE",), 1).VALUE, load("leaf", inside, None, ("VALUE",), 2).VALUE)
print(load("", inside, None, ("leaf",), 2).__name__, load("sub.deep", inside, None, (), 2).__name__)
print(load("deep", {"__name__": "pack.sub", "__path__": []}, None, ["VALUE"], 1).__name__)
print(load("leaf", {"__name__": "pack.other"}, None, ["VALUE"], 1).__name__)
for arguments in (("leaf", {"__name__": "main"}, None, ["VALUE"], 1), ("x", inside, None, ["y"], 4),
                  ("x", {}, None, ["y"], 1), ("x", 3, None, ["y"], 1), ("pack.missing",), ("",), (4,),
                  ("leaf", inside, None, ["VALUE"], -1), ("pack", {}, {}, [5])):
    try:
        load(*arguments)
    except Exception as error:
        print(type(error).__name__, error)
import pack.sub
print(pack.sub.FOLDER, pack.sub.folders(), hasattr(pack.leaf, "__path__"), pack.sub.__path__ == [pack.__path__[0] + "/sub"])
""",
    "pack/__init__.py": """__all__ = ["other"]
""",
    "pack/leaf.py": """VALUE = "leaf"
""",
    "pack/other.py": """VALUE = "other"
""",
    "pack/sub/__init__.py": """import os
FOLDER = [os.path.basename(entry) for entry in __path__]


def folders():
    return [os.path.basename(entry) for entry in __path__], type(__path__).__name__
""",
    "pack/sub/deep.py": """VALUE = "deep"
""",
}

# What a module imports from abc is an attribute of the module.
ABC_NAMES = {
    "main.py": """import names
from names import ABC, abstractmethod, abstractproperty

print(sorted(name for name in vars(names) if not name.startswith("__")))
print(names.token, names.ABCMeta, names.abstractproperty, getattr(names, "abstractmethod").__name__)


class A(ABC):
    @abstractmethod
    def f(self):
        return 1

    @abstractproperty
    def q(self):
        return 2


print(sorted(A.__abstractmethods__), A.f.__isabstractmethod__, type(A.q), names._get_dump(A)[0])
""",
    "names.py": """from abc import ABC, ABCMeta, abstractmethod, abstractproperty, get_cache_token as token, _get_dump
""",
}

# The abc, typing and click of a package are its own modules.
OWN_ABC = {
    "main.py": """import pack
print(pack.Thing.who, pack.ABC.who, pack.Generic, pack.Shape.who, pack.command(print))
""",
    "pack/__init__.py": """from .abc import Thing, ABC
from .typing import Generic, Shape
from .click import command
from . import user
""",
    "pack/abc.py": """from abc import ABCMeta
class ABC:
    who = "pack's ABC"
class Thing(metaclass=ABCMeta):
    who = "thing"
""",
    "pack/typing.py": """Generic = "pack's Generic"
class Shape:
    who = "shape"
""",
    "pack/click.py": """def command(f):
    return "command " + f.__name__
""",
    "pack/user.py": """from .abc import ABC
from .typing import Shape as S


class A(ABC):
    pass


def local():
    from .abc import Thing as T
    from .click import command

    @command
    def g():
        pass
    return T.who, g


print(A.who, A.__mro__, S.who, local())
""",
}

# A dataclass's __init__ has the annotations of its bases' modules, texts included.
DATACLASS_BASES = {
    "main.py": """import inspect
from dataclasses import dataclass, field

import other
from other import Wide
from shapes import Named, Shape


@dataclass
class Circle(Named):
    radius: float = 1.0
    size: int = 3


@dataclass(frozen=True)
class Deep(Wide):
    depth: int = field(default=9, kw_only=True)


@dataclass
class Dotted:
    x: other.Size


for cls in (Shape, Named, Circle, other.Size, Wide, Deep):
    print(cls.__name__, inspect.signature(cls))
    print("   ", cls.__init__.__annotations__)
print(Circle("c"), Circle("c", 1, 5).scaled, Deep(1, depth=2), Named("n"))
""",
    "shapes.py": '''"""Mentions no reader: the program's reader keeps these annotations."""
from __future__ import annotations

from dataclasses import InitVar, dataclass, field

import other


@dataclass
class Shape:
    name: str
    size: other.Size | None = None
    scale: InitVar[int] = 2
    tags: list[str] = field(default_factory=list, init=False)

    def __post_init__(self, scale):
        self.scaled = scale


class Named(Shape):
    pass
''',
    "other.py": """from dataclasses import dataclass


@dataclass(frozen=True)
class Size:
    width: int
    height: int = 0


class Wide(Size):
    pass
""",
}

PROGRAMS = {"shadowed_import": SHADOWED_IMPORT, "receiver_class": RECEIVER_CLASS, "import_function": IMPORT_FUNCTION,
            "abc_names": ABC_NAMES, "own_abc": OWN_ABC, "dataclass_bases": DATACLASS_BASES}


@pytest.mark.integration
@pytest.mark.parametrize("files", list(PROGRAMS.values()), ids=list(PROGRAMS))
def test_results_match_cpython(tmp_path, files, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    main = tmp_path / "main.py"
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
