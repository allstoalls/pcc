"""A copy or merge of a whole dict takes the entries with their hashes, as in CPython.

WHOLE_PROGRAM compares every way to copy a dict, for tables with holes and of
each size, then merges that replace, release or fail in the middle, and the
end of every owner. In ONCE_PROGRAM no copy calls ``__hash__``, and copies
that other threads write to meanwhile are whole. MUTATION_PROGRAM changes the
source inside equality and the last release of a displaced object.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

WHOLE_PROGRAM = r'''
import copy
import gc
import weakref


class Key:
    def __init__(self, value):
        self.value = value

    def __hash__(self):
        return hash(self.value) % 7

    def __eq__(self, other):
        return isinstance(other, Key) and self.value == other.value

    def __repr__(self):
        return "Key(%r)" % (self.value,)


class Value:
    gone = 0

    def __init__(self, name):
        self.name = name

    def __del__(self):
        Value.gone += 1

    def __repr__(self):
        return "Value(%r)" % (self.name,)


class Named(dict):
    pass


def copies(source):
    yield "dict", dict(source)
    yield "copy", source.copy()
    yield "copy.copy", copy.copy(source)
    yield "display", {**source}
    yield "or empty", source | {}
    yield "empty or", {} | source
    fresh = {}
    fresh.update(source)
    yield "update", fresh
    grown = {"first": 0}
    grown.update(source)
    yield "update grown", grown
    in_place = {}
    in_place |= source
    yield "in place", in_place
    yield "keywords", dict(source, last=1)
    yield "display more", {"before": 1, **source, "after": 2}
    yield "fromkeys", dict.fromkeys(source, 3)
    yield "fromkeys none", dict.fromkeys(source)
    yield "subclass", dict(Named(source))


def tables():
    yield "empty", {}
    yield "one", {"a": 1}
    yield "full small", {i: str(i) for i in range(5)}
    yield "strs", {"k%d" % i: i for i in range(100)}
    yield "mixed", {1: "i", 2.5: "f", "s": "s", b"b": "b", (1, 2): "t", None: "n", True: "one too", frozenset((1, 2)): "z"}
    holes = {i: i * i for i in range(60)}
    for i in range(0, 60, 3):
        del holes[i]
    yield "holes", holes
    popped = {i: i for i in range(40)}
    for _ in range(20):
        popped.popitem()
    popped["again"] = 1
    yield "popped", popped
    nearly = {i: i for i in range(200)}
    for i in range(195):
        del nearly[i]
    yield "nearly empty", nearly
    cleared = {i: i for i in range(50)}
    cleared.clear()
    cleared["x"] = 1
    yield "cleared", cleared
    yield "objects", {Key(i): [i] for i in range(12)}


for name, table in tables():
    before = list(table.items())
    for how, made in copies(table):
        assert made is not table
        print(name, how, len(made), list(made.items()) if len(made) < 14 else (hash(tuple(map(str, made.items()))) == hash(tuple(map(str, list(made.items()))))))
        if how in ("dict", "copy", "copy.copy", "display", "or empty", "empty or", "update", "in place", "subclass"):
            assert made == table, (name, how)
            assert list(made.items()) == before, (name, how)
        # The copy grows, shrinks and is searched on its own.
        for i in range(30):
            made["new%d" % i] = i
        for key, _ in before[::2]:
            del made[key]
        for key, _ in before[1::2]:
            assert key in made
        assert list(table.items()) == before
    print(name, sorted(map(repr, set(table))) == sorted(map(repr, table)), len(frozenset(table)), len(set(table)))

# Merges: what is there keeps its key and its place.
one, two = Key(1), Key(1)
target = {one: "old", "a": 1, 2: 2}
target.update({two: "new", 2.0: "two", "b": 5})
print(target, [key is one for key in target][0], [type(key).__name__ for key in target])
big = {i: -i for i in range(300)}
big.update({i: i for i in range(150, 600)})
print(len(big), sum(big.values()), list(big)[:3], list(big)[-3:], big[149], big[150])
same = {1: 2, "x": 3}
same.update(same)
same |= same
print(same)


# A replaced value goes at once, and its __del__ sees the entries so far.
class Watching:
    def __init__(self, table):
        self.table = table

    def __del__(self):
        print("released", len(self.table), list(self.table)[-1], self.table.get("a"))


watched = {"a": 0}
watched["w1"] = Watching(watched)
watched["w2"] = Watching(watched)
watched.update({"b": 1, "w1": 1, "c": 2, "a": 9, "w2": 2, "d": 3})
print(watched)


# An __eq__ that fails keeps what came before it.
class Failing:
    def __hash__(self):
        return hash("clash")

    def __eq__(self, other):
        raise ValueError("compared")


partly = {"start": 0, Failing(): 1}
try:
    partly.update({"one": 1, "clash": 2, "three": 3})
except ValueError as error:
    print(error, len(partly), "one" in list(partly)[2:], len(partly) == 3)
try:
    print(len({Failing(): 1} | {"clash": 2}))
except ValueError as error:
    print(error)


# Every owner ends: values, keys, and what a failed merge kept.
def owners():
    table = {Key(i): Value(i) for i in range(30)}
    for _, made in copies(table):
        del made
    held = [dict(table), table.copy(), {**table}]
    table.clear()
    print("held", Value.gone)
    held.pop()
    held.pop()
    print("held", Value.gone)
    held.pop()
    print("held", Value.gone)
    shared = Value("shared")
    keyed = dict.fromkeys(range(50), shared)
    keyed.update(dict.fromkeys(range(25), Value("other")))
    del shared
    print("shared", Value.gone)
    for i in range(25, 50):
        del keyed[i]
    print("shared", Value.gone)
    keyed.clear()
    print("shared", Value.gone)
    try:
        failed = {"start": 0, Failing(): 1}
        failed.update({"one": Value(1), "clash": Value(2), "three": Value(3)})
    except ValueError:
        failed.clear()
    print("failed", Value.gone)


owners()
gc.collect()
print("owners", Value.gone)


# Copies in cycles are collected.
class Node:
    pass


def cycle():
    node = Node()
    table = {i: node for i in range(20)}
    node.first = dict(table)
    node.second = {**table}
    node.second.update(node.first)
    node.third = dict.fromkeys(table, node)
    node.keys = set(dict.fromkeys([node]))
    return weakref.ref(node)


found = [cycle() for _ in range(50)]
gc.collect()
print("cycles", sum(ref() is None for ref in found))

# Other sources.
print(dict([("a", 1), ("b", 2)]), dict((("a", 1),)), dict(a=1, b=2), dict({"a": 1}, a=2), dict(Named(z=1)))
print(dict.fromkeys(["b", "a", "b"], 1), dict.fromkeys((3, 1, 3)), dict.fromkeys("hello"), dict.fromkeys([]), dict.fromkeys([1, 1.0, True]))
print(dict.fromkeys(x for x in "abca"), dict.fromkeys([(1, 2), (1, 2)]), type(Named.fromkeys({"a": 1})).__name__)
print(sorted(dict.fromkeys(frozenset((3, 1, 2)), 0).items()), dict.fromkeys(range(3)))
for bad in (5, [1], ["abc"], [[1]], None):
    try:
        print(dict(bad))
    except (TypeError, ValueError) as error:
        print(type(error).__name__, error)
try:
    dict.fromkeys([[1]])
except TypeError as error:
    print(error)
print(sorted({1, 2, 3} & set({2: 0, 3: 0})), sorted({1, 2}.union({5: 1})), sorted({1, 2, 3}.difference({2: 1})), {1: 1}.keys() == set({1: 2}))
values = {1, 2}
values.update({7: 1, 8: 2})
print(sorted(values))


class Space:
    attribute = 1

    def __init__(self):
        self.a = 1
        self.b = 2


space = Space()
print(dict(vars(space)), space.__dict__.copy(), dict(Space.__dict__)["attribute"], {**vars(space), "c": 3})
space.__dict__.update({"b": 5, "c": 6})
print(space.b, space.c, vars(space))
numbers = {float("nan"): 1}
print(len(dict(numbers)), len(numbers | numbers))
'''

ONCE_PROGRAM = r'''
import threading

HASHED = []


class Key:
    def __init__(self, value):
        self.value = value

    def __hash__(self):
        HASHED.append(self.value)
        return hash(self.value) % 7

    def __eq__(self, other):
        return isinstance(other, Key) and self.value == other.value


# How often the program's methods run.
objects = {Key(i): i for i in range(20)}
for call in (lambda: dict(objects), lambda: objects.copy(), lambda: {**objects}, lambda: objects | {}, lambda: set(objects),
             lambda: {*objects}, lambda: frozenset(objects), lambda: dict.fromkeys(objects), lambda: dict.fromkeys(set(objects)),
             lambda: set().union(objects)):
    HASHED.clear()
    print(len(call()), len(HASHED))

# Copies while other threads write.
table = {i: i * 2 for i in range(100)}
stop = threading.Event()
problems = []


def write(first):
    count = 0
    while not stop.is_set():
        key = first + count % 200
        table[key] = key * 2
        if count % 3 == 0:
            table.pop(first + (count * 7) % 200, None)
        count += 1


def read():
    total = {}
    for turn in range(400):
        for made in (dict(table), table.copy(), {**table}):
            for key, value in made.items():
                if value != key * 2:
                    problems.append((key, value))
            for key in range(100):
                if key not in made:
                    problems.append(key)
        total.update(table)
        if len(set(table)) < 100 or len(dict.fromkeys(table)) < 100:
            problems.append("short")
    if len(total) < 100:
        problems.append(len(total))


writers = [threading.Thread(target=write, args=(1000 * n,)) for n in (1, 2)]
readers = [threading.Thread(target=read) for _ in range(2)]
for thread in writers + readers:
    thread.start()
for thread in readers:
    thread.join()
stop.set()
for thread in writers:
    thread.join()
print("threads", problems[:5])
'''


MUTATION_PROGRAM = r'''
source = {}
action = ""
calls = []
trigger = 2


def change():
    calls.append(action)
    if action == "replace":
        source[3] = 99
    elif action == "add":
        source[4] = 40
    elif action == "remove":
        del source[3]
    elif action == "clear":
        source.clear()
    elif action == "refill":
        source.clear()
        source.update({6: 60, 7: 70, 8: 80})
    elif action == "swap":
        del source[3]
        source[4] = 40
    elif action == "fail":
        source.clear()
        raise ValueError("comparison failed")


class Clash:
    def __hash__(self):
        return trigger

    def __eq__(self, other):
        change()
        return False


class Old:
    def __del__(self):
        change()


def merge(how, hole):
    global source
    if hole:
        source = {0: 0, 1: 10, 2: 20, 3: 30}
        del source[0]
    else:
        source = {1: 10, 2: 20, 3: 30}
    if how == "compare":
        target = {Clash(): 0}
    elif how == "release":
        target = {trigger: Old()}
    else:
        target = {1: Old()}
        target[trigger] = target[1]
    calls.clear()
    try:
        target.update(source)
    except (RuntimeError, ValueError) as error:
        print(type(error).__name__, str(error))
    print(how, action, hole, list(target.values()), list(source.values()), calls)


for how in ("compare", "release", "shared"):
    for action in ("replace", "add", "remove", "clear", "refill", "swap"):
        merge(how, False)
    action = "replace"
    merge(how, True)

action = "fail"
merge("compare", False)
trigger = 3
action = "add"
merge("compare", False)
merge("release", False)

# The same merge primitive also handles a mapping in a display and unions.
trigger = 2
action = "replace"
for operation in ("display", "union", "in place"):
    source = {1: 10, 2: 20, 3: 30}
    target = {Clash(): 0}
    calls.clear()
    if operation == "display":
        merged = {**target, **source}
    elif operation == "union":
        merged = target | source
    else:
        target |= source
        merged = target
    print(operation, list(merged.values()), calls)

# More than one batch and a hole before the comparison. The callback
# changes the final value. The live source must not be hashed again.
class Last:
    def __hash__(self):
        calls.append("hash")
        return 10001


class Late:
    def __hash__(self):
        return 270

    def __eq__(self, other):
        calls.append("eq")
        source[271] = 1234
        return False


last = Last()
source = {i: i for i in range(272)}
source[last] = 10001
del source[11]
target = {Late(): -1}
calls.clear()
target.update(source)
print(len(target), target[271], calls)
'''


@pytest.mark.parametrize("program,settings", (
    (WHOLE_PROGRAM, ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
    (ONCE_PROGRAM, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
    (MUTATION_PROGRAM, ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
), ids=("whole", "once", "mutation"))
def test_whole_dict_copies_match_cpython(tmp_path, pcc_runtime_archive, program, settings):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "copies.py", tmp_path / "copies.out"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=120)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in settings:
        native = subprocess.run([str(binary)], capture_output=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
