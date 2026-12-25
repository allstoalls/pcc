"""More ways to reach new_class, C.__call__ and SimpleNamespace's messages."""
import functools
import types
import weakref
from types import SimpleNamespace, new_class


class Single(type):
    made = 0

    def __call__(cls, *args, **kwds):
        Single.made += 1
        return super().__call__(*args, **kwds)


class Service(metaclass=Single):
    def __init__(self, name, *, size=1):
        self.name = name
        self.size = size


class Pair:
    def __init__(self, first, second=0):
        self.first = first
        self.second = second


def make(factory, *args, **kwds):
    return factory.__call__(*args, **kwds)


print(make(Service, "a", size=3).size, make(Pair, 1, second=2).second, Single.made)
print(Service.__call__("b").name, getattr(Pair, "__call__")(5).first, Single.made)
print(type.__call__(Service, "c").name, Single.made, Single.__call__(Service, "d").name, Single.made)
print(dict.__call__(a=1), list.__call__((1, 2)), str.__call__(5), functools.partial(Pair.__call__, 1)(2).second)
print([made.first for made in map(Pair.__call__, (1, 2))], Pair.__call__ == Pair.__call__, Pair.__call__ != Service.__call__)
for action in (lambda: Pair.__call__(), lambda: Pair.__call__(1, 2, 3), lambda: Pair.__call__(1, other=2),
               lambda: Pair(1).__call__, lambda: Pair(1)(), lambda: len.__call__([1, 2])):
    try:
        print(action())
    except Exception as error:
        print(type(error).__name__, error)


class Plugin:
    registry = {}

    def __init_subclass__(cls, /, key, **kwds):
        super().__init_subclass__(**kwds)
        Plugin.registry[key] = cls.__name__


def with_kwds(maker):
    return maker("Late", (Plugin,), dict(key="late"))


with_kwds(new_class)
new_class("Now", (Plugin,), kwds={"key": "now"}, exec_body=lambda ns: ns.update(extra=1))
functools.partial(types.new_class, "Part", kwds={"key": "part"})((Plugin,))
print(Plugin.registry)
for kwds in ({}, {"key": 1, "more": 2}, {"metaclass": Single, "key": 3}):
    try:
        print(new_class("Late", (Plugin,), kwds).__name__, sorted(kwds, key=str))
    except TypeError as error:
        print(error)
print(new_class("Keep", (list[int],)).__orig_bases__, new_class("Keep", (list[int],)).__bases__)


def fields(space):
    return space.x


space = SimpleNamespace(y=1)
for action in (lambda: fields(space), lambda: weakref.ref(space), lambda: iter(space), lambda: 1 in space,
               lambda: int(space), lambda: -space, lambda: space.y.z, lambda: setattr(space, 1, 2),
               lambda: SimpleNamespace.missing, lambda: SimpleNamespace.__call__(5), lambda: vars(space),
               lambda: space @ space, lambda: "%d" % space, lambda: format(space, "x"), lambda: {space: 1}):
    try:
        print(action())
    except Exception as error:
        print(type(error).__name__, error)
