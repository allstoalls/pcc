"""type.__subclasses__(), type.mro() and __base__ of classes a program makes."""

import gc


def show(label, value):
    print(label, value)


class Base:
    pass


class First(Base):
    pass


class Second(Base):
    pass


class Third(First, Second):
    pass


def names(classes):
    return [cls.__name__ for cls in classes]


show("direct", Base.__subclasses__())
show("diamond", names(First.__subclasses__()) + names(Second.__subclasses__()))
show("none", Third.__subclasses__())
show("mro", Third.mro())
show("same", Third.mro() == list(Third.__mro__))
show("fresh list", Third.mro() is Third.mro())
show("unbound", names(type.__subclasses__(Base)) + names(type.mro(First)))
show("base", [cls.__base__ for cls in (Base, First, Third, object, bool, dict)])
show("bases", [cls.__bases__ for cls in (Base, First, Third, object, bool, dict)])
show("bool", bool in int.__subclasses__())
show("builtin mro", bool.mro())
show("lookup errors", names(LookupError.__subclasses__())[:2])
show("arithmetic errors", ArithmeticError.__subclasses__())
show("connection errors", ConnectionError.__subclasses__())
show("os errors", names(OSError.__subclasses__())[:4])


# A class made at run time counts like one of a class statement.
made = type("Made", (Base,), {"answer": 42})
show("made", names(Base.__subclasses__()))
show("made mro", made.mro())


# __subclasses__ keeps nothing alive.
def local():
    class Short(Base):
        def method(self):
            return Short

    return names(Base.__subclasses__())


show("inside", local())
gc.collect()
show("after", names(Base.__subclasses__()))
del made
gc.collect()
show("made is gone", names(Base.__subclasses__()))
kept = Base.__subclasses__()
del First, Second, Third
gc.collect()
show("kept", names(kept) + names(Base.__subclasses__()))


# A registry walks the tree with it.
class Shape:
    def __init_subclass__(cls, **options):
        super().__init_subclass__(**options)
        print("new", cls.__name__, cls in Shape.__subclasses__())


class Round(Shape):
    pass


class Circle(Round):
    pass


class Square(Shape):
    pass


def every(cls):
    for child in cls.__subclasses__():
        yield child
        yield from every(child)


show("tree", names(every(Shape)))


# A class attribute wins; an instance has neither method.
class Named:
    mro = "own"
    __subclasses__ = "own too"


show("shadowed", (Named.mro, Named.__subclasses__))
show("instance", (hasattr(Base(), "mro"), hasattr(Base(), "__subclasses__")))
show("class", (hasattr(Base, "mro"), hasattr(int, "__subclasses__")))


class Meta(type):
    def children(cls):
        return sorted(child.__name__ for child in super().__subclasses__())

    def order(cls):
        return super().mro()


class Root(metaclass=Meta):
    pass


class Leaf(Root):
    pass


show("metaclass", (Root.children(), Leaf.order()))
show("metaclass bases", (Meta.__base__, Meta.__mro__, type.mro(Meta)))

for call in (lambda: type.__subclasses__(3), lambda: type.mro("x"),
             lambda: Base.__subclasses__(1), lambda: Base.mro(1)):
    try:
        print(call())
    except TypeError as error:
        print("TypeError:", error)


# __base__ is the base whose instances the class extends.
class Mixin:
    pass


class Slotted:
    __slots__ = ("value",)


class Both(Mixin, Slotted):
    pass


class Words(Mixin, list):
    pass


class Failure(Mixin, ValueError):
    pass


show("best base", (Both.__base__, Words.__base__, Failure.__base__))
