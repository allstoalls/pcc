"""Type parameters and type statements in source that a program runs with exec()."""

SOURCES = [
    """\
def f[T: int, *U, **P](a: T, b=3) -> P: return T, U, P
print(f.__type_params__, f(1), f.__annotations__, f.__type_params__[0].__bound__, f.__type_params__[0].__default__)
class A[T, *Us]: 
    x: T
    def m[Q: (int, str)](self, q: Q) -> T: return Q, T
print(A.__type_params__, A.__orig_bases__, A.__mro__, A.m.__type_params__[0].__constraints__, A.__parameters__)
""",
    """\
type X[T] = list[T] | X[T]
type Y = X[int]
print(X, X.__type_params__, X.__value__.__args__[1].__args__, X[int].__args__, type(X), X.__name__)
print(X.__qualname__, X.evaluate_value(1).__args__[0])
""",
    """\
def f[T=int, *U=*tuple[int, str], **P=[int]](): pass
print([t.__default__ for t in f.__type_params__], [t.has_default() for t in f.__type_params__])
""",
    """\
type A = undefined
try: A.__value__
except NameError as e: print(e)
undefined = 4
print(A.__value__, A.evaluate_value(1))
""",
    """\
T = 'outer'
def f[T](x: T = T): return T
print(f(), f.__defaults__, f.__annotations__)
class C[T]:
    T = 5
    y: T
    def m(self): return T
print(C.T, C.__annotations__, C().m())
print(T)
""",
    """\
def deco(f): print('deco', f.__type_params__, f.__name__); return f
@deco
def f[T](a, /, b=1, *c, d=2, **e): return a, b, c, d, e
print(f(1), f(1, 2, 3, d=4, e=5), f.__kwdefaults__, f.__defaults__)
@deco
def g[T](*, d=2): return d
print(g(), g(d=3))
@deco
class K[T](dict): pass
print(K.__bases__, K.__orig_bases__, K[int])
""",
    """\
class M(type):
    def __new__(m, n, b, d, **k): print(n, [getattr(x, '__name__', x) for x in b], sorted(d), k); return super().__new__(m, n, b, d)
class A[T](metaclass=M, x=1): pass
print(A.__type_params__)
""",
    """\
class A:
    X = int
    def f[T: X](self): return T
    type Y = X
    class B[Q: X]: z = Q.__name__
print(A.f.__type_params__[0].__bound__, A.Y.__value__, A.B.__type_params__[0].__bound__, A.B.z)
print(A.f.__qualname__, A.B.__qualname__)
""",
    """\
class A:
    __P = int
    def f[__T: __P](self) -> __T: return __T
    type __Y = __P
print(sorted(k for k in A.__dict__ if 'Y' in k), A.f.__type_params__, A.f.__type_params__[0].__bound__, A().f())
""",
    """\
def outer():
    z = 1
    def f[T: z](): 
        nonlocal z
        z = 2
        return T
    type B[Q] = (z, Q)
    f()
    return f.__type_params__[0].__bound__, B.__value__
print(outer())
""",
    """\
class A[T]:
    def f(self): return __class__, super().__repr__()[:4], T
print(A().f())
class B[T](A[T]): pass
print(B.__orig_bases__, B.__parameters__, B[int].__origin__)
""",
    """\
from __future__ import annotations
def f[T: x](a: T) -> list[T]: pass
print(f.__annotations__, f.__type_params__)
class A[T]: b: T
print(A.__annotations__)
""",
    """\
async def f[T](a): return T
c = f(1)
try: c.send(None)
except StopIteration as e: print(e.value)
def g[T](): yield T
print(list(g()))
""",
    """\
def f[T](x: (y := 3)): pass
""",
    """\
def f[T: (yield)](): pass
""",
    """\
type A[T: (y := 2)] = 3
""",
    """\
class A[T]((x := int)): pass
""",
    """\
def f[T](): T = 4; return T
print(f())
def g[T]():
    global T
    T = 5
g(); print(T)
""",
    """\
def f[T]():
    nonlocal T
    T = 5
""",
    """\
def f[T, T](): pass
""",
    """\
class A[T]: 
    [T for x in (1,)]
    y = [T for x in (1,)]
print(A.y)
""",
    """\
class A:
    T = 3
    type Z[T] = [T for _ in (1,)]
    def g[Q](x=[T]): return x
print(A.Z.__value__, A.g())
""",
    """\
type Q[T: (lambda: T)] = lambda: T
print(Q.__type_params__[0].__bound__().__name__, Q.__value__().__name__)
""",
    """\
def f[T: int=str](a: T): pass
import typing
print(f.__type_params__[0].__infer_variance__, repr(f.__type_params__[0]), f.__type_params__[0].__module__)
print(f.__annotate__(1), f.__type_params__[0].evaluate_bound(1), f.__type_params__[0].evaluate_default(1))
""",
    """\
class A[T]:
    class B[U]:
        def f[V](self, x: T, y: U, z: V): return T, U, V
print(A.B().f(1, 2, 3), A.B.f.__annotations__, A.B.f.__qualname__)
""",
    """\
type = 5
print(type)
type X = int
print(X, type)
type (X)
""",
    """\
try:
    class A[T](A2): pass
except NameError as e: print(e)
def f[T](x=1/0): pass
""",
    """\
import sys
def f[T: sys._getframe().f_code.co_name](a: sys._getframe().f_code.co_name): return sys._getframe().f_code.co_qualname
print(f(1), f.__type_params__[0].__bound__, f.__annotations__)
type A[T] = sys._getframe().f_code.co_name
print(A.__value__)
""",
    """\
class A[T]: pass
print(sorted(A.__dict__.keys() - {"__parameters__", "__dict__", "__weakref__"}))
""",
    """\
class A[T](Generic): pass
""",
    """\
x: int = 3
class A[*Ts, **P, T]: pass
print(A.__parameters__, A.__orig_bases__)
""",
]


def run(source, execute=exec):
    names = {"__name__": "source"}
    try:
        execute(source, names)
    except Exception as error:
        print(type(error).__name__, error, getattr(error, "lineno", None), getattr(error, "offset", None),
              getattr(error, "end_offset", None))


if __name__ == "__main__":
    for text in SOURCES:
        print(text.splitlines()[0])
        run(text)
