"""``from __future__ import annotations`` in a class body, and the
annotations of abc's own class.

https://docs.python.org/3/reference/compound_stmts.html#annotations
https://docs.python.org/3/reference/datamodel.html#type.__annotations__
The body of such a class fills the mapping ``__annotations__`` with source
texts. A metaclass finds it in the namespace and can empty it.
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

POSTPONED = '''\
from __future__ import annotations
import annotationlib
from typing import ClassVar, NamedTuple, Protocol, TypedDict, get_type_hints


class Meta(type):
    def __new__(m, n, b, ns, **k):
        print(n, sorted(ns), ns.get("__annotations__"))
        ns.get("__annotations__", {}).clear()
        return super().__new__(m, n, b, ns)


class Emptied(metaclass=Meta):
    x: int = 3
    y: List[str]
    def f(self): pass


class Bare(metaclass=Meta):
    z = 1


print(Emptied.__annotations__, Bare.__annotations__, "__annotations__" in Emptied.__dict__, Emptied.__annotate__)


class C:
    """Doc."""
    a: int
    __hidden: str = "h"
    n: ClassVar[int] = 4
    def g(self, v: int) -> str: ...


print(C.__dict__["__annotations__"], C.__annotate__, C.__annotations__ is C.__dict__["__annotations__"])
print(get_type_hints(C), C().__annotations__, annotationlib.get_annotations(C), C.g.__annotations__)
C.__annotations__ = {"q": int}
print(C.__annotations__, get_type_hints(C))
C.__annotations__["r"] = str
print(C.__dict__["__annotations__"])
del C.__annotations__
print(C.__annotations__, C.__annotate__)


class Derived(C):
    if len("ab") == 2:
        kept: int = 1
    else:
        left: int = 2
    last: str = "s"


class Empty(C):
    pass


class Row(NamedTuple):
    a: int
    b: str = "b"


class Keys(TypedDict, total=False):
    k: int


class Sized(Protocol):
    size: int
    def go(self) -> None: ...


print(Derived.__annotations__, get_type_hints(Derived))
print(Empty.__annotations__, "__annotations__" in Empty.__dict__)
print(Row(1), list(Row.__annotations__), get_type_hints(Row))
print(list(Keys.__annotations__), get_type_hints(Keys), Keys.__optional_keys__)
print(sorted(Sized.__protocol_attrs__), Sized.__annotations__)


def local(n):
    class Local(metaclass=Meta if n else type):
        v: n = n
    return Local.__annotations__, Local.v


print(local(0), local(1))
'''
ABSTRACT = '''\
import annotationlib
import typing
from abc import ABC, ABCMeta
from typing import Generic, Protocol, TypeVar, get_type_hints

print(ABC.__annotations__, Generic.__annotations__, Protocol.__annotations__, ABC.__annotate__)
print(annotationlib.get_annotations(ABC))


class Value(ABC):
    a: int = 3


class Meta(ABCMeta):
    def __new__(m, n, b, ns, **k):
        return super().__new__(m, n, b, ns)


class Base(metaclass=Meta):
    conf = dict(ignored=(typing.TypeVar,), other=(TypeVar, typing.Generic))
    sizes: typing.List[int] = []


print(Value.__annotations__, get_type_hints(Value), ABC.__annotations__)
print(Base.conf, get_type_hints(Base))
for builtin in (object, int, Exception):
    try:
        print(builtin.__annotations__)
    except AttributeError as error:
        print(error)
'''


@pytest.mark.parametrize("source", (POSTPONED, ABSTRACT), ids=("postponed", "abstract"))
def test_class_annotations_are_those_of_cpython(tmp_path, python_program_compiler, pcc_runtime_archive, source):
    assert_same_as_cpython(tmp_path, {"main.py": source}, python_program_compiler, pcc_runtime_archive)
