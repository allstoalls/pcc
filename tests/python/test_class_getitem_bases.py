"""A subscripted base whose class, or a base of it, answers the subscription.

https://docs.python.org/3/reference/datamodel.html#classgetitem-versus-getitem
https://docs.python.org/3/reference/datamodel.html#object.__mro_entries__
What ``__class_getitem__`` returns is the base. pydantic's models return a
class of their own for ``Request[int, Method]``. The hook can come from a base
that is itself such a subscription, or from an import that only the running
program resolves.
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

FILES = {
    "main.py": '''\
import lib.models
import lib.plain
from kinds import *
from kinds import make, Half, Pair, Used, Big, Further, Request, Listed, Paged, Ping


class Outside(Paged[str]):
    pass


class Third(Half[str]):
    pass


for c in (Request, Paged, Ping, Listed, Further, Outside, make(), Used):
    print(c.__name__, [b.__name__ for b in c.__mro__], c.__info__)
for c in (Big, Pair, Half, Third):
    print(c.__name__, [b.__name__ for b in c.__mro__], c.__orig_bases__, c.__parameters__)
''',
    "kinds.py": '''\
from typing import Generic, Literal, TypeVar
from lib import Box, Model
import lib
P = TypeVar("P")
M = TypeVar("M", bound=str)
K = TypeVar("K")


class Request(Model, Generic[P, M]):
    method: M
    params: P


class Paged(Request[int | None, M], Generic[M]):
    params: int | None = None


class Ping(Request[str, Literal["ping"]]):
    method: Literal["ping"] = "ping"


class Listed(Paged[Literal["x"]]):
    pass


class Direct(Request[int, M]):
    pass


class Further(Direct[str]):
    pass


def make():
    class Inner(Request[K, M], Generic[K, M]):
        pass
    return Inner


class Big(Box[int]):
    pass


class Pair(Box[K], Generic[K, M]):
    pass


class Half(Pair[int, M]):
    pass


class Named(lib.Model, Generic[K]):
    pass


class Used(Named[int]):
    pass
''',
    "lib/__init__.py": '''\
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .models import Model
    from .plain import Box


def __getattr__(name):
    import importlib
    return getattr(importlib.import_module("lib." + {"Model": "models", "Box": "plain"}[name]), name)
''',
    "lib/models.py": '''\
from typing import TypeVar


class Meta(type):
    def __new__(m, name, bases, ns, info=None, **k):
        cls = super().__new__(m, name, bases, ns, **k)
        parent = getattr(cls, "__info__", {}).get("parameters", ())
        mine = getattr(cls, "__parameters__", None) or parent
        cls.__info__ = info or {"origin": None, "args": (), "parameters": mine}
        print(name, [b.__name__ for b in bases], parent, mine, cls.__dict__.get("__orig_bases__"))
        return cls


class Model(metaclass=Meta):
    def __class_getitem__(cls, item):
        items = item if isinstance(item, tuple) else (item,)
        left = tuple(x for x in items if isinstance(x, TypeVar))
        return Meta(cls.__name__ + "[...]", (cls,), {"__module__": cls.__module__},
                    info={"origin": cls, "args": items, "parameters": left})
''',
    "lib/plain.py": '''\
from typing import Generic, TypeVar
T = TypeVar("T")


class Box(Generic[T]):
    size = 1
''',
}
ONE_MODULE = '''\
from typing import Generic, TypeVar, Literal
P = TypeVar("P")
M = TypeVar("M", bound=str)
K = TypeVar("K")


class Meta(type):
    def __new__(m, name, bases, ns, info=None, **k):
        cls = super().__new__(m, name, bases, ns, **k)
        parent = getattr(cls, "__info__", {}).get("parameters", ())
        mine = getattr(cls, "__parameters__", None) or parent
        cls.__info__ = info or {"origin": None, "args": (), "parameters": mine}
        print(name, [b.__name__ for b in bases], parent, mine, cls.__dict__.get("__orig_bases__"))
        return cls


class Model(metaclass=Meta):
    def __class_getitem__(cls, item):
        items = item if isinstance(item, tuple) else (item,)
        left = tuple(x for x in items if isinstance(x, TypeVar))
        return Meta(cls.__name__ + "[...]", (cls,), {"__module__": cls.__module__},
                    info={"origin": cls, "args": items, "parameters": left})


class Request(Model, Generic[P, M]):
    method: M
    params: P


class Paged(Request[int | None, M], Generic[M]):
    params: int | None = None


class Ping(Request[str, Literal["ping"]]):
    method: Literal["ping"] = "ping"


class Listed(Paged[Literal["x"]]):
    pass


def make():
    class Inner(Request[K, M], Generic[K, M]):
        pass
    return Inner


for c in (Request, Paged, Ping, Listed, make()):
    print(c.__name__, [b.__name__ for b in c.__mro__], c.__info__)


class Base1: pass
class Base2: pass
class Moved(Base1): pass
Moved.__bases__ = tuple([Base2])
print(Moved.__mro__)
'''

# An assignment to the bases of any class leaves every base to the running program.
MOVED = '''

class First:
    pass


class Second:
    pass


class Movable(First):
    pass


def move(cls, bases):
    cls.__bases__ = bases


move(Movable, (Second,))
print([c.__name__ for c in Movable.__mro__])
'''
STRUCTURE = {
    "main.py": '''\
from __future__ import annotations
from typing import Any, Generic, TypeVar
from base import RunS, Runnable, Other, Model


class Pass(RunS[Other, Other]):
    """One."""
    func: Any = None


class Assign(RunS[dict[str, Any], dict[str, Any]]):
    """Two."""


class Chosen(Assign):
    pass


for c in (RunS, Pass, Assign, Chosen):
    print(c.__name__, [b.__name__ for b in c.__mro__], c.__info__, c.__parameters__, c.__dict__.get("__orig_bases__"), "__parameters__" in c.__dict__)
print(Pass[int].__info__)
''',
    "base.py": '''\
from __future__ import annotations
from abc import ABC, ABCMeta, abstractmethod
from types import prepare_class
from typing import TYPE_CHECKING, Any, Generic, TypeVar
Input = TypeVar("Input", contravariant=True)
Output = TypeVar("Output", covariant=True)
Other = TypeVar("Other")


class Meta(ABCMeta):
    def __new__(m, name, bases, ns, info=None, **k):
        cls = super().__new__(m, name, bases, ns, **k)
        parent = getattr(cls, "__info__", {}).get("parameters", ())
        mine = getattr(cls, "__parameters__", None) or parent
        cls.__info__ = info or {"origin": None, "args": (), "parameters": mine}
        return cls


class Model(metaclass=Meta):
    def __class_getitem__(cls, item):
        items = item if isinstance(item, tuple) else (item,)
        want = cls.__info__["parameters"]
        if len(items) != len(want):
            raise TypeError(f"{cls} wants {want}, not {items}")
        left = tuple(dict.fromkeys(x for x in items if isinstance(x, TypeVar)))
        bases = (cls,)
        meta, ns, kwds = prepare_class(cls.__name__ + "[...]", bases)
        return meta(cls.__name__ + "[...]", bases, {"__module__": cls.__module__, **ns},
                    info={"origin": cls, "args": items, "parameters": left}, **kwds)


class Serial(Model, ABC):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass


class Runnable(ABC, Generic[Input, Output]):
    name: str | None

    @abstractmethod
    def invoke(self, input: Input) -> Output: ...


class RunS(Serial, Runnable[Input, Output]):
    """Runnable that can be serialized."""
    name: str | None = None
''',
}


@pytest.mark.parametrize("moved", ("", MOVED), ids=("settled", "moved"))
@pytest.mark.parametrize("files", (FILES, {"main.py": ONE_MODULE}, STRUCTURE), ids=("modules", "one-module", "structure"))
def test_the_hook_gives_the_base(tmp_path, python_program_compiler, pcc_runtime_archive, files, moved):
    files = dict(files, **{"main.py": files["main.py"] + moved})
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)
