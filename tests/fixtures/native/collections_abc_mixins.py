"""The mixin methods and the registry of collections.abc."""
import collections.abc
from abc import ABC, ABCMeta, abstractmethod
from collections.abc import (
    AsyncGenerator, Callable, Coroutine, Generator, Hashable, ItemsView, Iterable,
    Iterator, KeysView, Mapping, MappingView, MutableMapping, MutableSequence,
    MutableSet, Sequence, Set, Sized, ValuesView,
)


def attempt(call, *args):
    try:
        return call(*args)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


class Bag(Set):
    def __init__(self, items=()):
        self.items = []
        for item in items:
            if item not in self.items:
                self.items.append(item)

    def __contains__(self, value):
        return value in self.items

    def __iter__(self):
        return iter(self.items)

    def __len__(self):
        return len(self.items)

    def __repr__(self):
        return "Bag" + str(self.items)


class Changing(Bag, MutableSet):
    def add(self, value):
        if value not in self.items:
            self.items.append(value)

    def discard(self, value):
        if value in self.items:
            self.items.remove(value)


a, b = Bag("abc"), Bag("bcd")
print(a & b, a | b, a - b, a ^ b, a < b, a <= a, a == Bag("cba"), a > Bag("ab"), a >= b, a != b)
print(a & "ab", a | ["z"], a.isdisjoint(b), a.isdisjoint("xy"), {"a", "x"} & a, {"a", "b", "c"} == a)
print(a._hash() == hash(frozenset("abc")), attempt(hash, a), attempt(lambda: a & 3), isinstance(a, Hashable))
c = Changing("abc")
c |= "de"
c &= Bag("acde")
c -= "e"
c ^= "dz"
c.remove("a")
print(c, attempt(c.remove, "q"), c.pop(), c, len(c), c.clear(), c, attempt(c.pop))


class Table(MutableMapping):
    def __init__(self, *args, **kwds):
        self.data = {}
        self.update(*args, **kwds)

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value

    def __delitem__(self, key):
        del self.data[key]

    def __iter__(self):
        return iter(self.data)

    def __len__(self):
        return len(self.data)

    def __repr__(self):
        return "Table" + str(self.data)


t = Table({"a": 1}, b=2)
print(t, t.keys(), t.values(), t.items(), len(t.keys()), "a" in t.keys(), ("a", 1) in t.items(), 2 in t.values())
print(t.keys() & {"a", "q"}, t.keys() | ["z"] == {"a", "b", "z"}, t.items() - {("a", 1)}, sorted(t.keys() ^ {"a"}))
print(t == {"a": 1, "b": 2}, t == Table(a=1), t != 3, t.get("a"), t.get("z"), t.get("z", 5), "z" in t)
print(t.pop("a"), t.pop("a", None), attempt(t.pop, "a"), t.setdefault("c", 3), t.setdefault("c", 4), t)
t.update([("d", 4)], e=5)
print(t, t.popitem(), list(t), dict(t), {**t}, attempt(reversed, t), attempt(hash, t))
t.clear()
print(t, attempt(t.popitem), isinstance(t.keys(), KeysView), isinstance({}.items(), ItemsView))


class Row(MutableSequence):
    def __init__(self, items=()):
        self.items = list(items)

    def __getitem__(self, index):
        return self.items[index]

    def __setitem__(self, index, value):
        self.items[index] = value

    def __delitem__(self, index):
        del self.items[index]

    def __len__(self):
        return len(self.items)

    def insert(self, index, value):
        self.items.insert(index, value)


r = Row("abca")
print(list(r), list(reversed(r)), "c" in r, r.index("a"), r.index("a", 1), r.index("a", -1), r.count("a"))
print(attempt(r.index, "a", 1, 3), attempt(r.index, "z"), r.pop(), r.pop(0), list(r))
r.append("d")
r.extend("ef")
r.reverse()
r += ["g"]
r.remove("d")
r.extend(r)
print(list(r), r.clear(), list(r), attempt(r.pop))


class Count(Generator):
    def __init__(self, stop):
        self.value = 0
        self.stop = stop

    def send(self, value):
        if value is not None:
            self.value = value
        if self.value >= self.stop:
            raise StopIteration("done")
        self.value += 1
        return self.value

    def throw(self, typ, val=None, tb=None):
        return super().throw(typ, val, tb)


g = Count(5)
print(next(g), g.send(3), list(g), g.close(), attempt(g.throw, ValueError("thrown")), iter(g) is g)


# What a class accepts by registration, by its methods, and by its own rule.
class Shape(metaclass=ABCMeta):
    @abstractmethod
    def area(self):
        return 0


class Square:
    pass


class Small(Square):
    pass


print(isinstance(Square(), Shape), Shape.register(Square) is Square, isinstance(Square(), Shape), issubclass(Small, Shape))


@Shape.register
class Circle:
    pass


print(issubclass(Circle, Shape), attempt(Shape), attempt(Shape.register, 3), attempt(lambda: Circle.register))


class Solid(Shape):
    pass


Solid.register(int)
print(isinstance(3, Shape), isinstance(3, Solid), isinstance("a", Shape))
print(attempt(Solid.register, Shape))


class Quacks(ABC):
    @classmethod
    def __subclasshook__(cls, other):
        if cls is Quacks:
            return any("quack" in vars(base) for base in other.__mro__) or NotImplemented
        return NotImplemented


class Duck:
    def quack(self):
        return "quack"


print(isinstance(Duck(), Quacks), isinstance(3, Quacks), issubclass(Duck, (int, Quacks)))
MutableSequence.register(Square)
print(isinstance(Square(), Sequence), isinstance(Square(), collections.abc.Reversible), isinstance(Square(), (int, Iterable)))


def describe(value):
    if isinstance(value, Mapping):
        return "mapping " + str(sorted(value.items()))
    if isinstance(value, str):
        return "text " + value
    if isinstance(value, Sequence):
        return "sequence " + str(len(value)) + " " + str(value[0])
    if isinstance(value, (Set, Iterator)):
        return "items " + str(sorted(value))
    if isinstance(value, Callable):
        return "call " + str(value())
    if isinstance(value, collections.abc.Hashable):
        return "hashable " + str(value)
    return "other"


print([describe(v) for v in ({"a": 1}, Table(b=2), "ab", [4, 5], (6,), range(7, 9), {3}, iter([1]), lambda: 8, 9, None)])


def total(numbers: Iterable[int], names: Mapping[str, int], call: "Callable[[int], int]", row: Sequence[int]) -> int:
    result = sum(numbers) + len(names) + call(1) + row[0]
    for name, value in names.items():
        result += value
    for key in names.keys():
        result += len(key)
    return result


print(total([1, 2], {"a": 1}, lambda x: x + 1, (5,)), total({3}, Table(bc=2), abs, Row([6])))
print(Sequence[int], Callable[[int, str], bool], Callable[..., int], Callable[[], int], Mapping[str, int].__origin__ is Mapping)


class Ints(Sequence[int]):
    def __len__(self):
        return 3

    def __getitem__(self, index):
        if index >= 3:
            raise IndexError(index)
        return index * 10


print(list(Ints()), Ints().index(20), 10 in Ints(), Ints.__mro__[1] is Sequence, attempt(Sequence), attempt(Sized))
