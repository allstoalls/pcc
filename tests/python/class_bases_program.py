"""Bases a class statement refuses, a metaclass __getattr__, frozenset subclasses."""
import copy


class P:
    pass


class Q(P):
    pass


for bases in ((P, P), (P, Q), (bool,)):
    try:
        type("Made", bases, {})
    except TypeError as error:
        print(error)

try:
    class Twice(P, P):
        pass
except TypeError as error:
    print(error)


class Meta(type):
    def __getattr__(cls, name):
        if name == "refused":
            raise AttributeError("no " + name)
        return "meta:" + name


class Answered(metaclass=Meta):
    present = 1


print(Answered.missing, Answered.present, getattr(Answered, "other"), hasattr(Answered, "refused"))
try:
    Answered().missing
except AttributeError as error:
    print(error)


class Tagged(frozenset):
    def __new__(cls, *args):
        self = super().__new__(cls, *args)
        self.count = len(args)
        return self


class Deeper(Tagged):
    pass


items = Tagged([1, 2, 3])
print(items, items.count, len(items), 2 in items, sorted(items), bool(Tagged()), Tagged())
print(hash(items) == hash(frozenset([3, 2, 1])), items == {1, 2, 3}, {1, 2, 3} == items, items != {1})
print({items: "found"}[frozenset([3, 2, 1])], {frozenset([1, 2, 3]): "too"}[items])
print(sorted(items & {1}), sorted({1, 9} | items), sorted(items - {1}), sorted({1, 9} - items), sorted(items ^ {1, 7}))
print(items <= {1, 2, 3, 4}, items < items, items >= {1}, type(items | {4}).__name__, type(items.copy()).__name__)
print(sorted(items.union([8])), items.isdisjoint({5}), items.issubset(items), sorted(frozenset.union(items, {5})))
print(isinstance(items, frozenset), isinstance(items, set), issubclass(Tagged, frozenset), Tagged.__mro__)
print(frozenset(items), sorted(set(items)), list(Tagged("z")), repr(Deeper([5])), Deeper([5]).count)
copied = copy.copy(items)
print(copied == items, type(copied).__name__, copied.count)
for attempt in (lambda: Tagged(1), lambda: frozenset.__new__(int), lambda: items.add(1), lambda: frozenset(1, 2),
                lambda: frozenset(x=1)):
    try:
        attempt()
    except (TypeError, AttributeError) as error:
        print(type(error).__name__, error)
