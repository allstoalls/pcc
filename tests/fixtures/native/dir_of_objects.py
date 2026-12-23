"""dir() of builtin values and of classes below builtin types."""

import enum


class Number(int):
    unit = "m"

    def shown(self):
        return str(int(self)) + self.unit


class Real(float):
    pass


class Text(str):
    pass


class Pair(tuple):
    pass


class Items(list):
    pass


class Bag(set):
    pass


class Table(dict):
    pass


class Raw(bytes):
    pass


class Meta(type):
    def helper(cls):
        return cls


class Made(metaclass=Meta):
    pass


class Failure(ValueError):
    code = 7


class Slotted(int):
    __slots__ = ()


class Color(int, enum.Enum):
    RED = 1


class Word(str, enum.Enum):
    HELLO = "hello"


class Level(enum.IntEnum):
    LOW = 1


def function():
    """A function."""


def generator():
    yield 1


# What a class statement of CPython 3.15 records about its source, and a
# private hook of its memoryview.
SOURCE = {"__firstlineno__", "__static_attributes__", "_from_flags"}


def show(label, value):
    names = dir(value)
    assert names == sorted(set(names)), label
    print(label, len([name for name in names if name not in SOURCE]))
    print("   ", " ".join(name for name in names if name not in SOURCE))


for cls in (Number, Real, Text, Pair, Items, Bag, Table, Raw, Meta, Made, Failure, Slotted):
    show(cls.__name__, cls)
for cls in (object, int, float, complex, bool, str, bytes, bytearray, tuple, list, dict, set,
            frozenset, type, property, staticmethod, classmethod, super, range, slice, map, filter,
            zip, enumerate, reversed, memoryview, type(None), ValueError, KeyError, OSError):
    show(cls.__name__, cls)

number = Number(3)
number.extra = 1
show("Number(3)", number)
show("Pair", Pair((1, 2)))
show("Table", Table(a=1))
show("Failure", Failure("x"))
show("type()", type("Dynamic", (int,), {"member": 1}))
show("type()()", type("Dynamic", (int,), {"member": 1})(5))
show("type() alone", type("Bare", (), {}))

function.note = 1
for value in (3, True, 1.5, 1j, "a", b"a", (1,), [1], {1: 2}, {1}, frozenset([1]), None, Ellipsis,
              NotImplemented, range(3), slice(1), function, generator(), len, [].append,
              {}.keys(), {}.values(), {}.items(), iter([1]), iter({}),
              zip(), property(), ValueError("x"), KeyError("k")):
    show(type(value).__name__, value)

for member in (Color.RED, Word.HELLO, Level.LOW):
    print(member.name, [name for name in dir(member) if not name.startswith("_")])
    print(len(set(dir(member)) - SOURCE) > 40)


class Custom(int):
    def __dir__(self):
        return ["b", "a"]


print(dir(Custom(1)), [name for name in dir(Custom) if name == "__dir__"])
