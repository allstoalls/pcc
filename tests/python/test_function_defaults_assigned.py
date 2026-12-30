"""Calls fill in the ``__defaults__`` and ``__kwdefaults__`` that a function has now."""

from tests.python.cpython_comparison import run_both

SOURCE = '''
import gc
def f(a, b=1, *, c=2): return a, b, c
print(f.__defaults__, f.__kwdefaults__, f(0))
f.__defaults__ = (10, 20)
f.__kwdefaults__ = {"c": 30}
print(f.__defaults__, f.__kwdefaults__, f(), f(1), f(1, 2), f(1, 2, c=3), f(b=5))
g = f
print(g(1), g(), g(c=9))
f.__defaults__ = None
for call in (lambda: g(5), lambda: f(5), lambda: g(5, 6), lambda: f()):
    try: print(call())
    except TypeError as e: print("E", e)
f.__kwdefaults__ = None
try: print(g(5, 6))
except TypeError as e: print("E", e)
print(f.__defaults__, f.__kwdefaults__)
f.__defaults__ = ("x",)
del f.__defaults__
print(f.__defaults__)
for name, value in (("__defaults__", [1]), ("__kwdefaults__", (1,)), ("__defaults__", 5), ("__kwdefaults__", 5)):
    try: setattr(f, name, value)
    except TypeError as e: print("E", e)
def h(x, y): return x, y
h.__defaults__ = (7,)
k = h
print(k(1), h(2), k(1, 2))
h.__defaults__ = (5, 6, 7, 8)
print(k(), h())
class A:
    def m(self, a=1, *rest, z=3, **more): return a, rest, z, more
    @staticmethod
    def s(a=1): return a
    @classmethod
    def c(cls, a=1): return a
a = A(); bound = a.m
print(a.m(), bound())
A.m.__defaults__ = (9,)
A.m.__kwdefaults__ = {"z": 8, "other": 1}
print(a.m(), bound(), a.m(1, 2), a.m(q=1), A.m(a), A().m())
A.s.__defaults__ = (4,); print(A.s(), a.s())
A.c.__func__.__defaults__ = (6,); print(A.c(), a.c())
class D:
    live = 0
    def __init__(self, n): self.n = n; D.live += 1
    def __del__(self): D.live -= 1; print("gone", self.n)
def late(a, d=None, e=1):
    late.__defaults__ = (None, 2)
    gc.collect()
    junk = [object() for _ in range(50)]
    return d.n if d is not None else e
late.__defaults__ = (D("one"), 3)
print(late(1)); print(late(1)); print(D.live)
def swap(d=None):
    was = swap.__defaults__
    swap.__defaults__ = (D("next"),)
    was = None
    gc.collect()
    return d.n
swap.__defaults__ = (D("first"),)
print(swap()); print(swap()); swap.__defaults__ = None; print(D.live)
def outer():
    def inner(a=1): return a
    inner.__defaults__ = (2,)
    return inner
i = outer(); print(i(), outer()(5)); i.__defaults__ = (3,); print(i(), outer()())
fl = lambda x=1: x
fl.__defaults__ = (12,); print(fl())
for n in range(3):
    f.__defaults__ = (n,)
    print(f(1, c=2))
def gen(n=2): yield from range(n)
gen.__defaults__ = (3,); print(list(gen()))
print(max(f.__defaults__), D.live)
'''


def test_calls_use_the_defaults_that_a_function_was_given(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, SOURCE)
