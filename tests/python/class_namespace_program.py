"""A class body reads and changes its own namespace (Language Reference 4.2)."""
import abc
from typing import Generic, TypeVar


class Named:
    print(__qualname__, __module__)

    class Inner:
        print(__qualname__)

        def method(self):
            return None

    __qualname__ = "Renamed"


print(Named.__qualname__, Named.__name__, Named.Inner.method.__qualname__)


class Written:
    for name in ("p", "q"):
        locals()[name] = name * 2
    exec("total = p + q")
    size = eval("len(total)")
    kept = 1
    del kept
    print(sorted(k for k in locals() if not k.startswith("__")))
    print([k for k in dir() if not k.startswith("__")], vars() is locals())


print(Written.p, Written.q, Written.total, Written.size, Written.name, hasattr(Written, "kept"))


def make():
    outer = 3

    class Local:
        first = outer
        print(__qualname__, "first" in locals(), len([k for k in locals()]))

        def method(self):
            return outer, __class__ is type(self)

    return Local


print(make()().method())


def refused(make_class):
    try:
        make_class()
    except (TypeError, ValueError) as error:
        print(type(error).__name__, error)


def not_a_name():
    class Slots:
        __slots__ = ("1x",)


def on_int():
    class Slots(int):
        __slots__ = ("x",)


def class_variable():
    class Slots:
        __slots__ = ("x",)
        x = 1


def dict_twice():
    class Slots:
        __slots__ = ("__dict__", "__dict__")


for attempt in (not_a_name, on_int, class_variable, dict_twice):
    refused(attempt)

T = TypeVar("T")
names = ["a", "b"]


class Computed:
    __slots__ = [name for name in names]


class WithDict:
    __slots__ = ("a", "__dict__")


class Parameterized(Generic[T]):
    __slots__ = ("a",)


class Abstract(abc.ABC):
    __slots__ = ("a",)


class Plain(Computed):
    pass


item = WithDict()
item.a, item.c = 1, 2
print(item.__dict__, item.a)
print([hasattr(cls(), "__dict__") for cls in (Computed, WithDict, Parameterized, Abstract, Plain)])
try:
    Computed().c = 1
except AttributeError as error:
    print(error)
