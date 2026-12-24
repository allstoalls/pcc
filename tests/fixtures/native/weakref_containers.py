"""The weak dictionaries, WeakSet, WeakMethod and finalize."""
import weakref, gc, sys, copy
from weakref import *; from weakref import KeyedRef
class K:
    def __init__(self, n): self.n = n
    def __hash__(self): return hash(self.n)
    def __eq__(self, o): return isinstance(o, K) and self.n == o.n
    def __repr__(self): return "K%s" % self.n
a, b, c = K(1), K(2), K(3)
d = WeakValueDictionary({"a": a, "b": b}); d["c"] = c
print(len(d), sorted(d), "a" in d, d["a"], d.get("z"), d.get("z", 5), sorted(d.items()), sorted(d.keys()), sorted(d.values(), key=lambda k: k.n))
del a; gc.collect()
print(len(d), "a" in d, sorted(d))
try: d["a"]
except KeyError as e: print("KeyError", e)
print(d.pop("b"), len(d), d.pop("b", 9)); d["b"] = b
try: d.pop("q")
except KeyError as e: print("KeyError", e)
print(d.setdefault("b", c), d.setdefault("x", c), len(d))
d.update(y=b); d.update({"w": b}); print(sorted(d))
e = d.copy(); print(type(e).__name__, sorted(e)); f = copy.copy(d); g = copy.deepcopy(d); print(len(f), len(g))
print([type(x).__name__ for x in d.valuerefs()][:2], len(list(d.itervaluerefs())))
print(sorted((d | {"u": c}).keys()), type(d | {"u": c}).__name__, sorted(({"u": c} | d).keys()))
d |= {"v": c}; print(sorted(d)); del d["v"]; print(sorted(d))
print(type(d.popitem()).__name__, len(d)); print(repr(d).startswith("<WeakValueDictionary at 0x"))
d.clear(); print(len(d), list(d))
# iteration guard
objs = [K(i) for i in range(10)]
d = WeakValueDictionary(enumerate(objs))
it = iter(d.items()); next(it); del objs[5:]; gc.collect(); print(len(d)); print(len(list(it))); del it; print(len(d))
k1, k2, k3 = K(1), K(2), K(3)
w = WeakKeyDictionary({k1: "one", k2: "two"}); w[k3] = "three"
print(len(w), sorted(w.values()), w[k1], w[K(2)], k1 in w, 5 in w, w.get(k2), w.get(K(9), 0))
del k1; gc.collect(); print(len(w), sorted(w.values()))
print(sorted(w.items(), key=str), sorted(x().n for x in w.keyrefs()), w.setdefault(k2, "z"), w.pop(k2), w.pop(k2, "none"))
try: w[k2]
except KeyError as e: print("KeyError", type(e.args[0]).__name__)
try: w[3] = 4
except TypeError as e: print(e)
w.update({k2: "again"}); x = w.copy(); print(len(x), len(copy.deepcopy(w)), len(w | x)); w |= {k3: 1}; print(w[k3]); print(type(w.popitem()[1]).__name__)
class M:
    def f(self): return "f"
    def __repr__(self): return "M"
m = M(); wm = WeakMethod(m.f, lambda x: print("wm dead", x is wm)); print(wm()(), wm() == m.f, wm == WeakMethod(m.f), wm != WeakMethod(m.f), hash(wm) == hash(WeakMethod(m.f)), wm().__self__ is m)
try: WeakMethod(3)
except TypeError as e: print(e)
del m; gc.collect(); print(wm())
o = K(7)
fin = finalize(o, print, "finalized", 1, sep="-")
print(fin.alive, fin.peek()[2:], fin.atexit); fin2 = finalize(o, print, "second"); print(fin2.detach()[2:], fin2.alive, fin2())
del o; gc.collect(); print(fin.alive, fin(), fin.peek(), fin.detach())
o = K(8); fin = finalize(o, lambda *a, **k: (a, k), 1, z=2); print(fin(), fin(), repr(fin).startswith("<finalize object at 0x"), "dead" in repr(fin))
s = WeakSet([o, b]); print(len(s), o in s, sorted(x.n for x in s)); del o; gc.collect(); print(len(s))
keep = [K(20), K(21), K(22)]
for i, x in enumerate(keep): finalize(x, print, "at exit", i)
f3 = finalize(keep[1], print, "never"); f3.atexit = False
print(finalize.__slots__ if hasattr(finalize, "__slots__") else None, sorted(__import__("weakref").__all__))
try: finalize()
except TypeError as e: print(e)
kr = KeyedRef(b, None, "key"); print(kr.key, kr() is b, KeyedRef.__slots__)
