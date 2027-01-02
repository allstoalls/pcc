"""Float expressions over fields and items, and their stores."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

PROGRAM = r'''
import math
from dataclasses import dataclass

class Body:
    def __init__(self, x, v, m):
        self.x = x; self.v = v; self.m = m
    def energy(self): return 0.5 * self.m * self.v * self.v
    def push(self, f, dt): self.v += f * dt / self.m; self.x += self.v * dt
    def scaled(self, k): return self.x * k - self.v * k
def advance(bodies, dt, n):
    for _ in range(n):
        for b in bodies:
            for c in bodies:
                if b is not c:
                    d = b.x - c.x
                    b.v -= d * c.m * dt
        for b in bodies: b.x += dt * b.v
bodies = [Body(float(i), 0.0, 1.0 + i) for i in range(4)]
advance(bodies, 0.01, 50)
print([(b.x, b.v) for b in bodies])
for b in bodies: b.push(0.25, 0.5)
print([b.energy() for b in bodies], [b.scaled(2.0) for b in bodies], [b.scaled(3) for b in bodies])

def dot(x, y):
    total = 0.0
    for i in range(len(x)): total += x[i] * y[i]
    return total
def scale(x, k):
    for i in range(len(x)): x[i] = x[i] * k
def shift(x, k):
    for i in range(len(x)): x[i] -= k * x[0]
def product(a, b):
    n = len(a); m = len(b[0])
    out = [[0.0] * m for _ in range(n)]
    for i in range(n):
        for j in range(m):
            for k in range(len(b)): out[i][j] += a[i][k] * b[k][j]
    return out
v = [1.5, -2.25, 1e300, 0.0, -0.0]
print(dot(v, v), dot((1.5, 2.5), [2.0, 4.0]), dot([1, 2], [3, 4]), dot([2 ** 70, 0.5], [2, 2]), dot([True, 1.5], [2.5, 1]))
scale(v, 2.0); print(v); scale(v, 1e10); print(v)
w = [1.5, 2.5]; scale(w, 3); print(w); shift(w, 0.5); print(w)
n = [1, 2, 3]; scale(n, 2); print(n); scale(n, 0.5); print(n)
print(product([[1.0, 2.0], [3.0, 4.0]], [[0.5, 1.5, 2.5], [1.0, 2.0, 3.0]]))
t = ["a", "b"]; scale(t, 3); print(t)
for bad in ((dot, (["a"], [1.5])), (dot, ([1.5], ["a"])), (dot, ([1.5, 2.5], [1.5])), (scale, ((1.5, 2.5), 2.0)), (scale, ([1.5], None)), (scale, ([None], 2.0))):
    try: print(bad[0](*bad[1]))
    except (TypeError, IndexError) as error: print(type(error).__name__, error)

# Another name has the same float: it keeps its number.
shared = [1.25] * 3
shared[0] = shared[0] * 2.0 + shared[1]; print(shared)
first = shared[0]; shared[0] = shared[0] * shared[1]; print(first, shared)
shared[1] -= shared[0] * shared[2]; print(shared)
class Keeper:
    def __init__(self, v): self.v = v; self.w = v
    def twice(self): self.v = self.v * 2.0; return self.w
    def minus(self): old = self.v; self.v -= self.w * self.w; return old, self.v
    def later(self):
        before = (self.v,)
        self.v *= self.w * 1.0
        return before, self.v
k = Keeper(float("2.5")); print(k.twice(), k.v, k.w, k.minus(), k.later())
number = k.v; k.v += k.w * k.w; print(number, k.v)
held = [k.v]; k.v = k.v * 0.5 - k.w; print(held, k.v)
d = vars(k); k.v = k.v * k.w; print(d["v"] == k.v, k.__dict__["v"] == k.v); d["v"] = 8.0; k.v = k.v * 2.0; print(k.v, d["v"])
def after(k, f): k.v = k.v * 2.0; return f
print(after(k, k.v), k.v)

class Watched:
    def __init__(self): object.__setattr__(self, "v", 1.5); object.__setattr__(self, "w", 2.0)
    def __setattr__(self, name, value): print("set", name, value); object.__setattr__(self, name, value)
class Described:
    def __init__(self): self._v = 1.5; self.w = 2.0
    @property
    def v(self): print("get"); return self._v
    @v.setter
    def v(self, value): print("put", value); self._v = value
class Asked:
    w = 3.0
    def __getattr__(self, name): print("ask", name); return 4.0
class Slotted:
    __slots__ = ("v", "w")
    def __init__(self): self.v = 1.5; self.w = 2.0
@dataclass(frozen=True)
class Frozen:
    v: float
    w: float
@dataclass
class Typed:
    v: float
    w: float
    def area(self) -> float: return self.v * self.w + self.v / 2
    def grow(self) -> None: self.v = self.v * self.w; self.w -= self.v * 0.5
def both(o): return o.v * o.w - o.w * o.w
def change(o): o.v = o.v * o.w; o.v -= o.w * o.w; return o.v
for make in (Watched, Described, Asked, Slotted, lambda: Frozen(1.5, 2.0), lambda: Typed(1.5, 2.0), lambda: Typed(3, 2), lambda: Typed(2 ** 70, 2), lambda: Typed("ab", 2)):
    o = make()
    for f in (both, change, change, both):
        try: print(f(o))
        except Exception as error: print(type(error).__name__, error)
y = Typed(1.5, 2.5)
for _ in range(3): y.grow(); print(y, y.area())
class Empty: pass
e = Empty()
for f in (both, change):
    try: f(e)
    except AttributeError as error: print(error)
e.v = 1.5; e.w = 2.5; print(both(e), change(e), e.v)
del e.v
try: both(e)
except AttributeError as error: print(error)

def compare(a, b): return a.v * a.w < b.v * b.w, a.v - b.v == 0.0, a.v > b.w
print(compare(Typed(1.5, 2.0), Typed(2.5, 1.0)), compare(Typed(1, 2), Typed(2, 1)), compare(Typed(math.nan, 1.0), Typed(1.0, 1.0)))
def divide(a, i): return a[i] / a[i + 1] - a[i]
q = [1.0, 0.0, 3.0]
for i in range(2):
    try: print(divide(q, i))
    except ZeroDivisionError as error: print(error)
def special(a, b): return a[0] * b[0], a[0] - b[0], -a[0] * b[0], a[0] * b[0] - a[0] * b[0]
for a in (math.inf, -math.inf, math.nan, 0.0, -0.0, 1e308, 5e-324):
    for b in (math.inf, 0.0, -0.0, -1e308, 2.0): print(special([a], [b]), end=" ")
print()
def rows(table, i, j, f): table[i][j] = table[i][j] * f + table[j][i]; return table[i][j]
table = [[1.5, 2.5], [3.5, 4.5]]
print(rows(table, 0, 1, 2.0), rows(table, 1, 0, 0.5), rows(table, -1, -1, 2), table)
def gen(o):
    while True:
        o.v = o.v * 1.5 - o.w * 0.25
        yield o.v
g = gen(Typed(1.5, 2.5)); print(next(g), next(g), next(g))
def closure(o):
    def inner(): return o.v * o.w - o.v
    o.v -= o.w * 2.0
    return inner
c = closure(Typed(1.5, 2.5)); print(c(), c())
def mixed(o, values):
    for value in values:
        o.v = value
        try: print(o.v * o.w - 1.0, end=" ")
        except TypeError as error: print(error, end=" ")
    print()
mixed(Typed(1.0, 2.0), [1.5, 2, "a", 2.5, None, 2 ** 80, 1.25] + [1.5] * 40 + [3, 0.5])
def power(x): return x[0] * x[0] * x[0] - x[0]
print(power([1.1]), power([3]), power([10 ** 20]), power([1 + 2j]))
'''

# Every way in and out: a float in place, another owner of it, an item that is no number, a result that is given to others.
MEMORY = r'''
import resource
class K:
    def __init__(self, v, w): self.v = v; self.w = w
def fields(k): k.v = k.v * 0.5 + k.w; return k.v
def kept(k, out): out[0] = k.v; k.v = k.v * 0.5 + k.w
def items(x, i): x[i] = x[i] * 0.5 + x[i + 1]; x[i] -= x[i + 1] * x[i + 1]
def refused(k):
    try: k.v = k.v * k.w - k.w
    except TypeError: pass
def missed(x):
    try: x[0] = x[0] * x[9] - x[0]
    except IndexError: pass
def big(x): x[0] = x[0] * x[1] - x[1]
def compare(k, x): return k.v * k.w < x[0] * x[1]
def nested(t, i, j): t[i][j] += t[i][j] * t[j][i]; t[i][j] = t[i][j] * 0.25
def mem(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
def grows(f, *a):
    for _ in range(20000): f(*a)
    start = mem()
    for _ in range(300000): f(*a)
    return mem() - start > 3000
for f, a in ((fields, (K(1.5, 2.5),)), (kept, (K(1.5, 2.5), [0])), (items, ([0.5, 0.25, 0.125], 0)), (refused, (K("a", [1]),)),
             (missed, ([1.5],)), (big, ([2 ** 70, 1],)), (compare, (K(1.5, 2.5), (1.5, 2 ** 80))), (nested, ([[0.5, 0.25], [0.125, 0.5]], 0, 1))):
    print(f.__name__, grows(f, *a))
'''


def test_fields_and_items_of_floats_behave_as_cpython(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, PROGRAM)


def test_nothing_is_kept(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, MEMORY)
