"""``__slots__`` puts a descriptor for each name in the class (Data model
3.3.2.4), which reads, stores and deletes the slot of an instance."""


def report(call):
    try:
        print(call())
    except (AttributeError, TypeError) as error:
        print(type(error).__name__, error)


class Point:
    __slots__ = ("x", "_y", "__z")

    def __init__(self):
        self.x = 1


class Moved(Point):
    pass


class Scaled(Point):
    @property
    def x(self):
        return Point.x.__get__(self) * 10

    @x.setter
    def x(self, value):
        Point.x.__set__(self, value + 1)


print(Point.x, type(Point.x).__name__, Point.x.__name__, Point.x.__qualname__, Point.x.__objclass__, Point.x.__doc__)
print(Moved.x is Point.x, Point.x is Point.x, Moved().x, Scaled().x)
print(hasattr(Point, "_y"), hasattr(Point, "_Point__z"), hasattr(Point, "missing"))
report(lambda: Point.x.__get__(3))
report(lambda: Point.x.__get__(None))
report(lambda: Point.x.__get__(None, Point) is Point.x)
report(lambda: Point.x.__get__())
report(lambda: Point._y.__get__(Point()))
report(lambda: Point.x.__set__(object(), 1))
report(lambda: Point.x.__set__(Point()))
report(lambda: Point.x.__delete__(Point()))
report(lambda: Point._y.__delete__(Point()))
report(lambda: Point()._y)
print(sorted(name for name in vars(Point) if not name.startswith("__")))
print(sorted(name for name in dir(Moved) if not name.startswith("__")))

point = Point()
Point.x.__set__(point, 4)
Point._y.__set__(point, "y")
print(point.x, point._y, getattr(point, "x"), Point.__dict__["x"].__get__(point))
Point.x.__delete__(point)
print(hasattr(point, "x"), point._y)
moved = Moved()
moved.w = 2
Point.x.__set__(moved, 7)
print(moved.x, moved.w, moved.__dict__)


class Texts:
    __slots__ = {"a": "the first", "b": None}


print(Texts.a.__doc__, Texts.__slots__, Texts.b)


class One:
    __slots__ = "one"


class Open:
    __slots__ = ("a", "__weakref__", "__dict__")


opened = Open()
opened.a = 1
opened.q = 2
print(One.one, opened.a, opened.__dict__, Open.a)

names = ["a", "b"]


class Named:
    __slots__ = names


class Under(Named):
    pass


under = Under()
under.a = 3
under.c = 2
print(Under.a is Named.a, under.__dict__, Named.a.__get__(under))
Named.other = 9
print(under.other, "a" in vars(Named))


class Weak:
    __slots__ = ("plain", "__weakref__", "__dict__")


print([name for name in dir(Weak()) if name not in dir(object)])


class Pair(tuple):
    __slots__ = ("label",)


pair = Pair((1, 2))
pair.label = "p"
print(pair, pair.label, Pair.label.__name__, hasattr(pair, "__dict__"))
for base in (tuple, int, bytes, str, list, dict, type):
    try:
        type("Slotted", (base,), {"__slots__": ("x",)})
        print(base.__name__, "ok")
    except TypeError as error:
        print(base.__name__, error)
