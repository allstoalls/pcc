"""functools: partial, wraps, caches, single dispatch, ordering."""
import functools
import sys
from functools import (
    Placeholder, cache, cached_property, cmp_to_key, lru_cache, partial, partialmethod, reduce,
    singledispatch, singledispatchmethod, total_ordering, update_wrapper, wraps,
)
import re as _re


def show(x):
    print(_re.sub('0x[0-9a-f]+', '0x..', str(x)))


def f(*a, **k):
    return (a, sorted(k.items()))


def err(fn):
    try:
        print('ok', fn())
    except Exception as e:
        show(type(e).__name__ + ': ' + str(e))


p = partial(f, 1, 2, x=3)
print(p(), p(4, y=5), p(x=9), p.func is f, p.args, p.keywords, type(p) is partial, isinstance(p, partial))
show(repr(p))
print(partial.__name__, partial.__module__, type(partial))
q = partial(p, 7, z=1)
print(q.func is f, q.args, q.keywords, q())


class Sub(partial):
    pass


s = Sub(f, 1)
s.attr = 5
print(s(), s.attr, isinstance(s, partial), s.__dict__, type(partial(s, 2)))
print(partial(s, 2).func is f)
show(repr(s))
P = partial(f, Placeholder, 2, Placeholder, 4)
show(repr(P))
print(P(1, 3), P(1, 3, 5), partial(P, 1)(3))
print(partial(P, Placeholder, 3)(1))
err(lambda: P(1))
err(lambda: P())
err(lambda: partial(f, Placeholder))
err(lambda: partial(f, x=Placeholder))
err(lambda: partial())
err(lambda: partial(3))
err(lambda: type(Placeholder)(1))
print(Placeholder, type(Placeholder), type(Placeholder)() is Placeholder)
err(lambda: hash(p) == hash(p))
print(p == p, p == partial(f, 1, 2, x=3), p.__dict__)
p.extra = 1
print(p.__dict__, p.extra)
import copy
c = copy.copy(p)
print(c.func is f, c.args, c.keywords, c.extra, c())
made, args, state = p.__reduce__()
print(made is partial, args == (f,), state == (f, (1, 2), {'x': 3}, {'extra': 1}))


class C:

    def m(self, *a, **k):
        return (type(self).__name__, a, sorted(k.items()))
    pm = partialmethod(m, 1, k=2)
    pp = partialmethod(m, Placeholder, 'second')
    ps = partialmethod(staticmethod(f), 5)
    pc = partialmethod(classmethod(f), 6)
    nested = partialmethod(pm, 9)
    part = partial(f, 'bound')


c = C()
print(c.pm(3, z=4), C.pm(c, 3), c.pp('first'), c.ps(1), c.pc(1)[0][0] is C, c.nested(8))
show(repr(C.__dict__['pm']))
print(len(c.part(1)[0]), c.part(1)[0][1] is c, c.part(1)[0][2:])
err(lambda: partialmethod())
err(lambda: partialmethod(3))
err(lambda: partialmethod(f, Placeholder))
print(reduce(lambda a, b: a + b, [1, 2, 3]), reduce(lambda a, b: a + b, [], 5), reduce(max, [1], initial=4))
err(lambda: reduce(max, []))
err(lambda: reduce(max, 3))
calls = []


@lru_cache(maxsize=2)
def g(x, y=1):
    """doc of g"""
    calls.append((x, y))
    return x + y


print(g(1), g(2), g(1), g(3), g(2), calls, g.cache_info(), g.cache_parameters(), g.__name__, g.__doc__)
print(g.__wrapped__(1))
g.cache_clear()
print(g.cache_info(), g.cache_info()._asdict(), g.cache_info()._replace(hits=9))


@lru_cache
def h(x):
    return type(x).__name__


print(h(1), h(1.0), h(True), h('a'), h.cache_info())


@lru_cache(typed=True)
def h2(x):
    return type(x).__name__


print(h2(1), h2(1.0), h2(True), h2.cache_info())
err(lambda: h2([]))
err(lambda: lru_cache(1.5))
err(lambda: lru_cache('a'))


@cache
def fib(n):
    return n if n < 2 else fib(n - 1) + fib(n - 2)


print(fib(80), fib.cache_info())


class CM:

    @lru_cache
    def m(self, a):
        return a * 2

    @cached_property
    def cp(self):
        """cp doc"""
        print('computing')
        return [1]

    def raw(self):
        return 1


x = CM()
print(x.m(3), x.m(3), CM.m.cache_info(), x.cp, x.cp is x.cp, x.__dict__, CM.cp.__doc__)
print(type(CM.cp).__name__, CM.cp.attrname)
del x.cp
print(x.cp)
x.cp = 5
print(x.cp)


class NS:
    __slots__ = ()


NS.z = cached_property(lambda self: 1)
err(lambda: NS().z)
NS.z.__set_name__(NS, 'z')
err(lambda: NS().z)


def two():

    class T:
        a = cached_property(lambda s: 1)
        b = a


err(two)


@total_ordering
class T:

    def __init__(self, v):
        self.v = v

    def __eq__(self, o):
        return self.v == o.v if isinstance(o, T) else NotImplemented

    def __lt__(self, o):
        return self.v < o.v if isinstance(o, T) else NotImplemented


print(T(1) <= T(1), T(1) > T(2), T(2) >= T(1), T(1) < T(2))
err(lambda: T(1) <= 3)
err(lambda: total_ordering(type('E', (), {})))
K = cmp_to_key(lambda a, b: (a > b) - (a < b))
print(sorted([3, 1, 2], key=K), K(1) < K(2), K(1) == K(1))
print(K(3).obj)
err(lambda: K(1) < 3)


@singledispatch
def sd(a, b=None):
    """sd doc"""
    return 'object'


@sd.register(int)
def _(a, b=None):
    return 'int'


@sd.register
def _(a: list, b=None):
    return 'list'


@sd.register
def _(a: float | str, b=None):
    return 'float|str'


import collections.abc as cabc
sd.register(cabc.Mapping, lambda a, b=None: 'mapping')
print(sd(1), sd(True), sd([]), sd('a'), sd(1.5), sd({}), sd(None), sd.dispatch(bool)(1))
print(sd.dispatch(dict) is sd.registry[cabc.Mapping], sorted((str(k) for k in sd.registry)), sd.__doc__)
print(sd.__name__)
err(lambda: sd())
err(lambda: sd.register(3))
err(lambda: sd.register(3, f))
err(lambda: sd.register(lambda x: x))


def bad(x: 3):
    pass


err(lambda: sd.register(bad))
print(type(sd.registry).__name__)


class I1(cabc.Sized):
    pass


sd2 = singledispatch(lambda x: 'o')
sd2.register(cabc.Iterable, lambda x: 'iterable')
sd2.register(cabc.Container, lambda x: 'container')
err(lambda: sd2(type('ZZ', (), {'__iter__': 1, '__contains__': 1})()))


class SM:

    @singledispatchmethod
    def m(self, a):
        """sm doc"""
        return ('object', a)

    @m.register
    def _(self, a: int):
        return ('int', a)

    @m.register(str)
    def _(self, a):
        return ('str', a)

    @singledispatchmethod
    @classmethod
    def c(cls, a):
        return (cls.__name__, 'object')

    @c.register
    @classmethod
    def _(cls, a: int):
        return (cls.__name__, 'int')

    @singledispatchmethod
    @staticmethod
    def s(a):
        return 'object'

    @s.register(int)
    @staticmethod
    def _(a):
        return 'int'


m = SM()
print(m.m(1), m.m('a'), m.m(2.5), SM.c(1), m.c('x'), SM.s(1), m.s('q'), m.m.__doc__, m.m.__name__)
show(repr(m.m))
show(repr(SM.__dict__['m']))
err(lambda: m.m())


def w(a: int) -> str:
    """w doc"""


w.tag = 1


@wraps(w)
def w2(*a):
    pass


print(w2.__name__, w2.__doc__, w2.tag, w2.__wrapped__ is w, w2.__annotations__, functools.WRAPPER_ASSIGNMENTS)
print(functools.WRAPPER_UPDATES)
print(sorted(functools.__all__))


def target(value, marker=None):
    return value


bound = functools.partial(target, marker=True)
result = bound(7)
text = bound("abc")
print(result + 1, type(result), text.upper(), len(text), hasattr(text, "func"))
