"""Slices of lists that change, and clear(), as in CPython.

``pcc_list_replace_slice`` moves the owners in one transaction, for which
``pcc/proof/slice_owners.py`` stands. These programs compare with CPython every
slice of a short list with several numbers of new items, what may be stored,
the order in which old items go and what their ``__del__`` sees and may change,
bounds and items whose code changes the list first, and threads that change one
list. A lost or doubled owner shows in the counts, also under the collector's
debug settings.
"""
import os
import subprocess
import sys

import pytest


CHANGES_PROGRAM = r'''
import gc
import weakref


class Item:
    alive = 0
    gone = []
    look = None

    def __init__(self, name):
        self.name = name
        Item.alive += 1

    def __del__(self):
        Item.alive -= 1
        Item.gone.append(self.name)
        if Item.look is not None:
            Item.look(self.name)

    def __repr__(self):
        return "I%s" % self.name


class Sub(list):
    pass


class Pair(tuple):
    pass


def store(table, place, new):
    table[place] = new


def drop(table, place):
    del table[place]


def attempt(call, *args):
    try:
        call(*args)
        return "done"
    except (IndexError, TypeError, ValueError, OverflowError, MemoryError) as error:
        return "%s: %s" % (type(error).__name__, error)


# Every slice of a short list, replaced by several numbers of items.
edges = (None, -9, -6, -5, -2, -1, 0, 1, 2, 4, 5, 6, 9, 2 ** 63 - 1, -2 ** 63, 2 ** 70, -2 ** 70)
steps = (None, 1, 2, 3, 5, 6, 2 ** 62, 2 ** 63 - 1, -1, -2, -3, -6, -2 ** 63 + 1, -2 ** 63)
total = 0
for low in edges:
    for high in edges:
        for step in (None, 1):
            place = slice(low, high, step)
            start, stop, _ = place.indices(6)
            stop = max(start, stop)
            for size in (0, 1, 2, 3, 7, 40):
                table = [10, 11, 12, 13, 14, 15]
                new = [100 + i for i in range(size)]
                wanted = table[:start] + new + table[stop:]
                store(table, place, new)
                if table != wanted or new != [100 + i for i in range(size)]:
                    print("store", place, size, table, wanted)
                total += 1
        for step in steps:
            place = slice(low, high, step)
            spots = range(*place.indices(6))
            table = [10, 11, 12, 13, 14, 15]
            wanted = [item for i, item in enumerate(table) if i not in spots]
            drop(table, place)
            if table != wanted:
                print("delete", place, table, wanted)
            if step not in (None, 1):
                table = [10, 11, 12, 13, 14, 15]
                new = [100 + i for i in range(len(spots))]
                wanted = table[:]
                for spot, number in zip(spots, new):
                    wanted[spot] = number
                store(table, place, tuple(new))
                if table != wanted:
                    print("swap", place, table, wanted)
            total += 1
print("slices", total)

# What can be stored.
sources = (
    ("list", lambda t: [1, 2]), ("tuple", lambda t: (1, 2)), ("empty", lambda t: ()), ("self", lambda t: t), ("set", lambda t: {1}),
    ("dict", lambda t: {1: 2, 3: 4}), ("str", lambda t: "xy"), ("range", lambda t: range(2)), ("generator", lambda t: (i for i in (7, 8))),
    ("part", lambda t: t[1:3]), ("sub", lambda t: Sub([5, 6])), ("pair", lambda t: Pair((5, 6))), ("iterator", lambda t: iter(t)),
    ("reversed", lambda t: reversed(t)), ("values", lambda t: {1: 5, 2: 6}.values()), ("number", lambda t: 5), ("none", lambda t: None),
    ("bytes", lambda t: b"ab"), ("map", lambda t: map(str, t)),
)
places = (slice(None), slice(1, 3), slice(3, 1), slice(9, None), slice(None, None, 2), slice(None, None, -1), slice(3, None, -2), slice(4, 0, 3))
for name, source in sources:
    for place in places:
        table = [10, 11, 12, 13]
        print(name, place, attempt(store, table, place, source(table)), table)
for place in (slice(None, None, 0), slice("a", None), slice(None, 1.5), slice(None, None, "b"), slice(1, 2, None)):
    table = [1, 2, 3]
    print(place, attempt(store, table, place, [4]), attempt(drop, table, place), table)

# The order in which the items go, and what the list has then.
operations = (
    ("store", lambda t: store(t, slice(1, 5), [])), ("store two", lambda t: store(t, slice(1, 5), ["a", "b"])),
    ("store more", lambda t: store(t, slice(1, 3), list(range(20)))), ("store all", lambda t: store(t, slice(None), ())),
    ("swap", lambda t: store(t, slice(None, None, 2), "abcde")), ("swap back", lambda t: store(t, slice(None, None, -3), "wxyz")),
    ("delete", lambda t: drop(t, slice(2, 7))), ("delete steps", lambda t: drop(t, slice(1, None, 3))),
    ("delete back", lambda t: drop(t, slice(None, None, -2))), ("delete one", lambda t: drop(t, slice(4, 5))),
    ("delete far", lambda t: drop(t, slice(3, None, 100))), ("delete all", lambda t: drop(t, slice(None))), ("clear", lambda t: t.clear()),
)
for name, change in operations:
    table = [Item(i) for i in range(10)]
    Item.gone.clear()
    seen = []
    Item.look = lambda name: seen.append(len(table))
    change(table)
    Item.look = None
    print(name, Item.gone, seen, table, Item.alive)
    table = None
    print(Item.alive)

# An item that goes changes the list, or puts new items in.
for name, change in operations:
    table = [Item(i) for i in range(10)]
    Item.look = lambda name: table.append("new") if len(table) < 14 else table.clear()
    change(table)
    Item.look = None
    print(name, table)
    table = None
    Item.gone.clear()
    gc.collect()
    print(Item.alive)


# Numbers and items whose code changes the list first.
class Number:
    def __init__(self, table, value):
        self.table = table
        self.value = value

    def __index__(self):
        self.table.append(self.value)
        return self.value


table = [0, 1, 2]
store(table, slice(Number(table, 1), Number(table, 4), Number(table, 1)), ["x"])
print(table)
drop(table, slice(Number(table, -2), None, Number(table, 1)))
print(table)
drop(table, slice(Number(table, 0), Number(table, 3), Number(table, 2)))
print(table)


def changing(table):
    yield 1
    table.clear()
    yield 2
    table.extend("abc")


table = list(range(8))
store(table, slice(2, 6), changing(table))
print(table)

# Long lists, whose owners stay counted.
table = [Item(i) for i in range(3000)]
watch = [weakref.ref(item) for item in table]
names = list(range(3000))
for turn in range(60):
    low = turn * 37 % 2500
    spare = [Item(-turn * 100 - i) for i in range(turn % 7 * 20)]
    for t, new in ((table, spare), (names, [item.name for item in spare])):
        t[low:low + 45] = new
        del t[low + 50:low + 300:turn % 5 + 1]
        t[5:5] = t[10:12]
        t[-1:0:-9] = t[-1:0:-9][::-1]
    spare = None
print([item.name for item in table] == names, Item.alive == len({id(item) for item in table}))
living = sum(1 for ref in watch if ref() is not None)
print(living == len({name for name in names if name >= 0 and watch[name]() is not None}))
table.clear()
print(table, Item.alive, sum(1 for ref in watch if ref() is not None))

# A cycle through what is stored is found by the collector.
for place, count in ((slice(1, 2), 3), (slice(None, None, 2), 2), (slice(None), 1)):
    table = [Item("a"), 1, 2]
    table[place] = [table] * count
    del table
    gc.collect()
    print(Item.alive)
'''

MEANWHILE_PROGRAM = r'''
# Code that runs while the new items are listed changes the list.
def changing(table, what, values):
    what(table)
    for value in values:
        yield value


def empty(table):
    table.clear()


def shorten(table):
    del table[3:]


def lengthen(table):
    table.extend(range(100, 110))


class Items:
    def __init__(self, table, what, values):
        self.parts = table, what, values

    def __iter__(self):
        return changing(*self.parts)


for what in (empty, shorten, lengthen):
    for place in (slice(-3, -1), slice(2, 6), slice(-2, None), slice(None, -5), slice(None), slice(-4, 99), slice(7, 2), slice(6, -4), slice(-20, -6)):
        for kind in (changing, Items):
            table = list(range(8))
            table[place] = kind(table, what, "ab")
            print(what.__name__, place, table)
    for place in (slice(-3, -1, 2), slice(None, None, 2), slice(None, None, -1), slice(-1, -6, -2), slice(6, None, 3), slice(None, -6, -3)):
        for size in range(10):
            table = list(range(8))
            try:
                table[place] = changing(table, what, range(size))
                print(what.__name__, place, size, table)
            except ValueError as error:
                print(what.__name__, place, size, error, table)


class Number:
    def __init__(self, table, what, value):
        self.parts = table, what, value

    def __index__(self):
        table, what, value = self.parts
        what(table)
        return value


for what in (empty, shorten, lengthen):
    for low, high, step in ((-3, -1, 1), (-3, -1, 2), (2, 6, 1), (-1, -7, -2), (0, 8, 3)):
        for spot in range(3):
            for new in (None, "ab", "abc"):
                table = list(range(8))
                parts = [low, high, step]
                parts[spot] = Number(table, what, parts[spot])
                try:
                    if new is None:
                        del table[parts[0]:parts[1]:parts[2]]
                    else:
                        table[parts[0]:parts[1]:parts[2]] = list(new)
                    print(what.__name__, low, high, step, spot, new, table)
                except ValueError as error:
                    print(what.__name__, low, high, step, spot, new, error, table)

# A list that lost many items, or all of them, is used further.
for size in (0, 1, 4, 5, 8, 9, 16, 40, 1000):
    for change in (list.clear, lambda t: t.__delitem__(slice(None)), lambda t: t.__setitem__(slice(None), ()), lambda t: t.__delitem__(slice(1, None))):
        table = [[i] for i in range(size)]
        change(table)
        left = len(table)
        for i in range(20):
            table.append([-i])
        table[3:9] = []
        table.insert(2, "in")
        print(size, left, len(table), table[left:left + 4], table.pop(), table.pop(0))
        change(table)
        table += [1, 2]
        table.clear()
        table.clear()
        print(table)
'''

THREADS_PROGRAM = r'''
import threading


class Item:
    alive = 0
    guard = threading.Lock()

    def __init__(self, number):
        self.number = number
        with Item.guard:
            Item.alive += 1

    def __del__(self):
        with Item.guard:
            Item.alive -= 1


# Each thread changes slices of one list: no item is lost, doubled or freed early.
shared = [Item(0) for _ in range(200)]
start = threading.Barrier(5)
problems = []


def change(number):
    start.wait()
    for turn in range(300):
        low = (turn * 7 + number * 31) % 150
        kind = (turn + number) % 4
        if kind == 0:
            shared[low:low + 10] = [Item(number) for _ in range(10)]
        elif kind == 1:
            shared[low:low] = (Item(number), Item(number))
            del shared[low:low + 2]
        elif kind == 2:
            shared[low:low + 3] = (Item(number) for _ in range(3))
        else:
            try:
                shared[low:low + 9:3] = [Item(number)] * 3
            except ValueError as error:
                problems.append(str(error))


def look():
    start.wait()
    for _ in range(300):
        for item in shared[:]:
            if item.number > 4:
                problems.append(item.number)


threads = [threading.Thread(target=change, args=(number,)) for number in range(1, 4)] + [threading.Thread(target=look) for _ in range(2)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(problems[:3], Item.alive == len({id(item) for item in shared}))
shared.clear()
print(shared, Item.alive)

# Two lists that take each other's items.
left, right = [Item(1) for _ in range(50)], [Item(2) for _ in range(50)]
gate = threading.Barrier(2)


def trade(mine, other):
    gate.wait()
    for turn in range(400):
        mine[turn % 40:turn % 40 + 5] = other
        del mine[50:]


pair = [threading.Thread(target=trade, args=(left, right)), threading.Thread(target=trade, args=(right, left))]
for thread in pair:
    thread.start()
for thread in pair:
    thread.join()
print(len(left), len(right), Item.alive == len({id(item) for item in left + right}))
left = right = None
print(Item.alive)
'''


@pytest.mark.parametrize(
    "program", (CHANGES_PROGRAM, MEANWHILE_PROGRAM, THREADS_PROGRAM), ids=("changes", "meanwhile", "threads"))
def test_slice_changes_match_cpython(tmp_path, pcc_runtime_archive, program):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "slices.py", tmp_path / "slices.out"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=120)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
