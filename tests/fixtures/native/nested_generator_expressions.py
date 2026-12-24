import sys
g = [(i * j for i in range(3)) for j in range(2)]
print(type(g[0]), [list(x) for x in g])
print([type(i for i in ()) for name in "ab"], [hasattr((i for i in ()), name) for name in ("__call__", "__len__")])
def h():
    return [next(a for a in "xyz" if a > c) for c in "xw"], {k: (v for v in (k,)) for k in "ab"}["a"].__class__
print(h())
def total(limit):
    seen = []
    made = {k: (seen.append(v) or v for v in range(k)) for k in range(limit)}
    before = list(seen)
    return before, {k: list(v) for k, v in made.items()}, seen
print(total(4))
class Table:
    names = ("a", "b")
    rows = [(n + "!" for n in (name, name)) for name in names]
    lazy = (n.upper() for n in names)
    def show(self):
        return [list(r) for r in self.rows], list(self.lazy)
print(Table().show())
s = {type(x for x in range(n)).__name__ for n in range(3)}
print(s)
fs = [lambda n: (n * k for k in range(m)) for m in range(3)]
print([list(f(5)) for f in fs])
def outer(n):
    return [[(a, b, c) for c in (x * b for x in range(2))] for b in (y + n for y in range(2)) for a in "p"]
print(outer(3))
def walrus(xs):
    r = [((last := x) + y for y in range(2)) for x in xs]
    return [list(i) for i in r], last
print(walrus([1, 2]))
def frames():
    return [[sys._getframe().f_code.co_name for _ in (1,)] for _ in (1,)], [(sys._getframe().f_code.co_name for _ in (1,)) for _ in (1,)][0].__next__()
print(frames()[1])
print(sorted((k, *map(tuple, v)) for k, v in {n: [(q for q in n)] for n in ("ab", "c")}.items()))
def outerdef(a=[(i for i in range(j)) for j in range(3)]):
    return [list(i) for i in a]
print(outerdef())
gl = [any(x == y for x in "ab") for y in "bc"]
print(gl, [max((len(w) for w in ws), default=0) for ws in (("a", "bcd"), ())])
def boom():
    return [(1 // z for z in (0,)) for _ in "a"]
try:
    list(boom()[0])
except ZeroDivisionError as e:
    print(e, e.__traceback__.tb_next.tb_frame.f_code.co_name)
