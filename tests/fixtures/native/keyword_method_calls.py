"""Calls of methods with keywords whose values are expressions.

Python loads the method before it evaluates an argument and reads the defaults
of the function when it calls it, whatever the arguments did meanwhile.
"""
import gc
import weakref


class Base:
    unit = "b"

    def __init__(self, n):
        self.n = n

    def put(self, a, b=1, *, c=2):
        return self.n, a, b, c

    def rest(self, a, *more, c=0, **others):
        return self.n, a, more, c, sorted(others.items())

    def only(self, a, /, **others):
        return self.n, a, sorted(others.items())

    def add(self, item, twice=False):
        return self.n, "add", item, twice

    def update(self, other=None, **more):
        return self.n, "update", other, sorted(more.items())

    def split(self, sep=None, maxsplit=-1):
        return self.n, "split", sep, maxsplit

    def pop(self, index=-1):
        return self.n, "pop", index

    def sort(self, key=None, reverse=False):
        return self.n, "sort", key, reverse

    def get(self, key, default=None):
        return self.n, "get", key, default

    def __call__(self, a, b=3):
        return self.n, "call", a, b

    def __hidden(self, a, b=4):
        return self.n, "hidden", a, b

    def reach(self, i):
        return self.__hidden(i + 1, b=i + 2), self.__hidden(a=i + 3)

    @classmethod
    def made(cls, a, b=1, *, c=2):
        return cls.__name__, cls.unit, a, b, c

    @classmethod
    def gathered(cls, *more, **others):
        return cls.__name__, more, sorted(others.items())

    @classmethod
    def raises(cls, a):
        raise LookupError(cls.__name__, a)

    @classmethod
    def words(cls, a, b=0):
        yield cls.__name__
        yield a
        yield b

    @staticmethod
    def still(a, b=1, *, c=2):
        return a, b, c

    @property
    def chosen(self):
        return self.put


class Child(Base):
    unit = "c"

    def put(self, a, b=10, *, c=20):
        return "child", super().put(a=a + 1, b=b + 1, c=c + 1)

    @classmethod
    def made(cls, a, b=10, *, c=20):
        return "child", super().made(a=a + 1, b=b + 1, c=c + 1)


class Callable:
    def __init__(self, name):
        self.name = name

    def __call__(self, *args, **kwargs):
        return self.name, args, sorted(kwargs.items())


class Members:
    called = Callable("member")
    upper = str.upper
    text = classmethod(Callable("class"))
    size = staticmethod(len)


def shapes(k, i):
    print(k.put(a=i + 1), k.put(i + 1, b=i + 2), k.put(c=i + 3, b=i + 2, a=i + 1), k.put(a=i, c=i))
    print(k.made(a=i + 1), k.made(i + 1, b=i + 2), k.made(c=i + 3, b=i + 2, a=i + 1), k.made(a=i, c=i))
    print(k.still(a=i + 1), k.still(i + 1, b=i + 2), k.still(c=i + 3, b=i + 2, a=i + 1), k.still(a=i, c=i))
    print(k.rest(i + 1, i + 2, i + 3, c=i + 4, d=i + 5), k.rest(a=i + 1, z=i + 2), k.gathered(i + 1, x=i + 2), k.gathered(x=str(i)))
    print(k.only(i + 1, a=i + 2, self=i + 3), k.chosen(a=i + 1), list(k.words(i + 1, b=i + 2)))
    print(k.reach(i), k(a=i + 1), k(i + 1, b=i + 2))


def nested(k, i):
    print(k.put(a=k.made(a=k.still(a=i + 1), b=k.put(a=i + 2)), b=k.made(i, b=i + 3)))
    print([k.made(a=j + 1, b=j) for j in range(i)], {j: k.put(j, b=j * 2)[2] for j in range(i)})


def container_names(k, i):
    print(k.add(item=i + 1), k.add(i + 1, twice=i > 0), k.update(other=i + 1), k.update(x=i + 1), k.split(sep=str(i + 1)))
    print(k.pop(index=i + 1), k.sort(key=i + 1), k.sort(key=i + 1, reverse=i > 0), k.get(key=i + 1), k.get(i + 1, default=i + 2))
    print("a b c".split(sep=" " * (i > 0) or "b", maxsplit=i + 1), "{a}-{b}".format(a=i + 1, b=i + 2))
    mapping = {"a": i}
    mapping.update(b=i + 1, c=i + 2)
    values = [3, 1, 2]
    values.sort(key=lambda value: -value, reverse=i > 1)
    print(mapping, values, int.from_bytes(b"\x01\x02", byteorder="big" if i else "little"))


def refused(k, i):
    for call in (lambda: k.put(b=i + 1), lambda: k.put(i + 1, a=i + 2), lambda: k.put(a=i + 1, d=i + 2), lambda: k.made(b=i + 1),
                 lambda: k.made(i, i, i, i, c=i + 1), lambda: k.made(i + 1, a=i), lambda: k.still(d=i + 1), lambda: k.only(a=i + 1),
                 lambda: k.nothing(a=i + 1), lambda: k.unit(a=i + 1), lambda: k.raises(a=i + 1), lambda: k.made(a=1 // (i - i)),
                 lambda: k.put(1 // (i - i), b=i), lambda: k.add(b=i + 1)):
        try:
            print(call())
        except Exception as error:
            print(type(error).__name__, error)


def members(m, i):
    print(m.called(i + 1, a=i + 2), m.called(a=i + 1), m.text(a=i + 2), m.text(i + 1, a=i + 2))
    for call in (lambda: m.size(obj=str(i + 1)), lambda: m.upper(a=i + 1)):
        try:
            print(call())
        except TypeError:
            print("TypeError")


def defaults(f, value):
    f.__defaults__ = (value,)
    f.__kwdefaults__ = {"c": value + 1}
    return value


def late_defaults(k, i):
    """The function has other defaults when it is called than when it was loaded."""
    print(k.put(defaults(Base.put, i)), k.put(a=defaults(Base.put, i + 10)), k.put(defaults(Base.put, i + 20), c=5))
    print(k.made(defaults(Base.made.__func__, i)), k.made(a=defaults(Base.made.__func__, i + 10)))
    print(k.still(a=defaults(Base.still, i + 10)), Base.put(k, a=defaults(Base.put, i + 30)))


def another(a, b=0, *, c=0):
    return "another", a, b, c


def known(o, i, last):
    """The same places each time; what the last argument does comes after the load."""
    return o.put(a=i + 1, b=last(o, i)), o.made(a=i + 1, b=last(o, i + 1)), o.still(a=i + 1, b=last(o, i + 2))


def changes():
    class Open(Base):
        pass

    def nothing(o, i):
        return i

    def own(o, i):
        o.__dict__["put"] = o.__dict__["made"] = o.__dict__["still"] = another
        return i

    def in_class(o, i):
        Open.put = lambda self, a, b: ("new put", self.n, a, b)
        Open.made = classmethod(lambda cls, a, b: ("new made", cls.__name__, a, b))
        Open.still = staticmethod(lambda a, b: ("new still", a, b))
        return i

    def other_class(o, i):
        o.__class__ = Child
        return i

    for last in (nothing, nothing, nothing, own, nothing, in_class, nothing):
        o = Open(7)
        print(last.__name__, known(o, 1, last), known(o, 2, nothing))
    o = Open(8)
    print(known(o, 1, other_class), known(o, 2, nothing))


def last_reference():
    """The call alone has the class, its method and the object at the end."""
    def made(i):
        class Short(Base):
            @classmethod
            def made(cls, a, b=None):
                gc.collect()
                return cls.__name__, a, b, cls.unit

        return Short(i), weakref.ref(Short)

    def drop(box, i):
        box.clear()
        gc.collect()
        return i

    for i in range(3):
        o, alive = made(i)
        box = [o]
        del o
        print(box[0].made(a=i + 1, b=drop(box, i)), box)
        gc.collect()
        print(alive() is None)


class Loud:
    made = 0

    def __init__(self, n):
        Loud.made += 1
        self.n = n

    def __del__(self):
        Loud.made -= 1

    def take(self, other=None, *, more=None):
        return Loud(self.n + other.n)

    @classmethod
    def build(cls, other=None, more=None):
        return cls(other.n + 1)


def temporaries(i):
    print(Loud(i).take(other=Loud(i + 1)).n, Loud(i).build(other=Loud(i + 2)).n, Loud(i).build(more=Loud(1), other=Loud(3)).n, Loud.made)
    try:
        Loud(i).take(other=Loud(i), more=1 // (i - i))
    except ZeroDivisionError:
        pass
    print(Loud.made)
    try:
        Loud(i).build(other=Loud(i), nothing=Loud(i))
    except TypeError:
        pass
    print(Loud.made)


class Kept:
    sentinel = Callable("first")
    original = sentinel

    def __new__(cls, value=sentinel, *, other=None):
        if other == "raise":
            raise ValueError(other)
        o = object.__new__(cls)
        o.value, o.other = value, other
        return o

    sentinel = Callable("second")


def constructed(i):
    """The default of a constructor is what the name had when the class was made."""
    print(Kept().value is Kept.original, Kept(other=i + 1).value.name, Kept(value=Kept.sentinel, other=str(i)).value.name)
    for call in (lambda: Kept(other="raise"), lambda: Kept(nothing=i), lambda: Kept(other=1 // (i - i)), lambda: Kept(1, 2)):
        try:
            print(call())
        except Exception as error:
            print(type(error).__name__, error)


def typed(k: Base, i: int):
    return k.put(a=i + 1), k.put(i + 1, b=i), k.made(a=i + 1), k.made(i + 1, b=i), k.still(a=i + 1), k.put(i + 1)


def produced(k, i):
    yield k.put(a=i + 1)
    yield k.made(a=i + 1, b=(yield k.still(a=i + 1)) or i)


for i in (1, 2, 3):
    for k in (Base(i), Child(i)):
        shapes(k, i)
        container_names(k, i)
        refused(k, i)
        print(typed(k, i), list(produced(k, i)))
    nested(Base(i), i)
    members(Members(), i)
    temporaries(i)
    constructed(i)
changes()
last_reference()
for i in range(3):
    late_defaults(Base(i), i)
