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


@pytest.mark.parametrize("files", (FILES, {"main.py": ONE_MODULE}), ids=("modules", "one-module"))
def test_the_hook_gives_the_base(tmp_path, python_program_compiler, pcc_runtime_archive, files):
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)
