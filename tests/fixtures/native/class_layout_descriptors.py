"""The descriptors a class has for its instances' __dict__ and __weakref__, and those of the numbers' attributes."""

import dataclasses
import inspect
import weakref
from typing import Generic, NamedTuple, TypeVar

LAYOUT = ("__dict__", "__weakref__")


class Base:
    """A base class."""
    size = 3

    def __init__(self):
        self.name = "one"


class Derived(Base):
    __slots__ = ("extra",)


class Slotted:
    __slots__ = ("a",)


class Child(Slotted):
    pass


class WithDict:
    __slots__ = ("__dict__",)


class WithWeakref:
    __slots__ = ("b", "__weakref__")


class WeakChild(WithWeakref):
    pass


class Both(Slotted, Base):
    pass


class BothSlotted(Slotted, Base):
    __slots__ = ()


class Listed(list):
    pass


class Counted(int):
    pass


class Error(ValueError):
    pass


class SlottedError(ValueError):
    __slots__ = ("a",)


class Meta(type):
    seen = []

    def __init__(cls, name, bases, namespace):
        super().__init__(name, bases, namespace)
        Meta.seen.append([name for name in LAYOUT if name in namespace])


class Made(metaclass=Meta):
    pass


class Pair(NamedTuple):
    left: int
    right: int


T = TypeVar("T")


class Box(Generic[T]):
    pass


@dataclasses.dataclass(slots=True)
class Point:
    x: int = 0


@dataclasses.dataclass
class OpenPoint:
    x: int = 0


def report(label, call):
    try:
        print(label, call())
    except Exception as error:
        print(label, type(error).__name__, error)


for cls in (Base, Derived, Slotted, Child, WithDict, WithWeakref, WeakChild, Both, BothSlotted, Listed, Counted, Error,
            SlottedError, Meta, Made, Pair, Box, Point, OpenPoint):
    print(cls.__name__, [name for name in LAYOUT if name in vars(cls)], [name for name in LAYOUT if name in dir(cls)])
print(Meta.seen)

for name in LAYOUT:
    found = vars(Base)[name]
    print(found, type(found).__name__, found.__doc__, found.__name__, found.__qualname__, found.__objclass__ is object)
    print(inspect.isgetsetdescriptor(found), inspect.isdatadescriptor(found))
print(Base.__weakref__ is vars(Base)["__weakref__"], Derived.__weakref__ is Base.__weakref__)

# An instance keeps answering for itself after its class was read.
base = Base()
print(vars(Base)["__dict__"].__get__(base) is base.__dict__, base.__dict__, base.__weakref__)
print(vars(Base)["__weakref__"].__get__(base))
reference = weakref.ref(base)
print(base.__weakref__ is reference, vars(Base)["__weakref__"].__get__(base) is reference)
base.other = 2
print(vars(base), base.size, inspect.getattr_static(base, "name"), inspect.getattr_static(base, "size"))
report("no weakref", lambda: Slotted().__weakref__)
report("no dict", lambda: Slotted().__dict__)

# The view of a namespace is live.
view = vars(Base)
Base.later = 5
print(view["later"], "later" in Base.__dict__)
del Base.later
print("later" in view)
copy = type("Copy", (), {name: value for name, value in vars(Base).items() if name not in LAYOUT})
print(copy.size, [name for name in LAYOUT if name in vars(copy)], vars(copy()))

kinds = {one.name: one.kind + " of " + one.defining_class.__name__ for one in inspect.classify_class_attrs(Derived)}
print({name: kinds[name] for name in LAYOUT + ("extra", "size", "__init__")})


# A base's property and a slot of the same name.
class Named:
    @property
    def title(self):
        return "property"


class Titled(Named):
    __slots__ = ("title",)


class Retitled(Titled):
    title = property(lambda self: "again")


titled = Titled()
titled.title = "slot"
print(titled.title, Titled.title, type(Named.title).__name__, type(Retitled.title).__name__, Retitled().title)

for cls, name in ((int, "real"), (int, "denominator"), (float, "imag"), (complex, "real"), (memoryview, "nbytes"),
                  (range, "start"), (slice, "stop")):
    found = vars(cls)[name]
    print(found, type(found).__name__, found.__name__, repr(found.__doc__), getattr(cls, name) is found)
print(int.real.__get__(5), int.numerator.__get__(True), float.real.__get__(2.5), complex.imag.__get__(1 + 2j),
      range.stop.__get__(range(4)), slice.step.__get__(slice(1, 2, 3)), memoryview.nbytes.__get__(memoryview(b"abc")))
report("set", lambda: int.real.__set__(3, 4))
report("other", lambda: int.real.__get__("text"))


class Real(int):
    @property
    def real(self):
        return "mine"


print(Real(3).real, type(Real.real).__name__, Real(3).imag, type(Real.imag).__name__, Counted(4).real)

for cls in (int, float, bool, str, bytes, tuple, list, dict, set, frozenset, object, type, bytearray, memoryview,
            range, slice, property, ValueError):
    print(cls.__name__, cls.__new__.__doc__, cls.__new__.__text_signature__)
for cls in (int, float, str, bytes, tuple, list, dict, set, frozenset, object, type, bytearray, memoryview, property,
            ValueError):
    print(cls.__new__.__qualname__, cls.__new__.__self__ is cls, inspect.signature(cls.__new__))
print("__sizeof__" in vars(int), int.__sizeof__.__doc__, int.__sizeof__.__qualname__, (5).__sizeof__() > 0)
print(type.__name__, vars(type)["__name__"].__doc__, vars(type(report))["__qualname__"].__doc__, OSError.errno.__doc__)
