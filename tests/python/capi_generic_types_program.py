from typing import Any, TypeVar

import genericprobe
from genericprobe import Bare, Described, Plain, Table, Typed


def attempt(action, *arguments):
    try:
        return action(*arguments)
    except (TypeError, AttributeError) as error:
        return type(error).__name__ + ": " + str(error)


for origin in (Typed, Described):
    alias = origin[int]
    print(alias, type(alias).__name__, alias.__origin__ is origin, alias.__args__)
    print(origin[int, str], origin[Any], origin[...], origin[0], origin[None])
    print(alias == origin[int], alias == origin[str], hash(alias) == hash(origin[int]), type(alias()) is origin)
    print(attempt(lambda: origin[int, str, bytes]))
    print(genericprobe.item(origin, float), origin.__class_getitem__(bytes))

# A type variable stays open until the alias is subscripted.
Item = TypeVar("Item", bound=Described[Any])
print(Item.__bound__, Described[Item].__parameters__ == (Item,), Described[Item][int])


class Named(Typed):
    pass


class Marked(Described):
    pass


print(Named[int].__origin__ is Named, Marked[int].__origin__ is Marked, Marked[int].__args__, type(Marked) is type(Described))

# The subscript of the metatype comes first.
print(Table["key"], Table[0], genericprobe.item(Table, 1.5))

for refused in (Plain, Bare, Typed(), None):
    print(attempt(lambda: refused[int]), attempt(lambda: refused[0]), sep="\n")

print(genericprobe.alias(dict, (str, int)), genericprobe.alias(list, int) == list[int], genericprobe.item(list, int))

# type.__or__ makes a union, unless the metatype has its own.
for union in (Typed | int, int | Described, Typed | None, None | Bare, Typed | Described | Typed, Typed[int] | Plain):
    print(union, type(union).__name__, union.__args__)
print(Plain | Plain is Plain, Typed | int == int | Typed, hash(Typed | int) == hash(int | Typed), Table | int, None | Table)
print(isinstance(Typed(), Typed | int), isinstance(3, Described | int), isinstance("3", Described | int),
      issubclass(Named, Typed | None), issubclass(Plain, Typed | None))
for refused in (3, "Typed", Typed()):
    print(attempt(lambda: Typed | refused), attempt(lambda: refused | Bare), sep="\n")
print(attempt(lambda: Typed() | Typed()), attempt(lambda: Typed & int), sep="\n")
