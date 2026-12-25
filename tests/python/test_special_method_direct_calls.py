"""Special methods that are plain functions are called through their vector
entry, without the named protocol's frames, leases and argument tuple.

``c[i]``, ``c[i] = v``, ``x in c``, ``a + b``, ``bool(c)``, ``hash(c)`` and
``c(x)`` took 0.5 to 0.9 microseconds each; CPython takes about 0.04. The
selection is cached for each class and name until any class changes. What the
program prints, which covers the order of reflected methods, builtin bases,
descriptors, classes that change and operands that lose their other owners
during the call, must equal CPython's.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

PROGRAM = '''import gc

log = []


class Vec:
    def __init__(self, x):
        self.x = x

    def __repr__(self):
        return "Vec(" + repr(self.x) + ")"

    def __add__(self, other):
        log.append("add")
        if isinstance(other, Vec):
            return Vec(self.x + other.x)
        if isinstance(other, int):
            return Vec(self.x + other)
        return NotImplemented

    def __radd__(self, other):
        log.append("radd")
        if isinstance(other, (int, float)):
            return Vec(other + self.x)
        return NotImplemented

    def __mul__(self, other):
        log.append("mul")
        return NotImplemented

    def __sub__(self, other):
        return "sub", type(other).__name__

    def __iadd__(self, other):
        log.append("iadd")
        if other == 5:
            return NotImplemented
        self.x += 1
        return self

    def __neg__(self):
        return Vec(-self.x)

    def __invert__(self):
        return "invert"

    def __abs__(self):
        return abs(self.x)


class Sub(Vec):
    def __radd__(self, other):
        log.append("sub radd")
        return "sub first"


class Quiet(Vec):
    pass


class Other:
    def __rmul__(self, other):
        log.append("other rmul")
        return "other", type(other).__name__

    def __radd__(self, other):
        log.append("other radd")
        return NotImplemented

    def __rsub__(self, other):
        log.append("other rsub")
        return "rsub"


class Number(int):
    def __add__(self, other):
        log.append("number add")
        return NotImplemented


class Text(str):
    def __add__(self, other):
        log.append("text add")
        return NotImplemented

    def __getitem__(self, index):
        return "item" + str(index)


class Plain:
    pass


def attempt(name, call, text=True):
    log.clear()
    try:
        print(name, call(), log)
    except Exception as error:
        print(name, type(error).__name__, error if text else "", log)


def arithmetic():
    v, w, s, q, o, p = Vec(1), Vec(2), Sub(3), Quiet(4), Other(), Plain()
    attempt("v+w", lambda: v + w)
    attempt("v+1", lambda: v + 1)
    attempt("v+1.5", lambda: v + 1.5)
    attempt("v+True", lambda: v + True)
    attempt("v+big", lambda: v + 10 ** 30)
    attempt("1+v", lambda: 1 + v)
    attempt("1.5+v", lambda: 1.5 + v)
    attempt("big+v", lambda: 10 ** 30 + v)
    attempt("True+v", lambda: True + v)
    attempt("v+str", lambda: v + "a")
    attempt("str+v", lambda: "a" + v, False)
    attempt("list+v", lambda: [1] + v, False)
    attempt("v+list", lambda: v + [1])
    attempt("None+v", lambda: None + v)
    attempt("v+s", lambda: v + s)
    attempt("s+v", lambda: s + v)
    attempt("v+q", lambda: v + q)
    attempt("q+v", lambda: q + v)
    attempt("s+q", lambda: s + q)
    attempt("v*w", lambda: v * w)
    attempt("v*2", lambda: v * 2)
    attempt("2*v", lambda: 2 * v)
    attempt("v*o", lambda: v * o)
    attempt("o*v", lambda: o * v)
    attempt("3*o", lambda: 3 * o)
    attempt("v+o", lambda: v + o)
    attempt("v-o", lambda: v - o)
    attempt("p-o", lambda: p - o)
    attempt("o-p", lambda: o - p)
    attempt("p+p", lambda: p + p)
    attempt("p+v", lambda: p + v)
    attempt("n+1", lambda: Number(5) + 1)
    attempt("1+n", lambda: 1 + Number(5))
    attempt("n+v", lambda: Number(5) + v)
    attempt("n+o", lambda: Number(5) + o)
    attempt("t+t", lambda: Text("a") + "b")
    attempt("t[1]", lambda: Text("abc")[1])
    attempt("-v", lambda: (-v, ~v, abs(v)))
    attempt("+v", lambda: +v)
    attempt("-p", lambda: -p)


def inplace():
    v = Vec(1)
    log.clear()
    same = v
    v += 3
    print(v, v is same, log)
    v += 5
    print(v, v is same, log)
    o = Vec(7)
    o -= v
    print(o)
    try:
        o *= 2
    except TypeError as error:
        print(error)


class Box:
    def __init__(self):
        self.items = {}

    def __getitem__(self, key):
        if key == "missing":
            raise KeyError(key)
        if key == "stop":
            raise IndexError(key)
        return self.items.get(key, key)

    def __setitem__(self, key, value):
        if value is None:
            raise ValueError("none for " + str(key))
        self.items[key] = value
        return "ignored"

    def __delitem__(self, key):
        del self.items[key]

    def __contains__(self, key):
        if key == "bad":
            raise RuntimeError("bad key")
        if key == "list":
            return [0]
        if key == "empty":
            return []
        return key in self.items

    def __bool__(self):
        return len(self.items) != 0

    def __hash__(self):
        return -1

    def __eq__(self, other):
        return self is other


class BadBool:
    def __bool__(self):
        return 1


class BadHash:
    def __hash__(self):
        return "x"


class BigHash:
    def __hash__(self):
        return 10 ** 30 + 7


class RaisingBool:
    def __bool__(self):
        raise AttributeError("no truth")

    def __len__(self):
        return 3


def containers():
    b = Box()
    print(bool(b), "k" in b)
    b["k"] = 1
    b[2] = "two"
    print(bool(b), "k" in b, "list" in b, "empty" in b, b["k"], b[2], b[3:4], b[1, 2])
    del b["k"]
    attempt("missing", lambda: b["missing"])
    attempt("del", lambda: b.__delitem__("k"))
    attempt("bad", lambda: "bad" in b)
    attempt("not in", lambda: "k" not in b)

    def store():
        b[4] = None

    def remove():
        del b["none"]
    attempt("store", store)
    attempt("remove", remove)
    attempt("hash", lambda: (hash(b), hash(BigHash()) == hash(10 ** 30 + 7), {b: 1}[b]))
    attempt("bad hash", lambda: hash(BadHash()))
    attempt("bad bool", lambda: bool(BadBool()), False)
    attempt("bad if", lambda: 1 if BadBool() else 2, False)
    attempt("raising bool", lambda: bool(RaisingBool()))
    attempt("no item", lambda: Plain()[0])
    attempt("no contains", lambda: 1 in Plain())
    attempt("no hash", lambda: hash(Plain()) == hash(Plain()))
    attempt("no bool", lambda: (bool(Plain()), not Plain()))
    attempt("iterate", lambda: [x for x in Steps(3)])

    def no_store():
        Plain()[0] = 1
    attempt("no store", no_store)
    attempt("aug", lambda: augmented(b))


def augmented(b):
    b["n"] = 1
    b["n"] += 2
    return b["n"]


class Steps:
    def __init__(self, n):
        self.n = n

    def __iter__(self):
        return self

    def __next__(self):
        if self.n == 0:
            raise StopIteration
        self.n -= 1
        return self.n


class Call:
    def __init__(self, scale):
        self.scale = scale

    def __call__(self, x, y=10, *rest, key=1, **more):
        if x == "fail":
            raise ValueError("failed")
        return x, y, rest, key, sorted(more), self.scale


class Simple:
    def __call__(self, x, y=2):
        return x, y


class None_:
    __call__ = None
    __getitem__ = None
    __add__ = None
    __contains__ = None


class Static:
    @staticmethod
    def __call__(x):
        return "static", x

    @staticmethod
    def __getitem__(x):
        return "static item", x

    @classmethod
    def __contains__(cls, x):
        return x == cls.__name__


class Delegate:
    __getitem__ = Simple()
    __call__ = Simple()


def pick(flag, value):
    return value if flag else None


def calls():
    for flag in (True, True):
        c = pick(flag, Call(3))
        s = pick(flag, Simple())
        args = (4, 5, 6)
        attempt("c(1)", lambda: c(1))
        attempt("c()", lambda: c())
        attempt("c(1,2,3)", lambda: c(1, 2, 3, key=9, z=1))
        attempt("c(*)", lambda: c(*args, **{"key": 2}))
        attempt("c fail", lambda: c("fail"))
        attempt("s", lambda: (s(1), s(1, 2), s(1, y=3), s(x=1), s(y=1, x=2), s(*[7])))
        attempt("s many", lambda: s(1, 2, 3))
        attempt("s key", lambda: s(1, z=3))
        attempt("s none", lambda: s())
        attempt("map", lambda: list(map(s, [1, 2])))
        attempt("sorted", lambda: sorted([3, 1, 2], key=s))
    n, t, d, p = pick(True, None_()), pick(True, Static()), pick(True, Delegate()), pick(True, Plain())
    attempt("none call", lambda: n(1))
    attempt("none item", lambda: n[1])
    attempt("none add", lambda: n + 1)
    attempt("none in", lambda: 1 in n)
    attempt("static", lambda: (t(1), t[1], "Static" in t))
    attempt("delegate", lambda: (d(1), d[1]))
    attempt("plain call", lambda: p(1))


def changed_classes():
    class Late:
        def __getitem__(self, key):
            return "first", key

        def __call__(self, x):
            return "first", x

    class Next(Late):
        pass

    late, after = Late(), Next()
    print(late[1], after[1], late(1), after(1))
    Late.__getitem__ = lambda self, key: ("second", key)
    Late.__call__ = lambda self, x: ("second", x)
    print(late[1], after[1], late(1), after(1))
    Next.__getitem__ = lambda self, key: ("third", key)
    print(late[1], after[1])
    late.__class__ = Next
    print(late[1])
    late.__getitem__ = lambda key: "instance"
    late.__call__ = lambda x: "instance"
    print(late[1], late(1))
    del Late.__getitem__, Late.__call__
    print(after[1])
    attempt("deleted", lambda: after(1))
    Next.__add__ = lambda self, other: "added"
    print(after + 1)
    del Next.__add__
    attempt("no add", lambda: after + 1)


class Dies:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        try:
            raise KeyError(self.name)
        except KeyError as error:
            log.append("del " + str(error))

    def __getitem__(self, key):
        global shared, argument
        shared = argument = None
        junk = [str(i) for i in range(100)]
        if key.name == "raise":
            raise ValueError(self.name + key.name + str(len(junk)))
        return self.name + key.name + str(len(junk)) + str(len(log))

    def __add__(self, other):
        global shared, argument
        shared = argument = None
        junk = [str(i) for i in range(100)]
        log.append(self.name + other.name + str(len(junk)))
        return NotImplemented

    def __call__(self, other):
        return self[other]


class Reflect(Dies):
    def __radd__(self, other):
        log.append("radd " + self.name + other.name)
        return "reflected"


class Elsewhere:
    def __init__(self, name):
        self.name = name

    def __radd__(self, other):
        global shared, argument
        shared = argument = None
        log.append("elsewhere " + self.name + other.name)
        return "elsewhere"


def lifetimes():
    global shared, argument
    for operation in ("item", "add", "call", "elsewhere"):
        for name in ("arg", "raise"):
            log.clear()
            shared = Dies("shared ")
            argument = Elsewhere(name) if operation == "elsewhere" else Dies(name)
            try:
                if operation == "item":
                    print(shared[argument])
                elif operation == "call":
                    print(shared(argument))
                else:
                    print(shared + argument)
            except (ValueError, TypeError) as error:
                print(type(error).__name__, error)
            error = None
            print(shared, argument, [line for line in log if "del" not in line],
                  sorted(line for line in log if "del" in line))
    gc.collect()


def deep(n):
    class Chain:
        def __getitem__(self, i):
            return 0 if i == 0 else self[i - 1] + 1
    return Chain()[n]


def endless():
    class Chain:
        def __getitem__(self, i):
            return self[i + 1]
    try:
        Chain()[0]
    except RecursionError as error:
        return type(error).__name__


arithmetic()
inplace()
containers()
calls()
changed_classes()
lifetimes()
print(deep(200), endless())
'''

THREADS = '''
import threading


class Cell:
    def __init__(self):
        self.count = 0

    def __getitem__(self, index):
        return index

    def __add__(self, other):
        return other + 1

    def __call__(self, value):
        return value


def work(results, seed):
    total = 0
    for index in range(20000):
        cell = Cell()
        total += cell[index] + (cell + index) + cell(index) + seed
    results.append(total)


def change(stop):
    flip = 0
    while not stop.is_set():
        flip += 1
        Cell.__getitem__ = lambda self, index: index
        Cell.__add__ = lambda self, other: other + 1
        Cell.__call__ = lambda self, value: value
    return flip


results = []
stop = threading.Event()
changer = threading.Thread(target=change, args=(stop,))
workers = [threading.Thread(target=work, args=(results, seed)) for seed in range(3)]
changer.start()
for worker in workers:
    worker.start()
for worker in workers:
    worker.join()
stop.set()
changer.join()
print(sorted(results))
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program,settings", [
    ("special", PROGRAM, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"},
                          {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3", "PCC_GC_KNOWN_REF_CHECKS": "1"})),
    ("threads", THREADS, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
])
def test_special_methods_answer_as_in_cpython(tmp_path: Path, pcc_runtime_archive, name, program, settings):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / name
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for setting in settings:
        ran = subprocess.run([str(binary)], env=dict(os.environ, **setting),
                             capture_output=True, text=True, timeout=120)
        assert ran.returncode == 0, (setting, ran.stderr[-2000:])
        assert ran.stdout == expected.stdout, setting
