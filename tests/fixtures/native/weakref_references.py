"""References and proxies of module weakref, with the errors of their use."""
import weakref, gc, sys
from weakref import ref, proxy, WeakValueDictionary, WeakKeyDictionary, WeakMethod, KeyedRef, finalize, WeakSet
import re as _re
def show(text):
    print(_re.sub(r"0x[0-9a-f]+", "0x..", str(text)))
class C:
    def __init__(self, n=0): self.n = n
    def m(self, x=1): return self.n + x
    def __repr__(self): return "C(%d)" % self.n
c = C(3)
r = ref(c)
print(r is ref(c), r is weakref.ref(c), r() is c, type(r) is ref, isinstance(r, ref), ref is weakref.ReferenceType)
show(r); show(ref); print(ref.__name__, ref.__module__, ref.__qualname__)
print(r.__callback__, weakref.getweakrefcount(c), weakref.getweakrefs(c) == [r])
def cb(w): print("cb", w is rc, w(), w.__callback__)
rc = ref(c, cb)
print(rc is ref(c, cb), rc == r, hash(rc) == hash(r), rc.__callback__ is cb, weakref.getweakrefcount(c))
class D(ref):
    def __init__(self, ob, callback=None, tag="t"):
        super().__init__(ob, callback)
        self.tag = tag
    def __new__(cls, ob, callback=None, tag="t"):
        return super().__new__(cls, ob, callback)
d = D(c, None, tag="x")
print(d.tag, d() is c, d == r, hash(d) == hash(r), d is D(c), isinstance(d, ref), type(d).__mro__)
show(repr(d))
print(weakref.getweakrefs(c) == [r, d, rc], [type(x).__name__ for x in weakref.getweakrefs(c)])
p = proxy(c)
print(p is proxy(c), p.n, p.m(4), type(p) is weakref.ProxyType, isinstance(p, C), p.__class__ is C)
show(repr(p)); print(str(p))
p.k = 5; print(c.k); del p.k; print(hasattr(c, "k"))
class G:
    def __call__(self, *a, **k): return a, k
    def __add__(self, o): return ("add", type(o).__name__)
    def __radd__(self, o): return ("radd", type(o).__name__)
    def __len__(self): return 3
    def __getitem__(self, k): return k
    def __contains__(self, k): return k == 1
    def __iter__(self): return iter([1, 2])
    def __bool__(self): return False
    def __eq__(self, o): return o == "g"
g = G()
q = proxy(g)
print(type(q) is weakref.CallableProxyType, q(1, a=2), q + 1, 1 + q, q + p, len(q), q[4], 1 in q, 2 in q, list(q), bool(q), q == "g")
for f in (lambda: hash(q), lambda: p + 1, lambda: len(p), lambda: iter(p), lambda: next(p), lambda: p[0], lambda: 1 in p, lambda: p(), lambda: r(1), lambda: r(a=1), lambda: ref(), lambda: ref(3), lambda: ref("a"), lambda: ref([]), lambda: ref(1, 2, 3), lambda: ref(c, callback=cb), lambda: ref(object()), lambda: ref(None), lambda: r < r, lambda: r.zz, lambda: setattr(r, "zz", 1), lambda: ref((1,)), lambda: ref({}), lambda: weakref.ProxyType(), lambda: type("X", (weakref.ProxyType,), {}), lambda: ref(r), lambda: ref(p)):
    try: print("ok", f())
    except Exception as e: print(type(e).__name__, e)
del c, g
gc.collect()
print(r(), rc(), rc.__callback__, d(), r == rc, r == r, hash(r) == hash(rc))
show(r); show(repr(p)); show(repr(d))
try: p.n
except ReferenceError as e: print("RE", e)
try: q + 1
except ReferenceError as e: print("RE", e)
print(ref[int], weakref.getweakrefcount(3), weakref.getweakrefs(3))
