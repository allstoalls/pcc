import abc
import zlib
import sys


def show(label, call):
    try:
        print(label, call())
    except Exception as e:
        print(label, type(e).__name__, e)


def options(precision=None, threshold=None, edge=None, *, legacy=None):
    options = {k: v for k, v in list(locals().items()) if v is not None}
    if legacy is not None:
        options["legacy"] = legacy
    return options


def names(a, b=2):
    c = a
    return sorted(locals()), locals()["c"]


def inner(a):
    x = 3

    def nested():
        return x, sorted(locals().items())
    return nested(), sorted(k for k in locals())


show("options", lambda: options(3, edge="x"))
show("options", lambda: options(legacy=1))
show("names", lambda: names(1))
show("inner", lambda: inner(1))


class Base(abc.ABC):
    @property
    @abc.abstractmethod
    def domain(self):
        pass

    @property
    @abc.abstractmethod
    def basis(self):
        pass

    @staticmethod
    @abc.abstractmethod
    def _add(a, b):
        pass

    @staticmethod
    @abc.abstractmethod
    def _line(a, b):
        pass

    def __init__(self, value):
        self.value = value

    def __add__(self, other):
        return self.__class__(self._add(self.value, other.value))


def add(a, b):
    return a + b


class Poly(Base):
    _add = staticmethod(add)
    _line = staticmethod(add)
    domain = [1, 2]
    basis = "x"


show("base", lambda: Base(1))
show("poly", lambda: (Poly(1) + Poly(3)).value)
show("abstract", lambda: sorted(Base.__abstractmethods__))
show("abstract", lambda: sorted(Poly.__abstractmethods__))

data = zlib.compress(b"hello hello hello")
show("zlib", lambda: zlib.decompress(memoryview(data)))
show("zlib", lambda: zlib.decompress(bytearray(data)))
show("zlib", lambda: zlib.compress(memoryview(b"abcabc")) == zlib.compress(b"abcabc"))
show("zlib", lambda: zlib.decompress("a"))
show("crc", lambda: (zlib.crc32(memoryview(b"abc")), zlib.adler32(memoryview(b"abc"))))
show("next", lambda: next([1]))
show("next", lambda: next(iter([1])))
show("items", lambda: list(zip([1, 2], "ab")))


def counter(start):
    total = start

    def add(step, *rest, scale=1):
        nonlocal total
        before = dict(locals())
        total += step * scale
        return list(before.items()), list(locals().items())
    return add(2, 3, scale=4), total


def handlers(value):
    seen = []
    for item in (1, 0, 2):
        seen.append(sorted(k for k in locals() if k != "seen"))
        try:
            10 // item
        except ZeroDivisionError as error:
            seen.append(sorted(k for k in list(locals()) if k != "seen"))
            continue
    return seen


def recursive(n):
    def down(k):
        if k == 0:
            return sorted(name for name in locals())
        return down(k - 1)
    return down(n)


def with_lambda(a):
    b = 2
    first = (lambda c: list(locals().items()) + [a, b])(3)
    a += 1
    second = (lambda c, *d: ((lambda e: list(locals().items()) + [c, a])(1), list(locals().items()), b, a))(3, 4)
    return first, second


class Holder:
    def method(self, a):
        def nested(b):
            return sorted(locals()), self.name, a
        self.name = "holder"
        return nested(1), sorted(locals())


show("counter", lambda: counter(10))
show("handlers", lambda: handlers(1))
show("recursive", lambda: recursive(2))
show("with_lambda", lambda: with_lambda(1))
show("method", lambda: Holder().method(5))


class First(Base):
    def _line(self, a, b):
        return "line"

    @property
    def domain(self):
        return "domain"
    basis = domain
    for _add in (max,):
        pass


class Second(First):
    if len("abc") == 3:
        _add = staticmethod(lambda a, b: a * b)


show("abstract first", lambda: sorted(First.__abstractmethods__))
show("first", lambda: (First(1) + First(3)).value)
show("second", lambda: (Second(2) + Second(3)).value)
