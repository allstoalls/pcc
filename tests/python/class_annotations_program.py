"""``C.__annotations__`` evaluates the annotations of the class statement when
it is first read, in the class's scope (PEP 649; Language Reference 8.8)."""
import enum
from dataclasses import dataclass, field, fields
from typing import Generic, NamedTuple, Protocol, TypeVar


def report(call):
    try:
        print(call())
    except (AttributeError, NameError, NotImplementedError, TypeError) as error:
        print(type(error).__name__, error)


class Plain:
    x: int
    y: "str" = "a"
    z: list[int] = []


class Derived(Plain):
    w: float


class Empty:
    pass


print(Plain.__annotations__, Derived.__annotations__, Empty.__annotations__, Empty.__annotate__)
print(Derived.__annotations__ is Derived.__annotations__, sorted(k for k in vars(Plain) if "annot" in k))
print(Plain.__annotate__.__name__, Plain.__annotate__(1) == Plain.__annotations__)
report(lambda: Plain().__annotations__)
report(lambda: int.__annotations__)
report(lambda: Plain.__annotate__(3))
report(lambda: Plain.__annotate__())


class Forward:
    x: Later
    Alias = dict
    m: Alias
    _p: int = 1
    __q: str = ""

    def method(self, a: int) -> str:
        return ""


report(lambda: Forward.__annotations__)


class Later:
    pass


print(Forward.__annotations__ == {"x": Later, "m": dict, "_p": int, "_Forward__q": str})


def make():
    Local = tuple

    class Inner:
        a: Local
        b: Later

    return Inner


print(make().__annotations__ == {"a": tuple, "b": Later})


class Changed:
    x: int


class Stored:
    y: int


Changed.__annotate__ = lambda form: 3
report(lambda: Changed.__annotations__)
report(lambda: setattr(Stored, "__annotate__", 3))
report(lambda: delattr(Stored, "__annotate__"))
Stored.__annotations__ = {"q": 1}
print(Stored.__annotations__, [k for k in vars(Stored) if "annot" in k], Stored.__annotate__)
del Stored.__annotations__
print(Stored.__annotations__, [k for k in vars(Stored) if "annot" in k])
Later.__annotations__["k"] = str
print(Later.__annotations__)

T = TypeVar("T")


@dataclass
class Data:
    a: int
    b: list = field(default_factory=list)


class Row(NamedTuple):
    a: int
    b: str = "q"


class Pair(NamedTuple):
    left: int
    right: str


class Box(Generic[T]):
    v: T


class Color(enum.Enum):
    RED = 1
    shade: int


class Sized(Protocol):
    size: int


print(Data.__annotations__, Data(1), [item.name for item in fields(Data)])
print(Row.__annotations__, Row(1), Pair.__annotations__, Pair(1, "r"))
print(Box.__annotations__, Color.__annotations__, list(Color), Sized.__annotations__)


class Slotted:
    __slots__ = ("a", "b")
    a: int
    b: str


class Meta(type):
    pass


class Made(metaclass=Meta):
    k: int = 2
    if True:
        j: int = 3


class Conditional:
    "doc"
    a: int
    for index in range(2):
        if index > 5:
            b: str = "x"
        else:
            c: str = "y"
    try:
        d: float
    except ValueError:
        e: float
    f: bytes


print(Slotted.__annotations__, Made.__annotations__, Made.k)
print(Conditional.__annotations__, Conditional.__doc__, Conditional.c)


class Registry:
    seen = {}

    def __init_subclass__(cls):
        Registry.seen[cls.__name__] = cls.__annotations__


class Member(Registry):
    a: int
    b: str


class Named:
    def __set_name__(self, owner, name):
        print(name, list(owner.__annotations__))


class Holder:
    d: object = Named()


class Own:
    __annotations__ = {"q": int}


print(Registry.seen, Own.__annotations__, getattr(Holder, "__annotations__", None))
