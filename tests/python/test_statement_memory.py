"""No statement or expression keeps memory, whether it ends or raises.

Each small function runs many times, and the process may not grow by more
than a megabyte. The names of those that grow are the output.
"""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

ENDING = r'''
import resource, sys
class K:
    c = 1.5
    def __init__(self): self.y = 2.25; self.n = 3; self.s = "ab"; self.l = [1.5, 2.5]; self.d = {"k": 2.5}; self.t = (1.5, "x")
    def m1(self): self.y += 1.5; self.y -= 1.5
    def m2(self, x): self.y = self.y * x + 0.5
    def m3(self, x): self.l[0] += x; self.d["k"] *= 1.0
    def m4(self): return self.y / 2 + self.n
    def m5(self): return -self.y
    def m6(self): return self.y > 1.0 and self.n < 5
    def m7(self): return abs(self.y) + min(self.y, 1.5) + max(self.l)
    @property
    def p(self): return self.y * 2.0
    def __add__(self, o): return K2(self.y + o.y)
    def __lt__(self, o): return self.y < o.y
    def __getitem__(self, i): return self.l[i] * 1.5
    def __call__(self, x): return x * 1.5
class K2:
    __slots__ = ("y",)
    def __init__(self, y): self.y = y
def f1(x): a = 1.5; a **= x; return a
def f2(x): a = 1.5; a //= x; a %= x; return a
def f3(x): a = True; a += x; return a
def f4(x): a = 2; a /= x; return a
def f5(x): a = "a"; a += str(x); return a
def f6(x): a = b"a"; a += b"cd"; a *= 2; return a
def f7(x): a = [x]; a += [x, x * 2.0]; return a
def f8(x): a = (x,); a += (x, x * 2.0); return a
def f9(x): a = {1, 2}; a |= {x}; a -= {1}; return a
def g1(x): a, b = x, x * 2.5; a, b = b, a; return a - b
def g2(x): return [i * x for i in range(3)]
def g3(x): return {i: i * x for i in range(3)}
def g4(x): return sum(i * x for i in range(3))
def g5(x): return f"{x:.2f} {x!r} {x}"
def g6(x): return "%s %d %.1f" % (x, 3, x)
def g7(x): return "{} {:>5}".format(x, 3)
def g8(x): return divmod(x, 0.5)
def g9(x): return round(x, 1) + float("1.5") + int(x)
def h1(x):
    try: return x + "a"
    except TypeError as e: return e
def h2(x):
    try: raise ValueError(x)
    except ValueError as e: return e.args[0]
def h3(x):
    try: return [1][x]
    except TypeError: return None
def h4(x):
    with open("/dev/null") as f: return f.closed
def h5(x): return (lambda y: y * x)(2.5)
def h6(x):
    def inner(y): return y + x
    return inner(1.5)
def h7(x):
    def gen():
        yield x; yield x * 2.0
    return list(gen())
def h8(x): return sorted([x, 1.5, 0.5], key=lambda v: -v)
def h9(x): return any(v > x for v in (1.0, 2.0, 3.0))
def i1(x): n = 0.0; n -= x; n *= x; return n
def i2(x):
    t = 0.0
    while t < 3.0: t += x
    return t
def i3(x):
    t = 0
    for i in range(3): t += i * x
    return t
def i4(x): return 2 ** 70 * 3 // 7
def i5(x): a = 2 ** 70; a += 1; a <<= 3; return a
def i6(x): a = x; a += 1; a *= 2; return a
def i7(x): return x if x > 1 else -x
def i8(x): return (x < 3.0) == (x > 1.0)
def i9(x): a = None; a = a or x; return a
def j1(x): d = {}; d["a"] = x; d["a"] += 1.5; return d
def j2(x): l = [x]; l[0] += 1.5; l[0] = l[0] * x; return l
def j3(x): l = [x] * 3; l[1:2] = [x * 2.0]; return l[::-1]
def j4(x): a = x; a -= 0.5; b = a; b += a; return b
def j5(x): a = 1.5; a += x; a = a * 2; a += 1; return a
def j6(x): t = 1.5; t = t + x if x else t; return t
k = K()
def o1(x): k.y = x; k.y += 1.5; return k.y
def o2(x): return (k + k).y
def o3(x): return k.p + k[0] + k(x)
def o4(x): return k < k
def o5(x): k.n += 1; k.n -= 1; return k.n
def o6(x): k.s = k.s[:2] + "c"; return len(k.s)
def o7(x): return getattr(k, "y") + getattr(k, "zz", 1.5)
def o8(x): setattr(k, "w", x * 1.5); return k.w
def o9(x): a = K2(x); a.y += 1.5; a.y *= 2; return a.y
glob = 1.5
def q1(x):
    global glob
    glob += x; glob -= x
    return glob
def q2(x):
    global glob
    glob = glob * 1.0 + x; glob = glob - x
    return glob
def qq(*a, **kw): return a[0] * kw["z"]
def q4(x): return qq(x, z=x)
def q5(x, y=2.5): return x * y
def q6(x): return q5(x) + q5(x, 1.5) + q5(y=x, x=x)
def q7(x): return q5(*(x, x)) + q5(**{"x": x})
def q8(x): return [a + b for a, b in zip([x, x], [1.5, 2.5])]
def q9(x): return [(i, v) for i, v in enumerate([x, 1.5])]
def mem(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
bad = []
def run(name, f, *a):
    for i in range(5000): f(*a)
    m = mem()
    for i in range(40000): f(*a)
    g = mem() - m
    if g > 1: bad.append(name)
for name, f in list(globals().items()):
    if len(name) == 2 and name[0] in "fghijoq" and name[1].isdigit(): run(name, f, 2.5)
run("m1", k.m1); run("m2", k.m2, 0.5); run("m3", k.m3, 1.5); run("m4", k.m4); run("m5", k.m5); run("m6", k.m6); run("m7", k.m7)
print(bad)
'''

RAISING = r'''
import resource, sys
class E(Exception): pass
class Bad:
    def __add__(self, o): raise E("add")
    def __getitem__(self, i): raise E("item")
    def __call__(self, *a): raise E("call")
    def __iter__(self): raise E("iter")
    def __eq__(self, o): raise E("eq")
    def __hash__(self): raise E("hash")
    def __bool__(self): raise E("bool")
    def __len__(self): raise E("len")
    def __str__(self): raise E("str")
    def __repr__(self): raise E("repr")
    def __index__(self): raise E("index")
    def __contains__(self, o): raise E("contains")
    def __enter__(self): raise E("enter")
    def __exit__(self, *a): raise E("exit")
    @property
    def p(self): raise E("p")
    def m(self, x): raise E("m")
B = Bad()
class K:
    def __init__(self): self.y = 2.25; self.l = [1, 2]
k = K()
def fresh(): return [1.5, 2.5, "x" * 3]
def f1(x): return fresh() + x
def f2(x): return fresh()[x]
def f3(x): return [fresh(), x[0]]
def f4(x): return {"a": fresh(), x: 1}
def f5(x): return (fresh(), x.p)
def f6(x): return x(fresh(), [1])
def f7(x): return x.m(fresh())
def f8(x): return fresh() == [x, x, x]
def f9(x): return fresh() if x else [1]
def g1(x): return f"{fresh()} {x}"
def g2(x): return "%s %s" % (fresh(), x)
def g3(x): return len(fresh()) + len(x)
def g4(x): return [fresh() for _ in x]
def g5(x): return [(fresh(), x[0]) for _ in range(3)]
def g6(x): return fresh() in x
def g7(x): return x in fresh()
def g8(x): return max(fresh(), x)
def g9(x): a = fresh(); a += x; return a
def h1(x): a = fresh(); a[0] += x; return a
def h2(x): a = fresh(); a[x] = 1; return a
def h3(x): a = {}; a[x] = fresh(); return a
def h4(x): k.y = fresh() + x; return k
def h5(x):
    for a in zip(fresh(), x): pass
def h6(x):
    with x as f: return fresh()
def h7(x):
    def g():
        yield fresh(); yield x.p
    return list(g())
def h8(x): a, b = fresh(), x.p; return a
def h9(x): a, b = fresh(); return a
def i1(x): return sorted(fresh(), key=x)
def i2(x): return fresh() and x and fresh()
def i3(x): return int("z" * 3) + x
def i4(x): return float("zz") * 2
def i5(x): return getattr(k, "zzz") + 1
def i6(x): return k.zzz
def i7(x): return {}["a" * 3]
def i8(x): return [1, 2][7]
def i9(x): return fresh().index("nope")
def j1(x): return 1.5 / 0.0
def j2(x): return 10 ** 30 // 0
def j3(x): return 1.5 + "a"
def j4(x): return fresh() < 3
def j5(x): raise E(fresh())
def j6(x):
    try: raise E(fresh())
    finally: fresh()
def j7(x):
    try: return x.p
    except ValueError: return 1
def j8(x):
    try: x.p
    except E as e: raise KeyError(fresh()) from e
def j9(x): assert x.l, fresh()
def o1(x): return fresh()[1:x]
def o2(x): return "a".join([str(3), x])
def o3(x): return "abc".split(x)
def o4(x): return int(x)
def o5(x): return dict([(fresh()[2], 1), x])
def o6(x): return set([1, x])
def o7(x): return tuple(x)
def o8(x): return q(1.5, *x)
def o9(x): return q(fresh(), **x)
def q(a, b=2): return a
def q1(x): return q()
def q2(x): return q(fresh(), 2, 3)
def q3(x): return q(fresh(), c=3)
def q4(x): return q(fresh(), fresh(), x.p)
def q5(x): return k.nomethod(fresh())
def q6(x): return K(fresh())
def q7(x): return K.nothing(fresh())
def q8(x): return lambda y: y + x.p
def q9(x): return (lambda y: y + x)(fresh())
def mem(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
bad = []
def run(name, f, a):
    def many(n):
        for i in range(n):
            try: f(a)
            except Exception: pass
    many(2000)
    m = mem()
    many(20000)
    g = mem() - m
    if g > 1: bad.append(name)
for name, f in list(globals().items()):
    if len(name) == 2 and name[0] in "fghijoq" and name[1].isdigit(): run(name, f, B)
print(bad)
'''


def test_functions_that_end(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, ENDING)


def test_functions_that_raise(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, RAISING)
