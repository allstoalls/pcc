# Classes that a call of type() makes of several bases with attributes of their own.
class Base(str):
    def __new__(cls, v, n):
        self = str.__new__(cls, v)
        self.setup(n)
        return self
    def setup(self, n):
        self._name = n
        self._defects = [n]
    def show(self):
        return self._name, self._defects
class Groups:
    max_count = 1
    def setup(self, n):
        self._groups = (n,)
        super().setup(n)
    def groups(self):
        return self._groups
class Unique(Groups):
    max_count = 2
K = type("_K", (Unique, Base), {})
k = K("x", "y")
print(k, k.show(), k.groups(), K.__mro__, k.max_count)
class A:
    def __init__(self): self.a = 1; super().__init__()
class B:
    def __init__(self): self.b = 2
C = type("C", (A, B), {"z": 3})
c = C(); print(c.a, c.b, c.z, c.__dict__)
from dataclasses import dataclass
@dataclass
class Point:
    x: int
    y: int = 2
class Slotted:
    __slots__ = ("p", "q")
    def __init__(self): self.p = 1; self.q = 2
class Counter:
    total = 0
    def __init__(self, n):
        self.n = n; self.items = []
        Counter.total += n
    def add(self, v):
        self.items.append(v); self.n += 1
        return self
    @property
    def size(self): return len(self.items)
class Named(Counter):
    def __init__(self, name, n):
        super().__init__(n); self.name = name
    def __repr__(self): return f"Named({self.name!r}, {self.n}, {self.items})"
class Err(Exception):
    def __init__(self, code): super().__init__(code); self.code = code
print(Point(1), Point(1) == Point(1, 2), Slotted().q, Named("a", 3).add(4).add(5), Named("b", 1).size, Counter.total)
try: raise Err(7)
except Err as e: print(e.code, e.args, vars(e))
D = type("D", (Named, A), {"__init__": lambda self: (Named.__init__(self, "d", 0), setattr(self, "a", 9))[0]})
d = D(); d.add(1); print(d, d.a, vars(d), D.__mro__)
n = Named("z", 0); n.extra = 5; del n.name; print(vars(n), hasattr(n, "name"))
Cf = type("Cf", (Counter, Slotted), {"both": lambda self: (self.n, self.p)})
try: cf = Cf(4); cf.p = 8; print(cf.both(), cf.q if hasattr(cf, "q") else None)
except TypeError as e: print("TypeError", e)
