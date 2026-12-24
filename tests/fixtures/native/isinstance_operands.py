"""isinstance() evaluates its operand and asks the object, not the inferred type."""


def defaulted(x=1, y="s", z=()): return isinstance(x, int), isinstance(y, str), isinstance(z, tuple)
print(defaulted(), defaulted("a", 1, []), defaulted(None, None, None))
xs = [1, 2]; xs.append("a"); print([isinstance(x, int) for x in xs], isinstance(xs[2], int), isinstance(xs[2], str))
d = {"a": 1}; d["b"] = "c"; print(isinstance(d["b"], int), isinstance(d["b"], str), [isinstance(v, int) for v in d.values()])
def typed(ys: list[str]): return [isinstance(y, str) for y in ys], isinstance(ys[0], str)
print(typed([1, "a"]))
class A:
    kind = "a"; size = 1
    def m(self): return isinstance(self.kind, str), isinstance(self.size, int)
class B(A):
    kind = None; size = "big"
print(A().m(), B().m())
g = 1
def change():
    global g
    g = "text"
def look(): return isinstance(g, int)
print(look()); change(); print(look())
def other():
    xs = [1]; ys = xs; ys.append(None); ys[0] = "s"
    return isinstance(xs[0], int), isinstance(xs[1], int), [isinstance(x, (int, str)) for x in xs]
print(other())
def pairs():
    ps = [(1, "a")]; ps.append(("b", 2))
    return [(isinstance(a, int), isinstance(b, str)) for a, b in ps]
print(pairs())


def loud(v):
    print("ran", v)
    return v
def text() -> str:
    print("text"); return "a"
def num() -> int:
    print("num"); return 4
print(isinstance(text(), str), isinstance(num(), int), isinstance(text(), (int, bytes)), isinstance(print("p"), type(None)))
print(isinstance([loud(1)], list), isinstance((loud(2), 3), tuple), isinstance(f"{loud(4)}", str), isinstance({loud(5): 1}, dict))
def loops():
    xs = [1, 2]; xs.append("a"); out = []
    for x in xs: out.append(isinstance(x, int))
    y = xs[2]; out.append(isinstance(y, int)); out.append(y)
    d = {"k": 1.5}; d["j"] = None
    for k, v in d.items(): out.append((isinstance(k, str), isinstance(v, float)))
    z = d["j"]; out.append((z, isinstance(z, float)))
    b = [True]; b.append("no"); w = b[1]; out.append((w, isinstance(w, bool)))
    return out
print(loops())
class C:
    def __init__(self): self.items = []; self.rate = 1.5; self.on = True; self.n = 3
    def local(self):
        items = self.items; rate = self.rate; on = self.on; n = self.n
        return isinstance(items, list), isinstance(rate, float), isinstance(on, bool), isinstance(n, int)
    def get(self): return self.items
c = C(); print(c.local()); c.items = None; print(c.local()[0], isinstance(c.get(), list))
def attempt(f):
    try: return f()
    except Exception as e: return type(e).__name__ + ": " + str(e)
c.rate = "r"; print(attempt(c.local)); c.rate = 1.0; c.on = "yes"; print(attempt(c.local)); c.on = False; c.n = "n"; print(attempt(c.local))
