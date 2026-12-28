"""A loop sees the end of a generator without a StopIteration, a generator is
made in one step, and nothing of this shows in a program."""

import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

PROGRAM = r'''
import gc
import sys
import threading
import weakref


def t(name, f):
    try:
        print(name, f())
    except BaseException as e:
        print(name, type(e).__name__, e, type(e.__context__).__name__, type(e.__cause__).__name__)


class Held:
    live = 0

    def __init__(self, n=0):
        self.n = n
        Held.live += 1

    def __del__(self):
        Held.live -= 1


def items(n, last=None):
    for i in range(n):
        yield i
    return last


def none():
    return 5
    yield


def fails(n):
    yield n
    raise ValueError(n)


def stops(n):
    yield n
    raise StopIteration(n)


def many(a, b=2, *c, d, e=5, **f):
    x = yield a, b, c, d, e, f
    y = yield x
    return x, y


def owner(held):
    yield held.n


def catches(log):
    try:
        yield 1
        yield 2
    except GeneratorExit:
        log.append("closed")
        raise
    finally:
        log.append("finally")


def outer(n):
    got = yield from items(n, "inner value")
    yield got
    got = yield from none()
    yield got


def loop(it):
    out = []
    for x in it:
        out.append(x)
    return out


t("loop", lambda: (loop(items(3)), loop(items(0)), loop(none()), loop(items(2, Held()))))
t("held", lambda: Held.live)
t("outer", lambda: loop(outer(2)))
t("fails", lambda: loop(fails(1)))
t("stops", lambda: loop(stops(1)))


def twice():
    g = items(2, "v")
    return loop(g), loop(g), next(g, "default"), list(g)


t("twice", twice)


def ends():
    g = items(1, "value")
    out = [next(g)]
    try:
        next(g)
    except StopIteration as e:
        out.append((e.value, e.args))
    try:
        next(g)
    except StopIteration as e:
        out.append((e.value, e.args))
    return out


t("ends", ends)


def mixed():
    g = many(1, d=4, z=9)
    out = [next(g), g.send("x")]
    try:
        g.send("y")
    except StopIteration as e:
        out.append(e.value)
    return out


t("mixed", mixed)
t("consumers", lambda: (
    list(items(3, 1)), tuple(items(3, 1)), sorted(set(items(3, 1))), sorted(frozenset(items(3, 1))), sum(items(3, 1)),
    max(items(3, 1)), min(items(3, 1)), any(items(3, 1)), all(items(3, 1)), sorted(items(3, 1), reverse=True), 2 in items(3, 1),
    7 in items(3, 1), dict.fromkeys(items(3, 1), 0), [x for x in items(3, 1)], {x: x for x in items(2, 1)}, bytes(items(3, 1)),
    "".join(str(x) for x in items(3, 1)), list(zip(items(3), items(2))), list(map(str, items(2))), list(enumerate(items(2))),
    {0, 1, 2}.issuperset(items(3)), {0, 1}.issubset(items(3)), {1}.isdisjoint(items(1)), {0, 5}.union(items(2)) == {0, 1, 5},
    {0, 5}.intersection(items(2)), {0, 5}.difference(items(2)), {0, 5} ^ set(items(1)), [*items(2), *items(1)], (*items(2),)))
t("empty max", lambda: max(items(0)))
t("empty min", lambda: min(x for x in ()))
for f in (list, tuple, set, frozenset, sum, max, min, all, sorted, dict.fromkeys, bytes, "".join, {1}.issuperset, {1}.union, {1}.issubset):
    t("failing", lambda: f(fails(1)))
t("in failing", lambda: 5 in fails(1))
t("unpack", lambda: (lambda a, b: (a, b))(*items(2)))


class Sub(dict):
    pass


class T(tuple):
    pass


t("subclasses", lambda: (Sub.fromkeys(items(2)), T(items(2)), Sub.fromkeys(none())))
t("sub failing", lambda: Sub.fromkeys(fails(1)))
t("tuple failing", lambda: T(fails(1)))


def busy():
    def g():
        yield 1
        for x in me[0]:
            yield x
    me = [g()]
    return loop(me[0])


t("busy", busy)


def busy_next():
    def g():
        yield 1
        try:
            next(me[0])
        except ValueError as e:
            yield str(e)
    me = [g()]
    return loop(me[0])


t("busy next", busy_next)


def in_handler():
    def g():
        try:
            yield 1
        except KeyError:
            yield 2
        try:
            raise OSError("inside")
        except OSError:
            yield type(sys.exc_info()[1]).__name__
    try:
        raise KeyError("outside")
    except KeyError:
        out = loop(g())
        return out, type(sys.exc_info()[1]).__name__


t("in handler", in_handler)


def left_early():
    log = []
    for x in catches(log):
        break
    gc.collect()
    for x in catches(log):
        pass
    return log


t("left early", left_early)


def owners():
    held = Held(7)
    seen = weakref.ref(held)
    g = owner(held)
    del held
    alive = seen() is not None
    out = loop(g)
    gone = seen() is None
    del g
    return alive, out, gone, seen() is None, Held.live


t("owners", owners)


def unstarted():
    held = Held(7)
    seen = weakref.ref(held)
    g = owner(held)
    del held, g
    return seen() is None, Held.live


t("unstarted", unstarted)


def cycle():
    box = []
    held = Held()
    seen = weakref.ref(held)

    def g(own, kept):
        yield own, kept
    x = g(box, held)
    box.append(x)
    del x, box, held
    gc.collect()
    return seen() is None


t("cycle", cycle)
t("names", lambda: (items(1).__name__, many(1, d=1).__qualname__, items(1).gi_code.co_varnames[:2], items(1).gi_running))
t("bad call", lambda: items())
t("refs", lambda: [sys.getrefcount(h) - sys.getrefcount(object()) for h in [Held()] for g in [owner(h)]])


class Tree:
    def __init__(self, left, value, right):
        self.left, self.value, self.right = left, value, right

    def __iter__(self):
        if self.left:
            yield from self.left
        yield self.value
        if self.right:
            for x in self.right:
                yield x


def build(lo, hi):
    if lo >= hi:
        return None
    mid = (lo + hi) // 2
    return Tree(build(lo, mid), mid, build(mid + 1, hi))


t("tree", lambda: (list(build(0, 20)), sum(build(0, 300))))
results = []


def work(k):
    n = 0
    for i in range(3000):
        n += sum(items(i % 5, k)) + len(loop(x for x in range(i % 4)))
        for a, b in zip(items(i % 3), items(3)):
            n += a * b
    results.append(n)


threads = [threading.Thread(target=work, args=(k,)) for k in range(4)]
for x in threads:
    x.start()
for x in threads:
    x.join()
print(results, Held.live)
'''


def _function(text, name):
    found = re.search(r"^define[^\n]*@" + re.escape(name) + r"\(.*?^}", text, re.M | re.S)
    assert found, name
    return found.group(0)


def test_objects_go_into_the_frame_in_one_step(tmp_path):
    source, output = tmp_path / "made.py", tmp_path / "made.ll"
    source.write_text(
        "def objects(a, b):\n    c = yield a\n    yield b, c\n\n\n"
        "def closed(a):\n    def f():\n        return a\n    yield f\n\n\n"
        "print(list(objects(1, 2)), len(list(closed(3))))\n", encoding="utf-8")
    compile_python(str(source), str(output), backend="self", ir_scaffold_mode="on", emit_llvm_only=True)
    text = output.read_text(encoding="utf-8")
    made = _function(text, "user_made_objects")
    call = re.search(r"@py_gen_make\(ptr %[^,]+, i64 (\d+), ptr %[^,]+, ptr [^\n]*, i64 (\d+)\)", made)
    assert call, made
    shape = int(call.group(1))
    assert shape & 0xFFFFF == 2 and 2 < (shape >> 20) & 0xFFFFF <= shape >> 40
    assert int(call.group(2)) == 33554432
    assert "@py_gen_inline_frame_new(" not in made and "@pcc_gc_store_root" not in made
    # The cell that the inner function shares is made first.
    assert "@py_gen_make(" not in _function(text, "user_made_closed") or "@py_list_new(" not in _function(text, "user_made_closed")


@pytest.mark.pcc_gate(native_cpu=True)
def test_generators_match_cpython(tmp_path, pcc_runtime_archive):
    source, binary = tmp_path / "ends.py", tmp_path / "ends.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=60, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
