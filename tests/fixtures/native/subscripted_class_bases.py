"""``class C(B[int])`` has the bases of ``class C(B)``, and its overrides reach B's methods."""
from typing import Generic, TypeVar, Protocol, Sequence as TSeq, Mapping as TMap
import collections.abc
T = TypeVar("T")


class Box(Generic[T]):
    def __init__(self, v):
        self.v = v

    def show(self):
        return "Box " + self.name()

    def name(self):
        return "box"


class IntBox(Box[int]):
    def name(self):
        return "int"


class Named(Protocol[T]):
    def hello(self):
        return "hello " + self.who()

    def who(self):
        return "named"


class Me(Named[int]):
    def who(self):
        return "me"


print(Box(1).show(), IntBox(2).show(), IntBox(3).v, Me().hello())


class Row(TSeq[int]):
    def __len__(self):
        return 3

    def __getitem__(self, i):
        if i >= 3: raise IndexError
        return i + 1


class Table(collections.abc.Mapping[str, int]):
    def __init__(self):
        self.d = {"a": 1}

    def __len__(self):
        return len(self.d)

    def __iter__(self):
        return iter(self.d)

    def __getitem__(self, k):
        return self.d[k]


class Fast(list[int]):
    def total(self):
        return sum(self)
print(Row().index(3), Row().count(1), list(reversed(Row())), Table().get("a"), dict(Table()), Table() == {"a": 1}, Fast([1, 2]).total(), len(Fast([1])))
