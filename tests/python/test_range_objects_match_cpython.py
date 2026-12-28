"""Ranges as objects: what they hold, answer and give, as in CPython.

A list, a set and a sum take the numbers of a range of small ints at once.
The program goes over the edges of the small ints, has several threads extend
one list with ranges, and asks iterables for their length where CPython does.
"""
import os
import subprocess
import sys

PROGRAM = r'''
import copy, pickle
r = range(2, 20, 3)
def t(name, f):
    try:
        v = f()
        print(name, type(v).__name__, v)
    except BaseException as e:
        print(name, type(e).__name__, e)
def seta():
    r.start = 5
def setb():
    r.other = 5
def dela():
    del r.start
t("start", lambda: r.start)
t("stop", lambda: r.stop)
t("step", lambda: r.step)
t("len", lambda: len(r))
t("set start", seta)
t("set other", setb)
t("del start", dela)
t("dict", lambda: r.__dict__)
t("vars", lambda: vars(r))
t("dir", lambda: [n for n in dir(r) if not n.startswith("__")])
t("hasattr", lambda: (hasattr(r, "start"), hasattr(r, "x"), hasattr(range, "start")))
t("class start", lambda: type(range.start).__name__)
t("getattr", lambda: getattr(r, "sto" + "p"))
t("copy", lambda: (copy.copy(r), copy.deepcopy(r)))
t("pickle", lambda: pickle.loads(pickle.dumps(r)))
t("reduce", lambda: r.__reduce__())
t("big", lambda: range(10**20, 10**20 + 5, 2))
t("big list", lambda: list(range(10**20, 10**20 + 5, 2)))
t("too long", lambda: list(range(10**30)))
t("edge up", lambda: list(range(4611686018427387900, 4611686018427387910)))
t("edge down", lambda: list(range(-4611686018427387900, -4611686018427387910, -1)))
t("neg", lambda: list(range(10, 0, -3)))
t("empty", lambda: (list(range(0)), list(range(5, 5)), list(range(3, 9, -1))))
t("rev", lambda: list(reversed(range(1, 10, 2))))
t("iter", lambda: list(iter(range(4))))
def ext():
    o = [7]
    o.extend(range(3)); o += range(2); o[1:2] = range(5, 8)
    return o
t("extend", ext)
t("splat", lambda: [*range(3), *range(2, 0, -1)])
t("tuple", lambda: tuple(range(5)))
t("set", lambda: set(range(5)))
t("enum", lambda: list(enumerate(range(3), 5)))
t("zip", lambda: list(zip(range(3), "abc")))
t("eq", lambda: (range(0) == range(5, 5), range(3) == range(0, 3), range(3) == [0, 1, 2]))
t("hash", lambda: hash(range(3)) == hash(range(0, 3)))
t("slice", lambda: (r[1:3], r[-1], r[::-1]))
t("index", lambda: (r.index(5), r.count(5), 5 in r, 6 in r))
t("bool", lambda: list(range(True)))
class I:
    def __index__(self): return 4
t("index obj", lambda: list(range(I())))
class L:
    def __init__(self, n): self.n = n
    def __iter__(self): return iter(range(3))
    def __len__(self):
        print("asked", self.n)
        if self.n == 1: raise TypeError("no")
        if self.n == 2: raise ValueError("bad")
        return 3
for n in (0, 1, 2): t("len asked", lambda: list(L(n)))
class H(L):
    __len__ = None
    def __length_hint__(self):
        print("hint", self.n)
        return NotImplemented if self.n == 0 else -1 if self.n == 1 else "x"
for n in (0, 1, 2): t("hint asked", lambda: list(H(n)))
class S:
    def __len__(self):
        print("seq len"); return 2
    def __getitem__(self, i):
        if i > 2: raise IndexError
        return i
t("seq", lambda: list(S()))
t("seq iter", lambda: list(iter(S())))
t("seq rev", lambda: list(reversed(S())))
t("types", lambda: (type(iter(range(3))).__name__, type(iter(range(2**70))).__name__, type(reversed(range(3))).__name__))
def two():
    i = iter(range(6)); next(i)
    return list(i), list(i), i.__length_hint__()
t("half", two)
class N:
    def __init__(self, n): self.n = n
    def __index__(self):
        print("index", self.n)
        if self.n is None: raise KeyError("no index")
        return self.n
t("order", lambda: range(N(1), N(9), N(2)))
t("order 2", lambda: range(N(1), N(9)))
t("order fails", lambda: range(N(1), N(None), N(2)))
t("bad stop", lambda: range("a"))
t("bad start", lambda: range(None, 3))
t("bad step", lambda: range(1, 3, 1.5))
t("zero step", lambda: range(1, 3, 0))
t("no args", lambda: range())
t("four", lambda: range(1, 2, 3, 4))
t("star", lambda: range(*[1, 9, 3]))
t("keyword", lambda: range(stop=3))
t("bools", lambda: (range(True), range(False, 5, True), list(range(False, 5, True))))
class M(int): pass
t("int subclass", lambda: (range(M(4)), type(range(M(4)).stop).__name__))
big = 1 << 62
for a in ((big - 2, big + 3), (-big - 3, -big + 2), (big - 1, big - 9, -3), (-big, -big + 7, 2), (0, big, big - 1), (big, -big, -big), (-big, big, big)):
    r = range(*a)
    t("edge", lambda: (list(r), len(r), sum(r), r[-1], r[0], list(reversed(r)), sorted(set(r)) == sorted(r), [x in r for x in a]))
for a in ((10,), (3, 40, 7), (40, 3, -7), (0,), (5, 5), (-20, 20, 3), (1 << 31, (1 << 31) + 9), (-(1 << 31) - 5, 5, 1 << 30), (0, 1 << 40, 1 << 33)):
    r = range(*a)
    t("sum", lambda: (sum(r), sum(r, 5), sum(r, 0.5), sum(r, 1 << 70), sum(r, True), sum(r) == sum(list(r))))
    t("items", lambda: ([r[i] for i in range(-len(r), len(r))], [r.index(i) for i in r], [i in r for i in range(-3, 9)]))
    t("set", lambda: (sorted(set(r)), len(frozenset(r)), set(r) == set(list(r))))
t("sum text", lambda: sum(range(3), ""))
t("out", lambda: r[len(r)])
t("in others", lambda: (2.0 in range(3), 2.5 in range(3), "a" in range(3), True in range(3), None in range(3), (1 << 80) in range(3)))
t("bad index", lambda: range(3)["a"])
t("truth", lambda: (bool(range(0)), bool(range(3)), not range(4, 4), [1 for x in (range(0), range(2)) if x]))
def gen():
    for i in range(3):
        for j in range(i, 3, 1): yield i, j
t("gen", lambda: list(gen()))
import threading
shared = []
def fill():
    for _ in range(200):
        shared.extend(range(50)); shared.extend(range(9, -1, -1))
workers = [threading.Thread(target=fill) for _ in range(4)]
for w in workers: w.start()
for w in workers: w.join()
print(len(shared), sum(shared), min(shared), max(shared))
'''


def test_ranges_match_cpython(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "ranges.py", tmp_path / "ranges.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=60, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
