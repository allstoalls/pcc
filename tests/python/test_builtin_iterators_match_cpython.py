"""map, filter, zip, enumerate and reversed as objects, as in CPython.

A call with the usual arguments makes the iterator directly, and list() moves
what it gives into the list. The program goes over sources, errors, counts at
the edge of the small ints, iterators that are asked again after their end or
whose list changes meanwhile, the order of the releases, and threads.
"""
import os
import subprocess
import sys

PROGRAM = r'''
import sys, threading, copy
def t(name, f):
    try:
        print(name, f())
    except BaseException as e:
        print(name, type(e).__name__, e)
def gen(n, error=None):
    for i in range(n): yield i
    if error: raise error
class It:
    def __init__(self, items, error=None): self.items = list(items); self.error = error; self.calls = 0
    def __iter__(self): return self
    def __next__(self):
        self.calls += 1
        if not self.items:
            if self.error: raise self.error
            raise StopIteration("value")
        return self.items.pop(0)
class Seq:
    def __init__(self, *a): self.a = a
    def __getitem__(self, i): return self.a[i]
    def __len__(self): return len(self.a)
class Rev:
    def __reversed__(self): return iter("rev")
class NoRev:
    __reversed__ = None
    def __getitem__(self, i): return 1
    def __len__(self): return 1
class Bad:
    def __iter__(self): raise OSError("no iter")
class Del:
    def __init__(self, n): self.n = n
    def __del__(self): print("del", self.n)
sources = {"list": [1, "a", None], "tuple": (1, "a", 2.5), "str": "héy", "bytes": b"ab", "empty": [], "range": range(3), "dict": {"a": 1, "b": 2}, "one": [[1]]}
for name, s in sources.items():
    t("enumerate " + name, lambda: list(enumerate(s)))
    t("reversed " + name, lambda: list(reversed(s)))
    t("zip " + name, lambda: list(zip(s, s)))
    t("zip short " + name, lambda: (list(zip(s, "x")), list(zip("x", s))))
    t("map " + name, lambda: list(map(str, s)))
    t("filter " + name, lambda: (list(filter(None, s)), list(filter(lambda x: x != 1, s))))
    t("tuple " + name, lambda: (tuple(enumerate(s)), tuple(reversed(s)), dict(enumerate(s))))
for bad in (5, None, Bad(), NoRev(), 2.5):
    t("bad enumerate", lambda: type(enumerate(bad)).__name__)
    t("bad zip", lambda: type(zip(bad, [])).__name__)
    t("bad zip2", lambda: type(zip([], bad)).__name__)
    t("bad map", lambda: type(map(str, bad)).__name__)
    t("bad filter", lambda: type(filter(None, bad)).__name__)
    t("bad reversed", lambda: type(reversed(bad)).__name__)
t("gen enumerate", lambda: list(enumerate(gen(3))))
t("gen error", lambda: list(enumerate(gen(3, KeyError("k")))))
t("zip error", lambda: list(zip([1, 2], It([1], OSError("z")))))
t("zip error first", lambda: list(zip(It([1], OSError("z")), [1, 2])))
t("map error", lambda: list(map(int, ["1", "x"])))
t("map not callable", lambda: list(map(3, [1])))
t("filter error", lambda: list(filter(int, ["1", "x"])))
t("user next", lambda: list(enumerate(It("ab"))))
t("types", lambda: [type(x).__name__ for x in (enumerate([]), zip([], []), reversed([]), reversed(()), map(str, []), filter(None, []), reversed({}))])
def uneven():
    a, b = It([1, 2, 3]), It([1])
    r = list(zip(a, b)); return r, a.items, a.calls, b.calls
t("uneven", uneven)
def after_end():
    l = [1, 2]
    e, r, z = enumerate(l), reversed(l), zip(l, l)
    x = list(e), list(r), list(z)
    l.append(3)
    return x, list(e), list(r), list(z), next(e, "d"), next(r, "d"), next(z, "d")
t("after end", after_end)
def changing():
    l = [1, 2, 3, 4]
    out = []
    for i, x in enumerate(l):
        if i < 6: l.append(x * 10)
        out.append((i, x))
    r = reversed(l)
    out.append(next(r)); del l[5:]; out.append(next(r, "gone")); out.append(list(r))
    r = reversed(l); next(r); l.pop(); l.pop(); out.append(list(r))
    r = reversed(l); l.append(99); out.append(list(r))
    return out
t("changing", changing)
def big():
    e = enumerate("abcd", 2305843009213693949)
    f = enumerate("ab", 2**62 - 1); g = enumerate("abc", 2**63 - 1); h = enumerate("ab", -1)
    return list(e), list(f), list(g), list(h), next(enumerate("a", start=2**100)), list(enumerate(start=True, iterable="ab"))
t("big", big)
class IndexSequence:
    def __init__(self, size): self.size = size
    def __len__(self): return self.size
    def __getitem__(self, index): return index
# A virtual sequence can cross the tagged integer limit without storage.
for size in (0, 1, 2, 2**62, 2**62 + 1, 2**62 + 2, 2**63 - 1):
    reverse = reversed(IndexSequence(size))
    print("reverse indices", size, next(reverse, None), next(reverse, None))
t("reverse overflow", lambda: reversed(IndexSequence(2**63)))
def nexts():
    e = enumerate("ab"); z = zip("ab", "cd"); r = reversed("ab"); m = map(ord, "ab")
    out = [next(e), next(z), next(r), next(m), next(e), next(z), next(r), next(m)]
    for i in (e, z, r, m):
        try: next(i)
        except StopIteration as s: out.append((s.args, s.value))
    return out
t("nexts", nexts)
def tracked():
    import gc
    l = []
    p = next(enumerate([l])); q = next(zip([1], [l])); s = next(zip([1], "a"))
    l.append(p); l.append(q)
    return p[0], q[0], s, p[1] is l, q[1] is l
t("tracked", tracked)
def drops():
    print("start")
    for i, d in enumerate([Del("a"), Del("b")]): print(i, d.n)
    del d
    z = zip([Del("c")], [Del("d"), Del("e")])
    x = next(z); print("got", x[0].n, x[1].n); del x
    del z
    r = reversed([Del("f"), Del("g")]); print(next(r).n); print("next"); del r
    h = [Del("h")]; m = map(lambda x: x.n, h); print(list(m)); del m; print("map gone"); del h
    h = [Del("i")]; f = filter(lambda d: False, h); print(list(f)); del f; print("filter gone"); del h
    print("end")
drops()
def nested():
    return [(i, a, b) for i, (a, b) in enumerate(zip(reversed("abc"), map(lambda x: x + 1, range(3))))]
t("nested", nested)
t("deep", lambda: list(enumerate(enumerate(enumerate("ab")))))
t("keywords", lambda: (list(enumerate("ab", start=5)), list(zip("ab", "cd", strict=True))))
t("strict", lambda: list(zip("ab", "c", strict=True)))
t("strict2", lambda: list(zip("a", "cd", strict=True)))
t("arity", lambda: enumerate())
t("arity2", lambda: reversed("a", "b"))
t("arity3", lambda: filter(None))
t("arity4", lambda: map(str))
t("zip0", lambda: (list(zip()), list(zip("ab")), list(zip("ab", "cd", "ef"))))
star = ["ab"]
t("star", lambda: (list(enumerate(*star)), list(zip(*star, *star)), list(reversed(*star))))
t("sorted", lambda: (sorted(zip([3, 1, 2], "abc")), max(enumerate([5, 9, 2]), key=lambda p: p[1]), sum(map(len, ["a", "bcd"])), "".join(reversed("abc")), any(map(bool, [0, 1])), all(filter(None, [1]))))
t("rev", lambda: list(reversed(Rev())))
t("rev seq", lambda: (list(reversed(Seq(1, 2, 3))), list(enumerate(Seq(4, 5)))))
def unpack():
    a, b = enumerate("xy"); (c, d), = zip("p", "q"); *e, f = reversed([1, 2, 3])
    return a, b, c, d, e, f
t("unpack", unpack)
t("in", lambda: ((1, "b") in enumerate("ab"), 5 in reversed([1, 2]), ("a", "c") in zip("ab", "cd")))
t("set", lambda: sorted(set(zip("ab", range(2)))))
def shadow():
    enumerate = lambda x: "mine"
    return enumerate([1])
t("shadow", shadow)
def hidden():
    r = None
    def g():
        nonlocal r
        yield 1
        r = None
        yield 2
    r = enumerate(g())
    out = [next(r)]
    x = r; out.append(next(x)); return out, r
t("hidden", hidden)
def many():
    l = list(range(3000)); n = 0
    for _ in range(20):
        n += len(list(zip(l, l))) + len(list(enumerate(l))) + sum(reversed(l)) + sum(a for a, b in zip(l, reversed(l))) + len(list(map(str, l)))
    return n
t("many", many)
results = []
def work(k):
    l = list(range(500)); n = 0
    for _ in range(30):
        n += sum(i * x for i, x in enumerate(l)) + sum(a * b for a, b in list(zip(l, reversed(l))))
    results.append(n)
threads = [threading.Thread(target=work, args=(k,)) for k in range(4)]
for x in threads: x.start()
for x in threads: x.join()
print(results)
'''


def test_reverse_index_allocation_failure_is_not_exhaustion():
    from tests.python.runtime_body_model import RUNTIME, load_functions

    errors = []
    model = dict(py_int_from_i64=lambda index: None, ptr_is_null=lambda obj: obj is None,
                 py_err_occurred=lambda: bool(errors), null=lambda: None,
                 py_exc_new=lambda kind, message: kind, py_raise_owned=errors.append)
    load_functions(RUNTIME / "py_iter.py", {"_reverse_index"}, model)
    assert model["_reverse_index"](2**62) is None
    assert errors == [19]  # MemoryError
    errors[:] = [15]  # Preserve an existing OverflowError.
    assert model["_reverse_index"](2**62) is None
    assert errors == [15]


def test_builtin_iterators_match_cpython(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "iterators.py", tmp_path / "iterators.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=60, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
