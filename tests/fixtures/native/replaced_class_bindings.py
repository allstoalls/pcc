"""A class name assigned again, and a class whose ``__new__`` is assigned
after its body: every later use sees the new value."""
import functools


def same(value):
    return value


class Applied:
    def __call__(self, value):
        return value


class First:
    a = 1


First = same(First)
print(First.a, First().a, type(First()) is First)


class Second:
    a = 2


Second = Applied()(Second)
print(Second.a, Second().a)


class Third:
    a = 3


Third = [Third, 5][0]
print(Third.a, Third().a)


class Fourth:
    a = 4


def rebind():
    global Fourth
    Fourth = same(Fourth)
    return Fourth.a


print(rebind(), Fourth().a)


class Sentinel:
    def __repr__(self):
        return "<the sentinel>"


Sentinel = Sentinel()
print(Sentinel)


def announced(c):
    old = c.__new__

    def __new__(cls, *args, **kwargs):
        print("new", cls.__name__, args)
        return old(cls)

    c.__new__ = staticmethod(__new__)
    return c


class Deprecated:
    """A decorator with arguments, for classes and functions."""

    def __init__(self, message):
        self.message = message

    def __call__(self, arg, /):
        message = self.message
        if isinstance(arg, type):
            return announced(arg)
        if callable(arg):
            @functools.wraps(arg)
            def wrapper(*args, **kwargs):
                print("call", message)
                return arg(*args, **kwargs)

            return wrapper
        raise TypeError("not a class or function")


@announced
class A:
    def __init__(self, x=1):
        self.x = x


@Deprecated("t")
class B:
    def __init__(self, x=1):
        self.x = x


class C(B):
    pass


def build():
    return A(9).x


print(A(3).x, A().x, B(4).x, C(5).x, build())


@Deprecated("f")
def f():
    return 1


class Plain:
    pass


print(f(), Deprecated("g")(lambda: 2)(), Deprecated("p")(Plain) is Plain)


def tagged(old, tag):
    def __new__(cls, *args, **kwargs):
        print("new", tag, args)
        return old(cls)

    return __new__


class Base:
    def __init__(self, *args):
        print("init", args)


class Derived(Base):
    pass


Base.__new__ = staticmethod(tagged(Base.__new__, 1))
for maker in (Base, Derived):
    maker(3)


class Own:
    def __new__(cls):
        print("own")
        return object.__new__(cls)


def call(maker):
    return maker()


call(Own)
Own.__new__ = staticmethod(tagged(Own.__new__, 2))
print(type(call(Own)).__name__)
