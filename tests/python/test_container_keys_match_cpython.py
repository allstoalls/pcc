"""Dicts and sets of keys that are neither strs nor small ints, as in CPython.

A key of another type is hashed first, and one transaction on the table does
the rest unless code of the program must compare two keys. OPERATIONS_PROGRAM
goes through every operation with keys of each type, equal keys of other
types, hashes that fail, and four threads. In REBINDING_PROGRAM the ``__hash__``
or the ``__eq__`` of the key drops the last other owners of the container and
of the key itself, which are global names.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

OPERATIONS_PROGRAM = r'''
import threading


class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y

    def __hash__(self):
        return hash((self.x, self.y))

    def __eq__(self, other):
        if not isinstance(other, Point):
            return NotImplemented
        return self.x == other.x and self.y == other.y

    def __repr__(self):
        return "Point(%r, %r)" % (self.x, self.y)


class Counted:
    hashes = 0
    equals = 0

    def __init__(self, value):
        self.value = value

    def __hash__(self):
        Counted.hashes += 1
        return 5

    def __eq__(self, other):
        Counted.equals += 1
        return isinstance(other, Counted) and self.value == other.value

    def __repr__(self):
        return "Counted(%r)" % (self.value,)


class Plain:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


class Name(str):
    pass


class Pair(tuple):
    pass


class Number(int):
    pass


class Real(float):
    pass


class Loud(str):
    def __hash__(self):
        return 77


class OnlyEq:
    def __eq__(self, other):
        return True


class NoHash:
    __hash__ = None


class BadHash:
    def __hash__(self):
        raise ValueError("no hash today")


class WrongHash:
    def __hash__(self):
        return "7"


class BigHash:
    def __hash__(self):
        return 2 ** 70 + 3


class MinusOne:
    def __hash__(self):
        return -1


class BadEq:
    def __init__(self, name):
        self.name = name

    def __hash__(self):
        return 9

    def __eq__(self, other):
        raise KeyError("eq of " + self.name)

    def __repr__(self):
        return self.name


class Child(Point):
    pass


class Metered(type):
    def __hash__(cls):
        return 1234


class OfMeta(metaclass=Metered):
    pass


def not_a_number(text):
    return float(text)


NAN = not_a_number("nan")
first, second = Plain("first"), Plain("second")
GROUPS = [
    ("tuples", [(1, 2), (1, "a"), (), ((1, 2), (3, (4, 5))), (1.5, None, True), (b"x", "x"), (NAN,), (first, 1)],
     [(1, 2), (1, "a"), (), ((1, 2), (3, (4, 5))), (1.5, None, True), (b"x", "x"), (not_a_number("nan"),), (second, 1), (2, 1)]),
    ("same hash other type", [1, "1", (1, 2), 2.0, b"b"], [1.0, True, (1.0, 2), (True, 2.0), 2, "b", Number(1), Real(2.0), Number(7)]),
    ("floats", [0.0, 1.5, -2.25, NAN, 1e300, float("inf")], [-0.0, 0, 1.5, -2.25, NAN, not_a_number("nan"), 1e300, float("inf"), -float("inf"), 3.5]),
    ("bytes", [b"", b"a", b"ab" * 40], [b"", b"a", b"ab" * 40, b"b", "a", ""]),
    ("none and bools", [None, False], [None, 0, 0.0, False, True, (None,)]),
    ("big ints", [2 ** 61 - 1, 2 ** 61, 2 ** 64, -(2 ** 70), -1, -2], [0, 1, 2 ** 64, -(2 ** 70), -1, -2, 2 ** 61, float(2 ** 64), 2 ** 61 - 1]),
    ("objects", [first, Point(1, 2), Child(3, 4)], [first, second, Point(1, 2), Point(3, 4), Child(1, 2), Point(2, 1)]),
    ("subclasses", [Name("n"), Pair((1, 2)), Number(5), Real(2.5), Loud("l")], ["n", (1, 2), 5, 5.0, 2.5, "l", Loud("l"), Name("n"), Pair((1, 2))]),
    ("classes and functions", [Point, len, OfMeta], [Point, Plain, len, print, OfMeta]),
    ("frozensets", [frozenset({1, 2}), frozenset()], [frozenset({2, 1}), frozenset(), frozenset({(1, 2)}), {1, 2}, set(), {(1, 2)}]),
    ("nested", [((((((((((1,),),),),),),),),),), ((((1.0,),),),)], [((((((((((1,),),),),),),),),),), ((((((((((1.0,),),),),),),),),),), ((((1,),),),), ((((2,),),),)]),
]


def outcome(f, *args):
    try:
        return f(*args)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def deleted(d, key):
    d = dict(d)
    del d[key]
    return d


def stored(d, key):
    d = dict(d)
    d[key] = "new"
    return d


def popped(d, key):
    d = dict(d)
    return d.pop(key), d


def popped_or(d, key):
    d = dict(d)
    return d.pop(key, "default"), d


def defaulted(d, key):
    d = dict(d)
    return d.setdefault(key, "default"), d


def added(d, key):
    s = {*d}
    s.add(key)
    return len(s), key in s


def removed(d, key):
    s = {*d}
    s.remove(key)
    return len(s), key in s


def discarded(d, key):
    s = {*d}
    s.discard(key)
    return len(s), key in s


OPERATIONS = [
    ("read", lambda d, k: d[k]), ("get", lambda d, k: d.get(k)), ("get default", lambda d, k: d.get(k, "default")),
    ("in", lambda d, k: k in d), ("in set", lambda d, k: k in {*d}), ("in frozenset", lambda d, k: k in frozenset(d)),
    ("delete", deleted), ("store", stored), ("pop", popped), ("pop default", popped_or), ("setdefault", defaulted),
    ("add", added), ("remove", removed), ("discard", discarded), ("many", lambda d, k: {k: 1, **d}),
    ("comprehension", lambda d, k: {x: x == k for x in [*d, k]}), ("set comprehension", lambda d, k: len({x for x in [*d, k]})),
    ("dict view", lambda d, k: k in d.keys()), ("update", lambda d, k: {**d, **{k: 2}}),
]


def operations():
    for name, keys, asked in GROUPS:
        table = {}
        for place, key in enumerate(keys):
            table[key] = place
        for key in asked:
            for what, f in OPERATIONS:
                print(name, repr(key), what, outcome(f, table, key))


def big_tables():
    makers = [lambda n: (n, n + 1), lambda n: n + 0.5, lambda n: b"%d" % n, lambda n: Point(n, -n), lambda n: (n, (str(n), float(n))),
              lambda n: Number(n), lambda n: Name("k%d" % n)]
    for make in makers:
        table, members = {}, set()
        for n in range(300):
            table[make(n)] = n
            members.add(make(n))
        assert len(table) == len(members) == 300
        for n in range(0, 300, 3):
            del table[make(n)]
            members.remove(make(n))
        found = [n for n in range(300) if make(n) in table]
        assert found == [n for n in range(300) if make(n) in members] == [n for n in range(300) if n % 3]
        assert [table[make(n)] for n in found] == found and [table.get(make(n), -1) for n in range(0, 9)] == [-1, 1, 2, -1, 4, 5, -1, 7, 8]
        for n in range(300):
            table.setdefault(make(n), -n)
            members.add(make(n))
        print(repr(make(7)), len(table), len(members), sum(table.values()), list(table)[-2:])


def calls():
    # Each operation hashes the key once.
    table = {Counted(n): n for n in range(4)}
    members = set(table)
    for name, f in OPERATIONS[:4]:
        for value in (2, 9):
            Counted.hashes = Counted.equals = 0
            key = Counted(value)
            answer = outcome(f, table, key)
            print("calls", name, value, answer, Counted.hashes, Counted.equals)
    for name, f in (("add", members.add), ("in", members.__contains__), ("discard", members.discard), ("remove", members.remove)):
        for value in (2, 9):
            Counted.hashes = Counted.equals = 0
            answer = outcome(f, Counted(value))
            # The number of comparisons depends on the places in the table.
            print("calls set", name, value, answer, Counted.hashes, Counted.equals > 0)
    for name, f in (("store", table.__setitem__), ("setdefault", table.setdefault), ("pop", table.pop), ("del", table.__delitem__)):
        for value in (2, 9):
            Counted.hashes = Counted.equals = 0
            key = Counted(value)
            answer = outcome(f, key, "new") if name != "del" else outcome(f, key)
            print("calls", name, value, answer, len(table), Counted.hashes, Counted.equals)
    same = Counted(1)
    table[same] = 1
    held = next(k for k in table if k.value == 1)
    Counted.hashes = Counted.equals = 0
    print("identical", table[held], held in table, Counted.hashes, Counted.equals)


def failures():
    keys = [[], {}, set(), bytearray(b"a"), OnlyEq(), NoHash(), BadHash(), WrongHash(), ([],), (1, (2, {})), BadEq("new"), 9, slice(1, 2), (slice(1, []),)]
    table = {BadEq("old"): 0, 8: 9, "a": 1}
    for key in keys:
        text = type(key).__name__ if not isinstance(key, tuple) else repr(key)
        for what, f in OPERATIONS:
            if what in ("dict view", "many", "comprehension", "set comprehension", "update", "in frozenset"):
                continue
            print("failure", text, what, outcome(f, table, key) if text != "slice" or "KeyError" in str(outcome(f, table, key)) else "ran")
    print(len(table), sorted(str(k) for k in table))
    big, small = BigHash(), MinusOne()
    print({big: 1}[big], {small: 1}[small], hash(big), hash(small), big in {big}, small in {small})


class Shifting:
    pass


def changed_classes():
    # What decides the hash of an object follows its class.
    thing = Shifting()
    table = {thing: "place"}
    print(table[thing], thing in table, hash(thing) == object.__hash__(thing))
    Shifting.__hash__ = lambda self: 41
    print(hash(thing), thing in table, table.get(thing))
    table = {thing: "function"}
    print(table[thing], Shifting() in table)
    Shifting.__eq__ = lambda self, other: isinstance(other, Shifting)
    print(Shifting() in table, table[Shifting()], Shifting() in {thing})
    Shifting.__hash__ = None
    print(outcome(lambda: table[thing]), "|", outcome(lambda: thing in {1}))
    del Shifting.__hash__
    del Shifting.__eq__
    table = {thing: "again"}
    print(table[thing], Shifting() in table, thing in {thing})

    class Under(Shifting):
        pass

    under = Under()
    table = {under: 1}
    print(table[under])
    Shifting.__hash__ = lambda self: 43
    print(hash(under), hash(thing))
    Under.__hash__ = lambda self: 44
    print(hash(under), hash(thing))


def threads():
    shared, members = {}, set()
    problems = []

    def work(part):
        for n in range(600):
            key, point, number = (part, n), Point(part, n), part * 1000 + n + 0.5
            shared[key] = n
            shared[point] = n
            members.add(key)
            members.add(number)
            if shared.get(key) != n or shared[point] != n or key not in members or number not in members:
                problems.append((part, n))
            if n % 3 == 0:
                del shared[key]
                members.discard(number)
                if shared.pop(point, None) != n or shared.setdefault(point, -1) != -1:
                    problems.append((part, n, "pop"))

    workers = [threading.Thread(target=work, args=(part,)) for part in range(4)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    print("threads", problems, len(shared), len(members))


operations()
big_tables()
calls()
failures()
changed_classes()
threads()
'''

REBINDING_PROGRAM = r'''
import gc, sys

log = []


class Key:
    def __init__(self, name, change=None):
        self.name = name
        self.change = change

    def __hash__(self):
        if self.change is not None:
            change, self.change = self.change, None
            change()
        return 7

    def __eq__(self, other):
        if self.change is not None:
            change, self.change = self.change, None
            change()
        return self.name == other.name

    def __del__(self):
        log.append("del " + self.name)


def fresh():
    return {Key("old"): Key("value of old"), "s": 1}


D = fresh()
S = {Key("in set"), 3}
K = None


def rebind():
    global D, S, K, DEFAULT
    D = {}
    DEFAULT = None
    S = set()
    K = None
    gc.collect()
    junk = [object() for _ in range(200)]


def attempt(name, f):
    for when in ("hash", "eq", "missing hash", "missing eq"):
        one(name, f, when)


DEFAULT = None


def one(name, f, when):
    global D, S, K, DEFAULT
    DEFAULT = Key("default")
    if True:
        D = fresh()
        S = {Key("in set"), 3}
        K = Key("absent" if "missing" in when else "old" if "set" not in name else "in set", rebind)
        if "eq" in when:
            change, K.change = K.change, None
            hash(K)
            for k in list(D) + list(S):
                if isinstance(k, Key):
                    k.change = change
            k = None
        del log[:]
        try:
            print(name, when, repr(f()).split(" at 0x")[0].split(".")[-1], sorted(log))
        except Exception as error:
            print(name, when, type(error).__name__, [getattr(a, "name", a) for a in error.args], sorted(log))
        error = None


def store():
    D[K] = "new"


def store_global():
    D[K] = DEFAULT


def delete():
    del D[K]


def discard():
    S.discard(K)


def remove():
    S.remove(K)


def add():
    S.add(K)


attempt("get", lambda: D[K])
attempt("get default", lambda: D.get(K, "none"))
attempt("in", lambda: K in D)
attempt("store", store)
attempt("delete", delete)
attempt("pop", lambda: D.pop(K))
attempt("pop default", lambda: D.pop(K, 5))
attempt("setdefault", lambda: D.setdefault(K, "set"))
attempt("in set", lambda: K in S)
attempt("discard set", discard)
attempt("remove set", remove)
attempt("add set", add)
attempt("pop global default", lambda: D.pop(K, DEFAULT))
attempt("get global default", lambda: D.get(K, DEFAULT))
attempt("setdefault global", lambda: D.setdefault(K, DEFAULT))
attempt("store global", store_global)
'''


@pytest.mark.parametrize("program", (OPERATIONS_PROGRAM, REBINDING_PROGRAM), ids=("operations", "rebinding"))
def test_keys_of_other_types_match_cpython(tmp_path, pcc_runtime_archive, program):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "keys.py", tmp_path / "keys.out"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=120)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
