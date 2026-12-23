"""The __slots__ of a base stay out of the __dict__ of a class below it."""

import copy


class Point:
    __slots__ = ("x", "__secret")

    def __init__(self, x):
        self.x = x
        self.__secret = x * 2

    def secret(self):
        return self.__secret


class Open(Point):
    pass


class Named(Point):
    def __init__(self, x, name):
        super().__init__(x)
        self.name = name

    def rename(self, name):
        self.name = name

    def move(self, x):
        self.x = x


class Deeper(Named):
    def __init__(self, x, name):
        super().__init__(x, name)
        self.level = 3


class Plain:
    def __init__(self):
        self.plain = 1


class Joined(Point, Plain):
    def __init__(self):
        Point.__init__(self, 7)
        Plain.__init__(self)


def attempt(label, call):
    try:
        print(label, "->", call())
    except Exception as error:
        print(label, "!!", type(error).__name__, error)


for value in (Open(1), Named(2, "two"), Deeper(3, "three"), Joined()):
    value.extra = "e"
    print(type(value).__name__, vars(value), value.x, value.secret(), value.__dict__ is vars(value))
    # Stores and deletions after the dict was read go to the same places.
    value.x = 10
    value.other = 5
    print(vars(value), value.x, "x" in vars(value), hasattr(value, "x"))
    vars(value)["x"] = "shadow"
    print(value.x, vars(value)["x"])
    del vars(value)["x"]
    del value.x
    attempt("unset", lambda: value.x)
    attempt("delete again", lambda: delattr(value, "x"))
    value.x = 11
    print(value.x, value.secret())

named = Named(4, "four")
print(vars(named))
named.rename("vier")
named.move(44)
print(vars(named), named.x, named.name)
for twin in (copy.copy(named), copy.deepcopy(named)):
    print(type(twin).__name__, vars(twin), twin.x, twin.secret(), twin is named)
named.__dict__ = {"name": "new", "more": 1}
print(vars(named), named.x, named.name, named.secret())
named.__dict__.clear()
attempt("cleared", lambda: named.name)
print(named.x)
print(sorted(name for name in dir(Named(1, "n")) if not name.startswith("__")))
attempt("no dict", lambda: vars(Point(1)))
attempt("no attribute", lambda: setattr(Point(1), "y", 2))
