"""The annotations of the __init__ that @dataclass writes."""
import inspect
from dataclasses import KW_ONLY, InitVar, dataclass, field
from typing import ClassVar, Optional


@dataclass
class D:
    x: int
    y: str = "a"


@dataclass
class Base:
    a: int
    b: "Later" = None
    c: ClassVar[int] = 3
    shown: float = field(default=1.5, init=False)


class Plain:
    b: bytes = b""
    unused: complex = 0j


@dataclass
class Child(Base, Plain):
    b: list[int] = None
    seed: InitVar[Optional[int]] = None
    _: KW_ONLY
    k: "str" = "k"
    z: tuple = ()

    def __post_init__(self, seed):
        self.seeded = seed


class Middle(Child):
    a: bytes = b""


@dataclass
class Order(Middle):
    # The base's order stays, and keyword only fields among the others.
    first: int = field(default=0, kw_only=True)
    last: int = 1


class Later:
    pass


@dataclass(init=False)
class NoInit:
    x: int = 1


@dataclass
class OwnInit:
    x: int = 1

    def __init__(self, x: bytes) -> bytes:
        self.x = x


@dataclass(slots=True, frozen=True)
class Slotted:
    x: int
    y: D = None


@dataclass
class Empty:
    pass


@dataclass(kw_only=True)
class Private:
    __hidden: int = 1
    seen: str = "s"


class Outer:
    Alias = int

    @dataclass
    class Inner:
        size: int
        name: Optional[str] = None

    @dataclass
    class __Hidden:
        inside: int

        def method(self) -> str:
            return "m"

    class __Plain:
        def method(self) -> bytes:
            return b"m"

    hidden = (__Hidden, __Plain)


def local():
    T = dict

    @dataclass
    class Local:
        t: T
        u: "T" = None

    return Local


def show(cls):
    print(cls.__qualname__, inspect.signature(cls))
    made = cls.__dict__.get("__init__")
    print("   ", None if made is None else made.__annotations__)


for cls in (D, Base, Child, Middle, Order, OwnInit, NoInit, Slotted, Empty, Private, Outer.Inner, Outer.hidden[0], local()):
    show(cls)

print([cls.method.__annotations__ for cls in Outer.hidden])
print(D.__init__.__annotations__ is D.__init__.__annotations__)
print(D.__repr__.__annotations__, D.__eq__.__annotations__)
print(D.__init__.__annotate__(1), callable(D.__init__.__annotate__))
print(D(1), Child(1, seed=4).seeded, Outer.Inner(2))
try:
    D()
except TypeError as error:
    print(error)

# The class is the one that was made, whatever its name means later.
Kept = D
D = None
print(Kept.__init__.__annotations__)
print(inspect.get_annotations(Base.__init__), inspect.signature(Kept.__init__))
