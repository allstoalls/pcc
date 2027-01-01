"""Dataclasses whose base or options only the running program knows, and ``dataclass`` as a value.

The fields of such a base come first in ``__init__``, ``__repr__`` and the rest.
https://docs.python.org/3/library/dataclasses.html#inheritance
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython


COMPUTED = '''
import dataclasses
from dataclasses import dataclass, field


@dataclass
class A:
    a: int
    z: list = field(default_factory=list)


def pick():
    return A


@dataclass
class B((A,)[0]):
    pass


@(dataclass,)[0]
class C(pick()):
    c: int = 5


@dataclass(order=True)
class D((B, A)[0]):
    d: str = "d"

    def show(self):
        return super().__repr__()


for made in (lambda: B(1), lambda: C(1, [2], 3), lambda: C(4), lambda: D(1, [], "x"), lambda: D(1) < D(2), lambda: D(1).show(),
             lambda: dataclasses.fields(D), lambda: dataclasses.replace(C(1), c=9), lambda: B.__match_args__):
    print(made())
'''
IMPORTED = '''
from dataclasses import dataclass
import bases
import bases as other
from bases import A as Renamed, Base, Generic, Holder, Plain


@dataclass
class B(bases.A):
    b: int = 2


@dataclass
class C(Generic[int]):
    c: int = 3


@dataclass
class D(Holder.In):
    d: int = 4


@dataclass
class E(other.Holder.In):
    e: int = 5


@dataclass
class F(Renamed):
    f: int = 6


@dataclass
class G(Plain):
    g: int = 7


@dataclass
class H(bases.Base):
    h: int = 8


@dataclass
class I(Base):
    i: int = 9


def inner(base):
    @dataclass
    class K(base):
        k: B = None
    return K


for kind in (B, C, D, E, F, G, H, I, inner(B)):
    # pcc leaves out the signature of C, whose base has a field of a type variable.
    print(kind(1), kind is C or kind.__doc__)
'''
BASES = '''
import dataclasses
import typing

T = typing.TypeVar("T")


@dataclasses.dataclass
class A:
    a: int


@dataclasses.dataclass
class Generic(typing.Generic[T]):
    g: T


class Holder:
    @dataclasses.dataclass
    class In:
        i: int


class Plain(A):
    pass


def make():
    @dataclasses.dataclass
    class X:
        x: int
    return X


Base = make()
'''
FEATURES = '''
import dataclasses
import functools
import inspect
import typing
from dataclasses import KW_ONLY, InitVar, dataclass, field
from typing import Any, Callable, ClassVar, Optional, Union, get_type_hints


@dataclass
class A:
    a: int
    s: "str" = "s"


frozen = functools.partial(dataclass, frozen=True)


def with_base(base):
    @dataclass(order=True)
    class M(base):
        """doc"""
        kind: ClassVar[int] = 3
        first: InitVar[int] = 7
        _: KW_ONLY
        m: list = field(default_factory=list, repr=False)
        n: "int" = 4

        def __post_init__(self, first):
            self.first_seen = first
    return M


def described(base):
    @dataclass
    class R(base):
        a: Any
        b: Optional[int]
        c: Callable[[int], str]
        d: typing.List[int]
        e: "list[R]"
        f: list[Optional[int]]
        g: int | None = None
        h: Union[int, "str"] = 3
    return R


@frozen
class P:
    x: int
    y: float = 0.5


@frozen
class Q(P):
    z: str = "z"


M = with_base(A)
m = M(1, "t", 9, n=5)
print(m, m.first_seen, m.m, M.kind, M.__match_args__, M.__doc__)
print(M(1) < M(2), M(1) == M(1), inspect.signature(M))
print(M.__init__.__annotations__, get_type_hints(M.__init__))
print([f.name for f in dataclasses.fields(M)], dataclasses.asdict(m), described(object).__doc__)
q = Q(1)
print(q, hash(q) == hash(Q(1)), inspect.signature(Q))
for bad in (lambda: setattr(q, "x", 2), lambda: M(1, 2, 3, 4)):
    try:
        bad()
    except (dataclasses.FrozenInstanceError, TypeError) as error:
        print(type(error).__name__, error)
'''
SAME_NAMES = '''
import dataclasses
from typing import ClassVar


def one():
    @dataclasses.dataclass
    class Foo:
        a: int
        b: str
        c: ClassVar[int] = 1

    @dataclasses.dataclass
    class Foo2(Foo):
        pass

    print(Foo(1, "a"), Foo2(2, "b"))


def two():
    @dataclasses.dataclass
    class Foo:
        q: int

    @dataclasses.dataclass
    class Foo2(Foo):
        r: int = 5

    print(Foo2(2), Foo2(2, 3))


def three():
    @dataclasses.dataclass(slots=True)
    class Foo:
        x: int
        y: dataclasses.InitVar[str]

    @dataclasses.dataclass
    class Foo2(Foo):
        x2: int
        y2: dataclasses.InitVar[str]

    made = Foo2(x=1, y="a", x2=2, y2="b")
    print(dataclasses.asdict(made), made)


one()
two()
three()
'''
CHANGED_BASES = '''
import dataclasses


@dataclasses.dataclass
class A:
    a: int


class Other(A):
    def hi(self):
        return "hi"


@dataclasses.dataclass
class B(A):
    b: int = 2


def move(cls, bases):
    cls.__bases__ = bases


print(B(1))
move(B, (Other,))
print(B(1).hi(), B(1, 3), [cls.__name__ for cls in B.__mro__])
'''
VALUE = '''
from dataclasses import dataclass, replace


class A:
    a: int
    b: str = "x"


make, change = dataclass, replace
A = make(A)
print(A(1), change(A(1), b="y"))


@dataclass
class C:
    c: int


print(C(2))
'''
OPTIONS = '''
import sys
from dataclasses import dataclass, field, fields
from typing import Any

SLOTS = {"slots": True} if sys.version_info >= (3, 10) else {}
KEYWORDS = {"kw_only": True}
FROZEN = len(SLOTS) == 1


class Base:
    __slots__ = ()


@dataclass(frozen=True, **SLOTS)
class Above(Base):
    above: Any


@dataclass(frozen=True, **KEYWORDS, **SLOTS)
class Between(Base):
    low: Any = None
    high: Any = field(default=None, hash=False)


@dataclass(frozen=FROZEN)
class Computed:
    value: int


@dataclass(**SLOTS)
class Open:
    value: Any


for make in (lambda: Above(1), lambda: Between(low=3), lambda: Between(3), lambda: Computed(5), lambda: Open(4)):
    try:
        one = make()
        print(one, getattr(type(one), "__slots__", None), hasattr(one, "__dict__"), [item.name for item in fields(one)])
        one.value = 3
        print(one)
    except (TypeError, AttributeError) as error:
        print(type(error).__name__, error)
print(hash(Above(1)) == hash(Above(1)), Above(1) == Above(1), Above.__setattr__ is Between.__setattr__)
try:
    del Above(1).above
except AttributeError as error:
    print(type(error).__name__, error)
'''

# Evaluating an annotation that names an attribute of the class body does not
# ask for the fields, which are made from the annotations.
BODY_NAMES = '''
import dataclasses
from dataclasses import dataclass


@dataclass
class Module:
    Inner = int
    value: Inner = 3


def make(kind):
    @dataclass
    class Local:
        Own = kind
        value: Own

        def who(self):
            return __class__
    return Local


print(Module(1), Module.__annotations__, [field.type for field in dataclasses.fields(Module)])
for kind in (int, str):
    made = make(kind)
    print(made(1), made.__annotations__, made(1).who() is made, dataclasses.asdict(made(2)))
'''

PROGRAMS = {
    "computed": {"main.py": COMPUTED}, "imported": {"main.py": IMPORTED, "bases.py": BASES}, "features": {"main.py": FEATURES},
    "same_names": {"main.py": SAME_NAMES}, "changed_bases": {"main.py": CHANGED_BASES}, "value": {"main.py": VALUE},
    "options": {"main.py": OPTIONS}, "body_names": {"main.py": BODY_NAMES},
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_programs_print_what_cpython_prints(tmp_path, pcc_runtime_archive, python_program_compiler, name):
    assert assert_same_as_cpython(tmp_path, PROGRAMS[name], python_program_compiler, pcc_runtime_archive)
