"""Dicts filled from pairs, as in CPython.

dict() and update() take the pairs of a list, tuple, generator or builtin
iterator without asking it for keys(), and the items of a list or tuple as
they are. The program goes over the kinds of sources, pairs and keys, over the
errors with their notes, over the order of the releases, and has several
threads update one dict.
"""
import os
import subprocess
import sys

PROGRAM = r'''
from collections import namedtuple, OrderedDict
def show(name, f):
    try:
        r = f()
        print(name, type(r).__name__, r)
    except BaseException as e:
        print(name, type(e).__name__, e, getattr(e, "__notes__", None))
def gen(items):
    for i in items:
        yield i
class L(list):
    pass
class LK(list):
    def keys(self): return ["a", "b"]
    def __getitem__(self, k): return k * 2
class T(tuple):
    pass
class TI(tuple):
    def __iter__(self):
        return iter(["x", "y"])
class S(str):
    pass
class Seq:
    def __init__(self, *a): self.a = a
    def __getitem__(self, i): return self.a[i]
class KeyErr:
    def __hash__(self): raise ValueError("no hash")
class Loud:
    def __init__(self, n): self.n = n
    def __eq__(self, o): print("eq", self.n, getattr(o, "n", o)); return isinstance(o, Loud) and self.n == o.n
    def __hash__(self): print("hash", self.n); return 7
    def __repr__(self): return "Loud(%d)" % self.n
class Del:
    def __init__(self, n): self.n = n
    def __del__(self): print("del", self.n)
P = namedtuple("P", "a b")
K = namedtuple("K", "keys b")
class It:
    def __init__(self, items, error=None): self.items = list(items); self.error = error
    def __iter__(self): return self
    def __next__(self):
        if not self.items:
            if self.error: raise self.error
            raise StopIteration
        return self.items.pop(0)
show("zip", lambda: dict(zip("abc", range(3))))
show("enumerate", lambda: dict(enumerate("abc")))
show("reversed", lambda: dict(reversed([(1, 2), (3, 4)])))
show("map", lambda: dict(map(lambda x: (x, x * x), range(4))))
show("filter", lambda: dict(filter(None, [(1, 2), (), (3, 4)])))
show("gen", lambda: dict(gen([(1, 2), [3, 4], "ab", {5: 6, 7: 8}])))
show("list", lambda: dict([(1, 2), [3, 4], "ab", Seq(1, 9)]))
show("tuple", lambda: dict(((1, 2), (1, 3), (1, 4))))
show("list of lists", lambda: dict([[k, k] for k in "abc"]))
show("L", lambda: dict([L([1, 2]), T((3, 4)), TI((5, 6)), P(7, 8), K(9, 10)]))
show("Lsrc", lambda: dict(L([(1, 2)])))
show("LK", lambda: dict(LK([1])))
show("K", lambda: dict(K(["q"], (1, 2))))
show("P", lambda: dict(P((1, 2), (3, 4))))
show("items", lambda: dict({1: 2, 3: 4}.items()))
show("iter items", lambda: dict(iter({1: 2, 3: 4}.items())))
show("S", lambda: dict([(S("a"), 1), ("a", 2)]))
show("bools", lambda: dict([(True, 1), (1, 2), (1.0, 3), (2.5, 4), (None, 5), ((1, 2), 6), (b"x", 7), (2**70, 8)]))
show("short", lambda: dict([(1,)]))
show("long", lambda: dict([(1, 2), (1, 2, 3)]))
show("empty", lambda: dict([()]))
show("short list", lambda: dict([[1]]))
show("long str", lambda: dict(["ab", "abc"]))
show("int", lambda: dict([(1, 2), 5]))
show("none", lambda: dict([None]))
show("src int", lambda: dict(5))
show("src none", lambda: dict(None))
show("src range", lambda: dict(range(3)))
show("unhashable", lambda: dict([([1], 2)]))
show("unhashable2", lambda: dict([[{}, 2]]))
show("hash error", lambda: dict([(KeyErr(), 2)]))
show("gen error", lambda: dict(It([(1, 2)], KeyError("stop"))))
show("gen stop", lambda: dict(It([(1, 2)])))
show("pair error", lambda: dict([It([1], OSError("p"))]))
show("pair type error", lambda: dict([It([1], TypeError("p"))]))
show("loud", lambda: dict([(Loud(1), 1), (Loud(2), 2), (Loud(1), 3)]))
show("kw", lambda: dict([("a", 1), ("b", 2)], a=5, c=6))
def update():
    d = {"z": 0}
    d.update(zip("ab", (1, 2)))
    d.update([("a", 3)], q=9)
    d.update(enumerate("xy", 5))
    d |= [("w", 1)]
    d |= zip("v", "u")
    return d
show("update", update)
def partial():
    d = {}
    try:
        d.update([("a", 1), ("b", 2), 3, ("c", 4)])
    except TypeError as e:
        print("partial", e)
    return d
show("partial", partial)
def drops():
    d = dict([(1, Del("one")), (1, Del("two")), (2, Del("three"))])
    print("built", len(d))
    d.update([(1, Del("four"))])
    print("updated")
    d.clear()
    print("cleared")
drops()
def self_growing():
    l = [(0, 1)]
    def g():
        for i in range(5):
            l.append((i, i)); yield l[i]
    return dict(g())
show("growing", self_growing)
def mutated():
    pair = ["k", "v"]
    class H:
        def __hash__(self): pair.clear(); return 1
        def __repr__(self): return "H"
    pair[0] = H()
    return dict([pair]), pair
show("mutated", mutated)
show("many", lambda: len(dict(zip(range(5000), range(5000)))))
show("strs", lambda: sum(dict(("k%d" % i, i) for i in range(3000)).values()))
show("bad merge", lambda: {**[(1, 2)]})
show("or", lambda: {} | [(1, 2)])
show("ordered", lambda: OrderedDict([("a", 1), ("b", 2)]))
show("ordered zip", lambda: OrderedDict(zip("ab", "cd")))
import threading
shared = {}
def fill(n):
    for _ in range(200):
        shared.update(zip(range(50), range(50)))
        shared.update([["k%d" % i, n] for i in range(9)])
        shared.update(enumerate("abcdefgh"))
workers = [threading.Thread(target=fill, args=(n,)) for n in range(4)]
for w in workers: w.start()
for w in workers: w.join()
print(len(shared), [shared[i] for i in range(50)], all(shared["k%d" % i] in range(4) for i in range(9)))
'''


def test_dicts_from_pairs_match_cpython(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "pairs.py", tmp_path / "pairs.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=60, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
