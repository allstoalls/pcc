"""TypedDict class statements in every scope, with decorators, docstrings and
attributes, and over a TypedDict of another module.

https://docs.python.org/3.15/library/typing.html#typing.TypedDict
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

pytestmark = pytest.mark.integration

_SCOPES = '''\
import typing
from dataclasses import dataclass
from typing import Generic, NotRequired, Required, TypedDict, TypeVar, get_type_hints

T = TypeVar("T")


def mark(cls):
    cls.marked = True
    return cls


@mark
class Decorated(TypedDict, total=False):
    """A decorated one."""
    a: Required[int]
    b: str


class Configured(TypedDict):
    __config__ = {"extra": "forbid"}
    a: int
    b: NotRequired["Decorated"]


class Derived(Configured, closed=True):
    """More."""
    c: float


class Box(TypedDict, Generic[T]):
    """Generic."""
    item: T


class Owner:
    class Inner(TypedDict):
        x: int

    class Other(typing.TypedDict):
        "Doc"
        y: "Owner"

    def method(self):
        class Local(Derived):
            z: list[int]
        return Local


def outer(flag):
    Value = int
    if flag:
        class Here(TypedDict):
            v: Value
    else:
        class Here(Configured):
            pass
    class Next(Here):
        w: str
    return Here, Next


def own():
    from typing import TypedDict as Form
    class A(Form):
        q: int
    return A


def shadow():
    class TypedDict:
        pass
    class Plain(TypedDict):
        q: int = 1
    return Plain


def read(value: Derived) -> int:
    return value["a"]


def show(cls):
    print(cls.__qualname__, cls.__module__, cls.__doc__, cls.__total__, cls.__closed__, sorted(cls.__required_keys__),
          sorted(cls.__optional_keys__), [getattr(base, "__name__", "?") for base in cls.__orig_bases__])
    print("   ", cls.__annotations__, get_type_hints(cls), type(cls(**{})), hasattr(cls, "__annotate_func__"))


for cls in (Decorated, Configured, Derived, Box, Owner.Inner, Owner.Other, Owner().method(), *outer(True), *outer(False), own()):
    show(cls)
print(Decorated.marked, Configured.__config__, read({"a": 4, "c": 1.0}), read(Derived(a=3, c=2.0)))
print(shadow()().q, shadow().__mro__)
print(sorted(name for name in vars(Configured) if name not in ("__firstlineno__", "__static_attributes__")))
try:
    class Wrong(TypedDict, foo=1):
        a: int
except TypeError as error:
    print(type(error).__name__)


@dataclass
class Holder:
    value: Configured


print(Holder(Configured(a=1)), Box[int], Box[int](item=3))
'''
_FILMS = '''\
from typing import TypedDict


class Movie(TypedDict):
    name: str


class Year(Movie, total=False):
    year: int
'''
_IMPORTED = '''\
import films
from films import Movie


class Sequel(Movie, total=False):
    part: int


class Third(films.Year):
    """Doc"""
    extra: "Sequel"


def inside():
    class Here(Movie):
        more: int
    return Here


for cls in (Sequel, Third, inside()):
    print(cls.__qualname__, cls.__doc__, sorted(cls.__required_keys__), sorted(cls.__optional_keys__), cls.__total__,
          cls.__orig_bases__, cls(name="x"))
    print(cls.__annotations__)


from typing import ForwardRef, NotRequired, _type_check, _type_convert

print(NotRequired["Movie"], _type_convert("Movie", "films"), _type_check("Movie", "a type", module="films"))
for arguments in ({}, {"allow_special_forms": True}, {"is_argument": False}):
    try:
        print(_type_check(FINAL[int], "a type", **arguments))
    except TypeError as error:
        print(error)
try:
    NotRequired[int, str]
except TypeError as error:
    print(error)
'''.replace("FINAL", "__import__('typing').Final")
_FALLBACK = '''\
try:
    from typing import TypedDict
except ImportError:
    from typing_extensions import TypedDict


def made():
    class Record(TypedDict):
        name: str
    return Record


print(made()(name="a"), made().__annotations__, made().__qualname__)
'''


@pytest.mark.parametrize("files", (
    {"main.py": _SCOPES}, {"main.py": _IMPORTED, "films.py": _FILMS}, {"main.py": _FALLBACK},
), ids=("scopes", "imported", "fallback"))
def test_typed_dict_statements(tmp_path, python_program_compiler, pcc_runtime_archive, files):
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)
