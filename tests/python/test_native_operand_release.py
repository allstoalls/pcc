"""Every statement releases the temporary objects it made.

The data model runs ``__del__`` when the last reference to an object goes
away. The programs count live objects after each statement, so a reference
that a lowering forgot to release shows up as a difference from CPython.
"""
from __future__ import annotations

import os
import subprocess
import sys

_STATEMENTS = '''\
class D:
    live = 0
    def __init__(self, v): self.v = v; D.live += 1
    def __del__(self): D.live -= 1
    def __repr__(self): return "D(%r)" % (self.v,)
def mk(): return [D(1)]
def a(): repr([D(1)])
def b(): repr((D(1),))
def c(): repr(([D(1)],))
def d(): repr([[D(1)]])
def e(): repr({1: D(1)})
def f(): str([D(1)])
def g(): "%s" % ([D(1)],)
def h(): f"{[D(1)]}"
def i(): x = mk(); y = x[:]; return y, x
def j(): print("", (mk(), mk()))
def k(): print((mk(), mk()))
def l(): t = (mk(), mk()); print(t)
def m(): print("a", mk())
def n(): print(mk())
def o(): print(i())
def p(): print("a", i())
def q(): t = i(); print("a", t)
def r(): repr({D(1)}); hash(D(2)); str(D(3)); format(D(4)); "{}".format(D(5)); "%r" % D(6)
def s(): bool([D(1)]); len([D(1)]); list([D(1)]); tuple([D(1)]); set([D(1)]); sorted([D(1)]); max([D(1)]); sum([1 for z in [D(1)]]); any([D(1)]); all([D(1)]); iter([D(1)]); next(iter([D(1)])); enumerate([D(1)]); zip([D(1)], [D(2)]); list(zip([D(1)], [D(2)])); dict([(1, D(1))]); reversed([D(1)]); isinstance(D(1), D); id(D(1)); type(D(1)); getattr(D(1), "v"); hasattr(D(1), "v"); callable(D(1)); print(D(1)); repr(D(1))
def t(): (1, D(1)) == (1, D(2)); [D(1)] == [D(2)]; {1: D(1)} == {1: D(2)}; D(1) in [D(2)]; D(1) in (D(2),); [D(1)] + [D(2)]; [D(1)] * 2; (D(1),) + (D(2),); D(1) is D(2); D(1) != D(2); [D(1)][0]; [D(1)][0:1]; (D(1), 2)[0]; {1: D(1)}[1]; (D(1),) * 2; not D(1); D(1) and D(2); D(1) or D(2); D(1) if D(2) else D(3)
def u():
    a, b = D(1), D(2); a, b = b, a; [a, b] = [b, a]; a, *b = [D(1), D(2), D(3)]; (a, b), c = (D(1), D(2)), D(3)
    for a in [D(1), D(2)]: pass
    for a, b in [(D(1), D(2))]: pass
    for i, a in enumerate([D(1)]): pass
    for a, b in zip([D(1)], [D(2)]): pass
    for a in {1: D(1)}.values(): pass
    for k, a in {1: D(1)}.items(): pass
    [z for z in [D(1)]]; {z: z for z in [D(1)]}; {z for z in [D(1)]}; list(z for z in [D(1)]); [z.v for z in [D(1)] if z]; list(map(id, [D(1)])); list(filter(None, [D(1)]))
def v():
    try: raise ValueError(D(1))
    except ValueError as e: pass
    try: raise ValueError(D(1), D(2)) from KeyError(D(3))
    except ValueError as e: e.args
    try: [D(1)][5]
    except IndexError: pass
    try: {1: D(1)}[2]
    except KeyError: pass
    try: D(1).zz
    except AttributeError: pass
    try: D(1)()
    except TypeError: pass
    try: D(1) + D(2)
    except TypeError: pass
    try: a, b = [D(1)]
    except ValueError: pass
    try: D(1) < D(2)
    except TypeError: pass
    try: int(D(1))
    except TypeError: pass
    try: [D(1)].index(D(2))
    except ValueError: pass
    try: next(iter([]), D(1)); next(iter([]))
    except StopIteration: pass
    try: sum([D(1)])
    except TypeError: pass
    try: "".join([D(1)])
    except TypeError: pass
    try: assert not D(1), D(2)
    except AssertionError: pass
def w():
    def f(a, b=None, *c, d=None, **e): return a
    f(D(1)); f(D(1), D(2), D(3), d=D(4), e=D(5)); f(*[D(1), D(2)], **{"d": D(3)}); f(a=D(1), b=D(2)); (lambda *a: a)(D(1)); (lambda a: a)(D(1))
def x():
    def g(a): yield a; yield D(2)
    for z in g(D(1)): pass
    next(g(D(1))); list(g(D(3))); y = g(D(4)); next(y); y.close(); del y
for q0 in (a, b, c, d, e, f, g, h, i, j, k, l, m, n, o, p, q, r, s, t, u, v, w, x):
    q0()
    print(q0.__name__, D.live)
    D.live = 0
'''

_AUGMENTED = '''\
class D:
    live = 0
    def __init__(self, v): self.v = v; D.live += 1
    def __del__(self): D.live -= 1
    def __add__(self, o): return D(self.v + (o.v if isinstance(o, D) else o))
    def __pow__(self, o): return D(self.v ** o)
    def __iadd__(self, o):
        self.v += o.v if isinstance(o, D) else o
        return self
    def __matmul__(self, o): return D(self.v * o)
class Im(D):
    __iadd__ = None
class P(D):
    def __isub__(self, o): return D(self.v - o)
class K:
    def __init__(self): self.n = 1 << 70; self.v = 1.5; self.d = D(1); self.l = [1]; self.s = "a"; self.p = P(9)
    def own(self, g):
        self.n += 1 << 75; self.v += g; self.d += D(2); self.l += [g]; self.s += "b"; self.d **= 2; self.p -= 1; self.v *= 3; self.n **= 2
        return self
class R:
    __slots__ = ("n",)
    @property
    def x(self): return self.n
    @x.setter
    def x(self, v):
        if v > 100: raise ValueError("big")
        self.n = v
def make(): return K()
def run():
    k = K()
    k.n += 1 << 75; k.v += 2.5; k.d += D(5); k.l += [2, 3]; k.s += "zz"; k.d **= 2; k.d @= 3
    k.v -= 1; k.p -= 4
    print(k.n, k.v, k.d.v, k.l, k.s, k.p.v)
    k = K().own(2.0)
    print(k.n, k.v, k.d.v, k.l, k.s, k.p.v)
    make().d += D(3)
    d = {"a": 1 << 70, 2.5: [1], "o": D(4), "f": 1.5}
    d["a"] += 1 << 70; d[2.5] += (7,); d["o"] += D(1); d["o"] **= 2; d["f"] *= 2; d["f"] //= 1
    print(d["a"], d[2.5], d["o"].v, d["f"])
    l = [D(1), 1 << 70, 2.5, "x"]
    l[0] += D(6); l[1] *= 1 << 10; l[2] /= 2; l[3] *= 3; l[-1] += "!"
    print(l[0].v, l[1:])
    q = [1, 2, 3, 4]
    q[1:3] += [9, 9]; q[::2] *= 1
    print(q)
    r = R(); r.n = 1; r.x += 5
    try: r.x += 1000
    except ValueError as e: print(e, r.x)
    for f in (lambda: aug_missing(k), lambda: aug_key(d), lambda: aug_bad(d), lambda: aug_tuple(), lambda: aug_idx(l)):
        try: f()
        except Exception as e: print(type(e).__name__, e)
def aug_missing(k): k.zz += D(1)
def aug_key(d): d["zz"] += D(1)
def aug_bad(d): d["a"] += D(1)
def aug_tuple():
    t = (D(1), [1])
    t[1] += [2]
def aug_idx(l): l[99] += D(2)
run()
import gc
gc.collect()
print(D.live)
'''

_CONTAINERS = '''\
class D:
    live = 0
    def __init__(self, v): self.v = v; D.live += 1
    def __del__(self): D.live -= 1
    def __eq__(self, o):
        if self.v == "bad": raise ValueError("bad eq")
        return isinstance(o, D) and o.v == self.v
    def __repr__(self): return "D(%r)" % (self.v,)
    def __bool__(self):
        if self.v == "bad": raise ValueError("bad bool")
        return self.v != 0
class H:
    def __init__(self): self.l = [D(1), D(2)]; self.d = {}
def mk(): return [D(5), D(6)]
def show(f, *a):
    try: r = repr(f(*a))
    except Exception as e: r = type(e).__name__ + " " + str(e)
    print(f.__name__, r)
def ins(x): x.insert(0, D(9)); x.insert(100, D(8)); return x
def rem(x): x.remove(D(2)); return x
def rembad(x): x.remove(D(77)); return x
def remexc(x): x.remove(D("bad"))
def idx(x): return x.index(D(2)), x.count(D(1)), x.index(D(2), 0, 5), x.index(D(2), -1)
def idxbad(x): return x.index(D(50))
def idxrange(x): return x.index(D(1), 1)
def cntexc(x): return x.count(D("bad"))
def tmp(x): return mk().index(D(6)), mk().count(D(5)), mk().insert(0, D(1)), mk().clear(), mk().reverse()
def attr(x):
    h = H(); h.l.insert(1, D(3)); h.l.remove(D(1)); h.l.reverse(); h.d.update(a=D(4), b=D(5)); h.d.update({"c": D(1)})
    return h.l, h.d, h.l.index(D(3))
def typed(x):
    y = [D(1)]; y.insert(0, D(2)); y.remove(D(1)); n = y.count(D(2)); y.clear(); y.insert(0, 1.5); y.insert(0, 1 << 70)
    return y, n, y.index(1.5), y.count(1 << 70), y.index(1 << 70)
def truth(x): return bool(D(0)), bool(D(1)), bool(D(0) or D(1)), bool(D(1) and D(0)), bool([]), bool(mk()), bool(""), bool(1 << 70), bool(0.0), bool(x or D(0))
def truthbad(x): return bool(D("bad"))
def lits(x): return (x or "q"), ("" or x), len(x or ""), bool(x[0:0] or ""), (x and "s"), len((x and [D(1)]) or ())
def stores(x):
    h = H(); h.l[0] = D(7); h.d[D(1).v] = D(8); h.d[1.5] = 2.5; h.l[1:] = [D(3)]
    return h.l, h.d
def storebad(x): H().l[9] = D(1)
def storebad2(x): H().d[[1]] = D(1)
def raises(x): raise h2(x).err(D(3))
def h2(x): return R()
class R:
    def err(self, v): return ValueError(v.v)
def cond(x): return (D(1) if x else 5), (D(1) if not x else (1 << 70) * 2), (x[0] if x else "")
for f in (ins, rem, rembad, remexc, idx, idxbad, idxrange, cntexc, tmp, attr, typed, truth, truthbad, lits, stores, storebad, storebad2, raises, cond):
    show(f, [D(1), D(2)])
    print(D.live)
class J:
    def __init__(self): self.d = {"a": D(1), "b": D(2)}; self.s = {1, 2}
def dm(x):
    j = J(); p = j.d.pop("a"); q = j.d.popitem(); j.d.update(z=D(3)); j.d.update({"y": D(4)}, w=D(5)); n = len(j.d); j.d.clear()
    return p, q, n, j.d
def dmbad(x): return J().d.pop("zz")
def dmbad3(x): return {}.popitem()
def dmtmp(x): return {D(1).v: D(2)}.pop(1), dict(a=D(3)).popitem(), J().d.clear()
def dmd(x):
    d = J().d
    d.update(q=D(1)); d.update(b=D(7)); r = d.pop("b"); e = d.pop("nope", D(8)); f = d.setdefault("q", D(9)); g = d.setdefault("r", D(9)); h = d.get("zz", D(3))
    return d, r, e, f, g, h
def sm(x):
    j = J(); j.s.add((1, 1 << 70)); j.s.discard(1); j.s.update([5]); j.s.remove(2)
    return sorted(map(str, j.s)), len(j.s)
for f in (dm, dmbad, dmbad3, dmtmp, dmd, sm):
    show(f, [D(1), D(2)])
    print(D.live)
class C2:
    def clear(self): print("cleared"); return 5
    def sort(self): return 6
class Z: pass
class O:
    def __init__(self): self.c = C2(); self.t = {1}; self.l = [3, 1, 2]; self.m = [D(1), D(2)]
def cl(x):
    o = O(); o.c.clear(); o.t.clear(); o.l.sort(reverse=True); r = o.l[:]; o.l.sort(key=lambda v: -v % 3); o.m.sort(key=lambda v: -v.v); o.l.sort()
    return o.t, r, o.l, o.m, o.c.sort()
def clbad(x):
    z = Z(); z.q = Z(); z.q.clear()
def sortbad(x): o = O(); o.l.append("a"); o.l.sort()
def sortbad2(x): o = O(); o.m.sort(key=lambda v: v.zz)
for f in (cl, clbad, sortbad, sortbad2):
    show(f, [D(1), D(2)])
    print(D.live)
'''

_COMPARISONS = '''\
class D:
    live = 0
    def __init__(self, v): self.v = v; D.live += 1
    def __del__(self): D.live -= 1
class L(D):
    def __lt__(self, o): return self.v < o.v
class O:
    def __init__(self, n, c=D): self.m = c(n)
def a(): x = [D(1), D(2)]; return len(sorted(x, key=lambda v: (v.v, v)))
def b(): k = lambda v: (v.v, v); k(D(1))
def c(): k = lambda v: v; k(D(1))
def d(): x = [L(1), L(2)]; return len(sorted(x, key=lambda v: v))
def e(): x = [L(1), L(2)]; x.sort(key=lambda v: v)
def f(): x = [O(1, L), O(2, L)]; x.sort(key=lambda v: v.m)
def g(): x = [O(1), O(2)]; x[0].m < x[1].m
def h(): x = [D(1), D(2)]; x[0] < x[1]
def i(): x = [D(1), D(2)]; (1, x[0]) < (1, x[1])
def j(): x = [D(1), D(2)]; (1, x[0]) < (2, x[1])
def k(): x = [D(1), D(2)]; (1, x[0]) == (1, x[1])
def l(): k = lambda v: (v.v, v); x = D(1); y = k(x); z = k(x)
def m(): k = lambda v: [v]; x = D(1); y = k(x); z = k(x)
def n(): x = [D(1), D(2)]; y = sorted([(q.v, q) for q in x])
def o(): x = [(1, D(1)), (2, D(2))]; x.sort()
def p(): x = [(1, 5, D(1)), (2, 4, D(2))]; x.sort()
def q(): x = [(D(1), 5), (D(2), 4)]; sorted(x)
def fn(v): return (v.v, v)
def r(): x = [D(1), D(2)]; x.sort(key=fn)
def s(): fn(D(1))
T = (a, b, c, d, e, f, g, h, i, j, k, l, m, n, o, p, q, r, s)
for q in T:
    try: q()
    except Exception as x: print(q.__name__, type(x).__name__, x)
    print(q.__name__, D.live)
    D.live = 0; L.live = 0
'''

_PRINT = '''\
class D:
    live = 0
    def __init__(self, v): self.v = v; D.live += 1
    def __del__(self): D.live -= 1
class W:
    def __init__(self): self.parts = []
    def write(self, s): self.parts.append(s)
    def flush(self): self.parts.append("F")
def f():
    w = W(); print(D(1).v, len([D(2)]), file=w); print("a", 1.5, 2**70, True, None, file=w, sep=str(D(3).v), end="!" * 3, flush=True)
    return "".join(w.parts)
def g(): print(1.5, 2**70); print(2.5); print(2**70); print(D(4).v); print(*[1, 2], sep="-" * 2)
for q in (f, g):
    try: print(q.__name__, q())
    except Exception as x: print(q.__name__, type(x).__name__, x)
    print(D.live)
    D.live = 0
'''


def _native_output(tmp_path, name, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(source)],
        capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_statements_release_their_temporaries(tmp_path):
    expected, native = _native_output(tmp_path, "statements", _STATEMENTS)
    assert native == expected


def test_augmented_assignment_releases_its_operands(tmp_path):
    expected, native = _native_output(tmp_path, "augmented", _AUGMENTED)
    assert native == expected


def test_container_methods_release_their_operands(tmp_path):
    expected, native = _native_output(tmp_path, "containers", _CONTAINERS)
    assert native == expected


def test_sequence_ordering_releases_its_items(tmp_path):
    expected, native = _native_output(tmp_path, "comparisons", _COMPARISONS)
    assert native == expected


def test_print_releases_its_arguments(tmp_path):
    expected, native = _native_output(tmp_path, "print", _PRINT)
    assert native == expected
