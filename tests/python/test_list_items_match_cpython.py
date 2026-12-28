"""Storing, popping and comparing the items of lists, as in CPython.

A process with one thread stores and pops without the lock of the list
(pcc/proof/lone_list.py), and a comparison walks over what is plainly equal in
one transaction on both lists. ITEMS_PROGRAM has every kind of place, the
moment at which a replaced item goes, and an ``__eq__`` that changes, drops or
refuses what it compares. In THREADS_PROGRAM other threads take part.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

ITEMS_PROGRAM = r'''
import gc
import weakref


class Item:
    gone = []

    def __init__(self, name, table=None):
        self.name = name
        self.table = table

    def __del__(self):
        Item.gone.append(self.name)
        if self.table is not None:
            print("released", self.name, len(self.table), [getattr(item, "name", item) for item in self.table])


def attempt(name, call):
    try:
        print(name, call())
    except (IndexError, TypeError, ValueError, OverflowError) as error:
        print(name, type(error).__name__, error)


def store(table, place, value):
    table[place] = value
    return table


# Places: from both ends, past them, and no integers.
for place in (0, 1, 2, -1, -3, 3, -4, 10**6, -10**6, 10**30, True, False, 1.0, "1", None):
    attempt(("store", place), lambda: store([1, 2, 3], place, "new"))
    attempt(("pop", place), lambda: (lambda table: (table.pop(place), table))([1, 2, 3]))
attempt("store empty", lambda: store([], 0, 1))
attempt("pop empty", lambda: [].pop())
attempt("pop empty 0", lambda: [].pop(0))
attempt("store dict", lambda: store({}, 3, "x"))
attempt("store bytearray", lambda: store(bytearray(b"abc"), 1, 120))
attempt("store tuple", lambda: store((1, 2), 1, 120))
attempt("store str", lambda: store("ab", 1, "x"))


class Named(list):
    pass


class Doubled(list):
    def __setitem__(self, place, value):
        list.__setitem__(self, place, value * 2)

    def pop(self, place=-1):
        return ("popped", list.pop(self, place))


for kind in (Named, Doubled):
    table = kind([1, 2, 3])
    table[1] = 5
    print(kind.__name__, table, table.pop(), table.pop(0), table)

# What is replaced goes at once, after the new item is there.
table = [None, None, None]
table[0] = Item("a", table)
table[1] = Item("b", table)
table[0] = Item("c")
table[-2] = 7
print(table[0].name, table[1:], Item.gone)
table[0] = table[0]
print(Item.gone)
item = table.pop(0)
print(item.name, table, Item.gone)
del item
print(Item.gone)


class Clearing:
    def __init__(self, table):
        self.table = table

    def __del__(self):
        self.table.clear()


table = [1, 2, 3]
table[1] = Clearing(table)
table[1] = "x"
print(table)
queue = [Item(i) for i in range(6)]
Item.gone.clear()
while queue:
    queue.pop(0 if len(queue) % 2 else -1)
print(Item.gone)
queue = [Item(i) for i in range(4)]
Item.gone.clear()
kept = [queue.pop() for _ in range(3)]
queue.clear()
print(Item.gone, [item.name for item in kept])


# Comparison: what is plainly equal, what an __eq__ decides, what fails.
class Same:
    calls = 0

    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        Same.calls += 1
        return self.value == getattr(other, "value", other)

    def __lt__(self, other):
        return self.value < getattr(other, "value", other)

    def __repr__(self):
        return "Same(%r)" % (self.value,)


class Never:
    def __eq__(self, other):
        return False

    def __repr__(self):
        return "Never()"


class Failing:
    def __eq__(self, other):
        raise ValueError("compared")

    def __repr__(self):
        return "Failing()"


nan = float("inf") - float("inf")
never = Never()
long = list(range(9000))
pairs = [
    ([], []), ([1], []), ([1, 2, 3], [1, 2, 3]), ([1, 2, 3], [1, 2, 4]), ([1, 2], [1, 2, 3]), ([1, 2.0, True], [1.0, 2, 1]),
    (["a", "b"], ["a", "".join(["b"])]), (["a", "b"], ["a", "c"]), ([b"x", b"y"], [b"x", bytes([121])]), ([1.5, 2.5], [3.0 / 2, 5.0 / 2]),
    ([nan], [nan]), ([nan], [float("inf") - float("inf")]), ([0.0], [-0.0]), ([never], [never]), ([never], [Never()]),
    ([(1, "a"), (2.5, b"z")], [(1, "a"), (2.5, b"z")]), ([(1, 2)], [(1, 3)]), ([(1, 2)], [(1,)]), ([[1, [2]]], [[1, [2]]]), ([[1, [2]]], [[1, [3]]]),
    ([{1: 2}], [{1: 2}]), ([{1}], [{2}]), ([10**30, 1], [10**30, 1]), ([10**30], [10**30 + 1]), ([None, None], [None, None]), ([None], [0]),
    ([1, Same(2), 3], [1, Same(2), 3]), ([1, Same(2), 3], [1, Same(4), 3]), ([Same(1), 5], [1, 6]), (long, list(long)), (long, long[:-1] + [0]),
    (long[:4096], long[:4096]), (long[:4097], long[:4096] + [-1]), ([1, Failing(), 3], [1, 2, 3]), ([1, 5, Failing()], [1, 6, 2]), ([1, "a"], [1, 2]),
]
for left, right in pairs:
    shown = repr(left)[:40]
    for name, call in (
        ("==", lambda: left == right), ("!=", lambda: left != right), ("<", lambda: left < right), ("<=", lambda: left <= right),
        (">", lambda: left > right), (">=", lambda: left >= right),
    ):
        attempt((shown, name), call)
print(Same.calls)


# An __eq__ that changes the lists it is asked for.
class Changing:
    def __init__(self, change):
        self.change = change

    def __eq__(self, other):
        self.change()
        return True


for change in (lambda: left.clear(), lambda: left.pop(), lambda: right.append(1), lambda: (left.clear(), right.clear()), lambda: left.__setitem__(2, 0)):
    left = [1, Changing(change), 3, 4]
    right = [1, 2, 3, 4]
    print(left == right, len(left), len(right))


# The operands may be the last owners of what they compare.
class Dropping:
    def __eq__(self, other):
        global held
        held = None
        gc.collect()
        return True


held = [Dropping(), "tail" * 3, 5]
print(held == [0, "tail" * 3, 5])

# Owners end with their list.
table = [Item("w0"), Item("w1"), Item("w2")]
made = [weakref.ref(table[0]), weakref.ref(table[1]), weakref.ref(table[2])]
table[1] = table[0]
print([ref() is not None for ref in made])
table.pop(0)
print([ref() is not None for ref in made])
del table
print([ref() is not None for ref in made])
cycle = [None] * 3
cycle[0] = cycle
cycle[1] = Item("cycle")
Item.gone.clear()
del cycle
gc.collect()
print(Item.gone)
'''

THREADS_PROGRAM = r'''
import threading

# Several threads: every item is in one place, and a comparison sees whole items.
shared = list(range(400))
taken = [[] for _ in range(4)]
start = threading.Barrier(4)


def take(mine):
    start.wait()
    while True:
        try:
            mine.append(shared.pop(0 if len(mine) % 3 == 0 else -1))
        except IndexError:
            return


threads = [threading.Thread(target=take, args=(mine,)) for mine in taken]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(sorted(item for mine in taken for item in mine) == list(range(400)), shared)

words = ["word%d" % i for i in range(64)]
left, right = list(words), list(words)
stop = threading.Event()
problems = []


def write(table):
    count = 0
    while not stop.is_set():
        place = count % 64
        table[place] = "word" + str(place)
        count += 1


def compare():
    for _ in range(3000):
        if left != right or not left <= right:
            problems.append("differ")


writers = [threading.Thread(target=write, args=(table,)) for table in (left, right)]
readers = [threading.Thread(target=compare) for _ in range(2)]
for thread in writers + readers:
    thread.start()
for thread in readers:
    thread.join()
stop.set()
for thread in writers:
    thread.join()
print(problems[:3], left == words, right == words)
'''


@pytest.mark.parametrize("program", (ITEMS_PROGRAM, THREADS_PROGRAM), ids=("items", "threads"))
def test_list_items_match_cpython(tmp_path, pcc_runtime_archive, program):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "items.py", tmp_path / "items.out"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=120)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
