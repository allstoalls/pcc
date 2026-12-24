"""A field holds what any code stored last, not a value of the first type stored."""


class Holder:
    def __init__(self):
        self.data = None
    def multi(self):
        return isinstance(self.data, list)
    def put(self, value):
        self.data = value
class Filled(Holder):
    def fill(self, part):
        self.data = [part]
b = Holder(); print(b.multi()); b.put("x"); print(b.multi())
p = Filled(); print(p.multi()); p.put("x"); print(p.multi()); p.fill(1); print(p.multi(), len(p.data)); p.put(5); print(p.data, p.multi())


# A field's static type must hold for every class that shares it.
class Base:
    def __init__(self):
        self.data = []
        self.count = 0
        self.name = "n"
        self.table = {}
    def kinds(self):
        return isinstance(self.data, list), isinstance(self.count, int), isinstance(self.name, str), isinstance(self.table, dict)
    def total(self):
        return self.count + 1, self.data and 1, self.name
class Sub(Base):
    def clear(self):
        self.data = None
        self.count = "c"
        self.name = 5
        self.table = ()
s = Sub(); print(s.kinds()); s.clear(); print(s.kinds())
try: print(s.total())
except TypeError as e: print(e)
b = Base(); b.data = "x"; b.count = 1.5; b.name = None; b.table = [1]; print(b.kinds(), b.total())
class Other:
    def __init__(self):
        self.items = []
    def first(self):
        return isinstance(self.items, list), len(self.items)
def poke(o, v): o.items = v
o = Other(); poke(o, "abc"); print(o.first()); setattr(o, "items", (1, 2)); print(o.first())
class Mid(Base):
    def __init__(self, value):
        super().__init__(); self.data = value
    def add(self, one):
        self.data.append(one)
m = Mid([1]); m.add(2); print(m.data, m.kinds()); m = Mid({1}); print(m.data, m.kinds())
class Down(Base):
    def fill(self): self.data = {}
    def mine(self): return isinstance(self.data, dict), isinstance(self.data, list), len(self.data)
d = Down(); print(d.mine()); d.fill(); print(d.mine(), d.kinds())


def attempt(f):
    try: return f()
    except Exception as e: return type(e).__name__ + ": " + str(e)
class A:
    def __init__(self):
        self.l = []; self.d = {}; self.s = "s"; self.i = 1; self.b = True; self.y = b"b"; self.t = (1,); self.x = {1}; self.f = 1.5
    def put(self, v):
        self.l = self.d = self.s = self.i = self.b = self.y = self.t = self.x = self.f = v
    def lens(self): return [attempt(lambda: len(self.l)), attempt(lambda: len(self.d)), attempt(lambda: len(self.s)), attempt(lambda: len(self.y)), attempt(lambda: len(self.t)), attempt(lambda: len(self.x))]
    def values(self): return [self.l, self.d, self.s, self.i, self.b, self.y, self.t, self.x, self.f]
    def add(self): return [attempt(lambda: self.l + self.l), attempt(lambda: self.s + self.s), attempt(lambda: self.i + self.i), attempt(lambda: self.y + self.y), attempt(lambda: self.t + self.t), attempt(lambda: self.f + self.f)]
    def index(self): return [attempt(lambda: self.l[0]), attempt(lambda: self.d[0]), attempt(lambda: self.s[0]), attempt(lambda: self.y[0]), attempt(lambda: self.t[0])]
    def loops(self): return [attempt(lambda: [v for v in self.l]), attempt(lambda: [v for v in self.d]), attempt(lambda: [v for v in self.s]), attempt(lambda: [v for v in self.t]), attempt(lambda: [v for v in self.x])]
    def truth(self): return [bool(self.l), bool(self.d), bool(self.s), bool(self.i), bool(self.b), bool(self.y), bool(self.t), bool(self.x), bool(self.f)]
    def same(self): return [self.l == self.l, self.s == "abc", self.i == 1, self.b == True, self.t == (1,), self.f == 1.5, self.d is None, self.i is None]
    def text(self): return [str(self.i), str(self.b), f"{self.s}", repr(self.f), attempt(lambda: self.s.upper()), attempt(lambda: self.l.append(1)), attempt(lambda: self.d.get(1)), attempt(lambda: -self.i)]
for v in (None, "abc", [1, 2], (3, 4), {5: 6}, 7, 8.5, b"yz", {9}, 1 << 70, object):
    a = A(); a.put(v)
    print("==", v)
    for m in (a.values, a.lens, a.add, a.index, a.loops, a.truth, a.same, a.text):
        print(m.__name__, attempt(m))
