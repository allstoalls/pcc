"""What a class statement, its instances and its errors find by name while the program runs."""

from abc import ABC, abstractmethod
import copy
from dataclasses import dataclass, field
from typing import Generic, TypeVar

T = TypeVar("T")


class Grid:
    class Cell:
        width = 1

        class Cell:
            width = 2

            def read(self, value):
                return value + self.width

        def read(self, value):
            return value + self.width

    def make(self, value):
        class Cell:
            width = 3

            def read(self):
                return value + self.width

        return Cell()


def nested_names(count: int) -> int:
    total = 0
    grid = Grid()
    for i in range(count):
        total += Grid.Cell().read(i) + Grid.Cell.Cell().read(i) + grid.make(i).read()
        total += Grid.Cell.Cell.__qualname__ == "Grid.Cell.Cell"
    return total


class Source(ABC, Generic[T]):
    @abstractmethod
    def read(self) -> T: ...


class Meter(Source[int]):
    def __init__(self, value):
        super().__init__()
        self.value = value

    def read(self):
        return self.value


class Level(float):
    def __init__(self, value):
        super().__init__()
        self.step = 2


def inherited_initializers(count: int) -> int:
    total = 0
    for i in range(count):
        level = Level(i)
        total += Meter(i).read() + int(level) + level.step
    return total


class Tools:
    if len("ab") == 2:
        @staticmethod
        def offset():
            return 3

        def gather(*values, scale=2):
            return scale * len(values)

    for name in ("low", "high"):
        def fixed():
            return 4


def block_definitions(count: int) -> int:
    total = 0
    tools = Tools()
    for i in range(count):
        total += i + tools.offset() + tools.gather(i) + Tools.fixed()
        try:
            tools.fixed()
        except TypeError:
            total += 1
    return total


OPTIONS = {"frozen": True, "slots": True}


def dataclass_options(count: int) -> int:
    total = 0
    for i in range(count):
        @dataclass(**OPTIONS)
        class Key:
            value: int

        @dataclass(order=i >= 0)
        class Rank:
            value: int

        key = Key(i)
        total += key.value + (hash(key) == hash(Key(i))) + (not hasattr(key, "__dict__"))
        total += Rank(i) < Rank(i + 1)
    return total


@dataclass
class Origin:
    first: int
    seen: list = field(default_factory=list)

    def __post_init__(self):
        self.seen.append(self.first)


def pick():
    return Origin


@dataclass
class Derived(pick()):
    second: int = 5


def dataclass_bases(count: int) -> int:
    total = 0
    for i in range(count):
        item, other = Derived(i), Derived(i, [1], 3)
        total += item.first + item.second + len(item.seen) + other.second + len(other.seen) + (item != other)
    return total


class Failure(ValueError):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code

    def __reduce__(self):
        return Failure, (self.code, self.args[0])


def exception_reduction(count: int) -> int:
    total = 0
    for i in range(count):
        copied = copy.copy(Failure(i, "late"))
        total += copied.code + len(copied.args[0])
        made, args = OSError(2, "gone", "name").__reduce__()
        total += (made is FileNotFoundError) + len(args)
        restored = ImportError("text")
        restored.__setstate__({"name": "module"})
        total += len(restored.name)
    return total


class Plain:
    def read(self, value):
        return value + 1


class Captured(Plain):
    step = 2

    def read(self, value):
        later = lambda: self.step
        return super().read(value) + later()

    def parts(self, value):
        def later():
            return self.step

        yield super().read(value)
        yield later()


def captured_receiver(count: int) -> int:
    total = 0
    item = Captured()
    for i in range(count):
        total += item.read(i) + sum(item.parts(i))
    return total


class Names(dict):
    def __class_getitem__(cls, key):
        return super().__class_getitem__(key)


KINDS = (list, dict, frozenset, enumerate)


def generic_members(count: int) -> int:
    total = 0
    for i in range(count):
        kind = KINDS[i % 4]
        subscribe = getattr(kind, "__class_getitem__")
        total += i + (subscribe(int) == kind[int]) + (Names[str].__origin__ is Names) + (i.__sizeof__() > 0)
    return total


class Request:
    speed = 0

    def __class_getitem__(cls, key):
        return SPEEDS[key]


class Fast(Request):
    speed = 1


class Slow(Request):
    speed = 2


SPEEDS = {"fast": Fast, "slow": Slow}


def subscribed_bases(count: int) -> int:
    total = 0
    for i in range(count):
        class Ping(Request["fast"]):
            pass

        class Listed(Ping["slow"]):
            pass

        total += i + Ping.speed + Listed.speed + (Listed.__bases__ == (Slow,))
    return total


CASES = {
    "python.classes.nested-names": (nested_names, 6496),
    "python.super.inherited-initializers": (inherited_initializers, 4160),
    "python.classes.definitions-in-blocks": (block_definitions, 2784),
    "python.classes.dataclass-run-time-options": (dataclass_options, 2208),
    "python.dataclasses.runtime-bases": (dataclass_bases, 2784),
    "python.classes.exception-reduction": (exception_reduction, 2912),
    "python.classes.super-captured-receiver": (captured_receiver, 4416),
    "python.classes.builtin-generic-members": (generic_members, 2208),
    "python.classes.class-getitem-bases": (subscribed_bases, 2272),
}
