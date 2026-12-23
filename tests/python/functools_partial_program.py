import functools
from functools import partial
import inspect


def base(a, b=2, *, c=3):
    return (a, b, c)


def one(a, b):
    return a - b


p = partial(one, 5)
q = functools.partial(one, b=1)
r = functools.partial(base, 1, c=9)
for value in (p, q, r):
    print(type(value).__name__, value.func.__name__, value.args, value.keywords, inspect.signature(value), isinstance(value, partial))
print(p(1), q(8), r(), r(7), partial(p, 2)(), partial(p, 2).args)
try:
    partial(5)
except TypeError as error:
    print(error)
p.extra = 3
print(p.extra, callable(p))
