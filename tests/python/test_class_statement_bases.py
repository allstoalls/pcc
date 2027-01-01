"""Classes of one name in several scopes, and bases that only the statement finds.

https://docs.python.org/3.15/reference/compound_stmts.html#class-definitions
https://docs.python.org/3.15/library/functions.html#super
https://docs.python.org/3.15/library/typing.html#typing.ContextManager
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

NESTED = '''\
class Meta(type):
    def __new__(mcls, name, bases, attrs):
        cls = super().__new__(mcls, name, bases, attrs)
        cls.made = sorted(k for k in attrs if not k.startswith("__"))
        return cls
class Message(metaclass=Meta):
    pass
def field(number):
    return ("field", number)
class Document(Message):
    class Page(Message):
        class Table(Message):
            class Row(Message):
                cells = field(1)
            class Cell(Message):
                span: int = field(2)
            rows = field(3)
        class Image(Message):
            content = field(4)
        table = field(5)
    class Entity(Message):
        class Value(Message):
            text = field(6)
        value = field(7)
    pages = field(8)
for c in (Document, Document.Page, Document.Page.Table, Document.Page.Table.Row, Document.Page.Table.Cell, Document.Page.Image, Document.Entity, Document.Entity.Value):
    print(c.__qualname__, c.__name__, c.made)


def make(n):
    class A:
        kind = "outer"
        def inner(self):
            class A:
                kind = "inner"
                def again(self):
                    class A:
                        kind = "innermost"
                    return A
            return A
    return A
A = make(1)
print(A.kind, A().inner().kind, A().inner()().again().kind, A().inner().__qualname__, A().inner()().again().__qualname__)
'''

INITIALIZERS = '''\
from fbm import Index, Plain2
class A(Index[int]):
    def __init__(self, n=3):
        super().__init__()
        self.n = n
    def add(self, x): return self.n + x
class B(Plain2):
    def __init__(self, n=3):
        super().__init__()
        self.n = n
print(A().add(2), A().name(), B().two(), B().n)


from typing import Protocol
class F(float):
    def __init__(self, x):
        super().__init__()
        self.x = x
class P(Protocol):
    def m(self): ...
class Q(P):
    def __init__(self):
        super().__init__()
print(A().name(), A().n, F(2.5).x, type(Q()).__name__)
class G(float):
    def __init__(self, x):
        super().__init__(x)
try: G(1.5)
except TypeError as e: print(e)
class I(int):
    def __init__(self, x, *more): super().__init__(); self.more = more
    def __new__(cls, x, *more): return super().__new__(cls, x)
print(I(4, 5) + 1, I(4, 5).more)
class M(frozenset):
    def __init__(self, x): super().__init__(); self.k = 1
print(sorted(M([2, 1])), M([]).k)
'''

IMPORTED_BASES = '''\
import abc
from typing import Generic, TypeVar
T = TypeVar("T")
class Index(abc.ABC, Generic[T]):
    @abc.abstractmethod
    def add(self, x): pass
    def name(self): return type(self).__name__
class Plain: pass
class Plain2(Plain):
    def two(self): return 2
'''

CONTEXTS = '''\
import contextlib
from typing import AsyncContextManager, ContextManager, Generic, Iterator, TypeVar
import typing
T = TypeVar("T")
class Read(ContextManager[T], Generic[T]):
    def __init__(self, v): self.v = v
    def __enter__(self): return self.v
    def __exit__(self, a, b, c): return False
class Plain(ContextManager):
    def __exit__(self, a, b, c): return True
class Two(typing.ContextManager[int], Iterator[int]):
    def __exit__(self, a, b, c): return None
    def __next__(self): raise StopIteration
class AIO(AsyncContextManager[int]):
    async def __aexit__(self, a, b, c): return None
with Read(4) as v: print(v)
with Plain() as p: raise ValueError
print(type(p).__name__, [c.__name__ for c in Read.__mro__], [c.__name__ for c in Two.__mro__], [c.__name__ for c in AIO.__mro__])
print(isinstance(Read(1), contextlib.AbstractContextManager), issubclass(AIO, contextlib.AbstractAsyncContextManager), Read.__orig_bases__, list(Two()))
'''

# A program that assigns ``__bases__`` makes its classes at run time, and a
# class body then runs in the mapping its metaclass prepared.
ASSIGNED = '''\
import abc
import typing
import typing as t
from abc import ABC
from typing import Generic, Protocol

V = t.TypeVar("V")
def change(cls, bases):
    cls.__bases__ = bases
class Base:
    pass
class Other:
    def hello(self): return "other"
class Element(ABC):
    class Cache(typing.Protocol):
        def get(self, *args) -> typing.Any: ...
    class Inner(abc.ABC):
        pass
class Choice(Base, t.Generic[V]):
    pass
class Pair(t.Protocol[V], typing.Hashable):
    pass
class Mixed(typing.Generic[V], Base):
    x = 3
class Plain(Base, Generic[V]):
    class Deep(abc.ABC):
        @abc.abstractmethod
        def need(self): ...
    class Sized(Protocol):
        size: int
    kind = typing.Generic
    base = ABC
for c in (Element.Cache, Element.Inner, Choice, Pair, Mixed, Plain, Plain.Deep, Plain.Sized):
    print([k.__name__ for k in c.__mro__], getattr(c, "__orig_bases__", None))
class Late(Base): pass
change(Late, (Other,))
print(Late().hello(), Choice[int], Mixed[str]().x)
print(Plain.Deep.__abstractmethods__, Plain.kind, Plain.base)
'''
BARE_ALIASES = '''\
from typing import AsyncContextManager, ContextManager, Generic, Iterable, Iterator, TypeVar
T = TypeVar("T")
class Held(Generic[T], AsyncContextManager):
    async def __aexit__(self, *a): return None
class Items(Generic[T], Iterable[T]):
    def __iter__(self): return iter(())
class Managed(Generic[T], ContextManager[T]):
    def __exit__(self, *a): return None
class Steps(Iterator):
    def __next__(self): raise StopIteration
for c in (Held, Items, Managed, Steps):
    print([k.__name__ for k in c.__mro__], c.__orig_bases__, getattr(c, "__parameters__", None))
print(Held[int], Items[str])
'''


PROGRAMS = {
    "nested": {"main.py": NESTED},
    "initializers": {"main.py": INITIALIZERS, "fbm.py": IMPORTED_BASES},
    "context-managers": {"main.py": CONTEXTS},
    "assigned": {"main.py": ASSIGNED},
    "bare-aliases": {"main.py": BARE_ALIASES},
}


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
@pytest.mark.parametrize("files", PROGRAMS.values(), ids=PROGRAMS)
def test_class_statements_are_those_of_cpython(tmp_path, python_program_compiler, pcc_runtime_archive, files):
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)
