import abc
import copy


class Sized(property):
    """doc of Sized"""


class Loud(property):
    extra = 7

    def __init__(self, fget=None, fset=None, fdel=None, doc=None, *, tag="none"):
        super().__init__(fget, fset, fdel, doc)
        self.tag = tag

    def __get__(self, instance, owner=None):
        if instance is None:
            return self
        return ("loud", super().__get__(instance, owner))

    def __set__(self, instance, value):
        print("set", value)
        super().__set__(instance, value * 2)


def size(self):
    "the size"
    return self._size


class Box:
    _size = 3
    size = Sized(size)
    plain = Sized()

    @Sized
    def area(self):
        """the area"""
        return self._size ** 2

    @area.setter
    def area(self, value):
        self._size = value

    @area.deleter
    def area(self):
        print("deleted")

    @Loud
    def loud(self):
        return self._size

    @loud.setter
    def loud(self, value):
        self._size = value


class Small(Box):
    _size = 1


def show(call, *arguments):
    try:
        print(call(*arguments))
    except Exception as error:
        print(type(error).__name__, error)


print(Sized.__mro__, Sized.__bases__, issubclass(Sized, property), Sized.__doc__, Loud.__doc__)
box = Box()
print(box.size, box.area, box.loud, Small().area, Small().loud)
box.area = 5
print(box.area, box._size)
box.loud = 6
print(box.area, box._size, box.loud)
del box.area
raw = Box.__dict__["area"]
print(type(raw), isinstance(raw, property), isinstance(raw, Sized), raw is Box.area, raw.__doc__, raw.__name__)
print(raw.fget(box), raw.fset.__name__, raw.fdel.__name__, raw.__isabstractmethod__, raw.__dict__)
print(Box.size.__doc__, Box.plain.__doc__, Box.loud.tag, Box.loud.extra, type(Box.loud), Box.loud.__dict__)
show(lambda: box.plain)
show(setattr, box, "size", 1)
show(delattr, box, "loud")
show(lambda: raw.__get__(box), )
show(lambda: raw.__get__(None, Box) is raw)
show(lambda: raw.__get__(None))
show(lambda: raw.__get__())
show(lambda: raw.__get__(box, Box, 3))
show(lambda: raw.__set__(box))
show(lambda: property.__get__(raw, box))
show(lambda: property.getter(raw, size).fget is size)
show(lambda: type(raw.getter(size)))
show(lambda: raw.getter(size).__doc__)
show(lambda: Sized(size, doc="own").setter(size).__doc__)
show(lambda: Sized(1, 2, 3, 4, 5))
show(lambda: Sized(wrong=1))
show(lambda: Sized(fget=size, doc="named").__doc__)
raw.note = "kept"
print(raw.note, raw.__dict__, hasattr(raw, "missing"))
show(lambda: raw.missing)
for name in ("__get__", "__set__", "__delete__", "__init__", "__set_name__", "getter", "setter", "deleter", "fget",
             "fset", "fdel", "__name__", "__isabstractmethod__"):
    print(name, getattr(Sized, name), getattr(property, name) is getattr(Sized, name), hasattr(raw, name))
made = type("Made", (property,), {"kind": "dynamic"})
print(made.__mro__, made(size).fget is size, made(size).kind, isinstance(made(size), property))


class Base(abc.ABC):
    @Sized
    @abc.abstractmethod
    def need(self):
        "needed"

    @classmethod
    @abc.abstractmethod
    def make(cls):
        "make one"


print(sorted(Base.__abstractmethods__), type(Base.__dict__["need"]), repr(Base.__dict__["make"])[:28])
show(Base)


class Traced(classmethod):
    def __get__(self, instance, owner=None):
        bound = super().__get__(instance, owner)
        return lambda *a: ("traced", bound(*a))


class Free(staticmethod):
    def twice(self, x):
        return self(self(x))


class Plain(classmethod):
    pass


class Kit:
    @Traced
    def one(cls, x):
        return cls.__name__, x

    @Free
    def add(x):
        "add one"
        return x + 1

    @Plain
    def two(cls):
        return cls


print(Kit.one(1), Kit().one(2), Kit.add(3), Kit().add(4), Kit.__dict__["add"].twice(5), Kit.two(), Kit().two())
free = Kit.__dict__["add"]
print(type(free), free.__name__, free.__doc__, free.__qualname__, free.__module__, free.__func__ is free.__wrapped__)
print(repr(free)[:32], repr(Kit.__dict__["two"])[:30], isinstance(free, staticmethod), Free.__mro__, Plain.__mro__)
print(free.__isabstractmethod__, sorted(free.__dict__))
show(Free)
show(Free, 1, 2)
print(callable(free), callable(Kit.__dict__["two"]), hasattr(Plain, "__call__"))
empty = Sized.__new__(Sized)
print(empty.fget, empty.fset)


class Named(property):
    def __set_name__(self, owner, name):
        self.where = owner.__name__ + "." + name


class Holder:
    x = Named(lambda self: 1)

    @Named
    def y(self):
        return 2


print(Holder.x.where, Holder.y.where, Holder().x + Holder().y)


class Kept(classmethod):
    def __init__(self, function):
        self.seen = function.__name__


class Numbered(classmethod):
    def __new__(cls, function, number):
        made = super().__new__(cls, function)
        made.number = number
        return made

    def __init__(self, function, number):
        super().__init__(function)


print(Kept(size).__func__ is size, Kept(size).seen, sorted(Kept(size).__dict__))
print(Numbered(size, 3).number, Numbered(size, 3).__func__ is size)
for call in (lambda: classmethod(), lambda: staticmethod(1, 2), lambda: classmethod(f=2), lambda: staticmethod(f=2),
             lambda: Plain(size, f=2), lambda: classmethod.__new__(Sized, size), lambda: classmethod.__new__(int, size),
             lambda: staticmethod.__new__(3, size), lambda: object.__new__(Plain), lambda: object.__new__(Numbered),
             lambda: object.__new__(Sized), lambda: property.__new__(Sized, 1, 2, 3, 4, 5, a=3).fget,
             lambda: property.__new__(property, 1).fget, lambda: property.__new__(Plain, 1),
             lambda: classmethod.__init__(3, 4), lambda: type("Both", (property, list), {}),
             lambda: type("Two", (staticmethod, classmethod), {})):
    show(call)
late = Sized()
late.__init__(size)
print(late.fget is size, late.__doc__)
exact = classmethod(size)
exact.__init__(max)
print(exact.__func__, exact.__name__, exact.__init__.__name__)
exact = property(size)
exact.__init__(max, doc="other")
print(exact.fget, exact.fset, exact.__doc__)
print(exact.getter(size).__doc__, property(size).getter(max).fget, property(size).setter(max).__doc__)
print(sorted(property.__dict__) == sorted(set(dir(property)) - (set(dir(object)) - set(property.__dict__))))
