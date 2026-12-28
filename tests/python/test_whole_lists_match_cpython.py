"""Copies of whole lists and tuples hold what CPython's do, and own it.

They all go through ``pcc_gc_share_run`` (pcc/proof/shared_run.py): list(l),
tuple(l), a display with a star, a slice, ``+``, ``*``, extend, copy and the
arguments of ``f(*l)``. COPIES_PROGRAM has every way for several lengths and
kinds of item, every slice of a short list, the owners that a copy holds, and
copies in a cycle. In THREADS_PROGRAM other threads extend the lists meanwhile.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

COPIES_PROGRAM = r'''
import copy
import gc
import sys
import weakref


class Item:
    alive = 0

    def __init__(self, name):
        self.name = name
        Item.alive += 1

    def __del__(self):
        Item.alive -= 1

    def __repr__(self):
        return "I%s" % self.name


class Sub(list):
    pass


class Pair(tuple):
    pass


def star(*args):
    return args


def grown(table, more):
    table.extend(more)
    return table


def added(table, more):
    table += more
    return table


def times_in_place(table, count):
    table *= count
    return table


# Every way to copy a whole list or tuple, for each length and kind of item.
KINDS = (
    ("int", lambda i: i), ("big", lambda i: 10 ** 30 + i), ("str", lambda i: "word%d" % i), ("float", lambda i: i / 4),
    ("tuple", lambda i: (i, str(i))), ("none", lambda i: None), ("list", lambda i: [i]), ("bool", lambda i: i % 2 == 0),
    ("mixed", lambda i: (i, "s%d" % i, 1.5 * i, None, [i], (i,), {i: i}, 2 ** 70)[i % 8]),
)
LIST_WAYS = (
    ("list", lambda l: list(l)), ("star", lambda l: [*l]), ("two stars", lambda l: [0, *l, 1, *l]), ("copy", lambda l: l.copy()),
    ("copy.copy", lambda l: copy.copy(l)), ("slice", lambda l: l[:]), ("inner", lambda l: l[1:-1]), ("back", lambda l: l[::-1]),
    ("third", lambda l: l[::3]), ("down", lambda l: l[-2:0:-2]), ("add", lambda l: l + l), ("repeat", lambda l: l * 3),
    ("repeat left", lambda l: 2 * l), ("once", lambda l: l * 1), ("never", lambda l: l * 0), ("negative", lambda l: l * -4),
    ("extend", lambda l: grown([7], l)), ("extend self", lambda l: grown(l[:], l)), ("add in place", lambda l: added([], l)),
    ("times in place", lambda l: times_in_place(l[:], 3)), ("tuple", lambda l: tuple(l)), ("call", lambda l: star(*l)),
    ("call more", lambda l: star(0, *l, 1)), ("sub", lambda l: Sub(l)), ("sub copy", lambda l: Sub(l).copy()),
    ("sub copy.copy", lambda l: copy.copy(Sub(l))), ("sub tuple", lambda l: Pair(l)), ("of sub", lambda l: list(Sub(l))),
    ("tuple of sub", lambda l: tuple(Sub(l))), ("splat of sub", lambda l: star(*Sub(l))),
)
TUPLE_WAYS = (
    ("list", lambda t: list(t)), ("star", lambda t: (*t,)), ("two stars", lambda t: (0, *t, 1, *t)), ("slice", lambda t: t[:]),
    ("inner", lambda t: t[1:-1]), ("back", lambda t: t[::-1]), ("third", lambda t: t[::3]), ("down", lambda t: t[-2:0:-2]),
    ("add", lambda t: t + t), ("add nothing", lambda t: t + ()), ("nothing add", lambda t: () + t), ("repeat", lambda t: t * 3),
    ("once", lambda t: t * 1), ("never", lambda t: t * 0), ("extend", lambda t: grown([7], t)), ("call", lambda t: star(*t)),
    ("call more", lambda t: star(0, *t, 1)), ("list star", lambda t: [*t]), ("sub", lambda t: Pair(t)), ("of sub", lambda t: tuple(Pair(t))),
    ("sub slice", lambda t: Pair(t)[1:]), ("sub add", lambda t: Pair(t) + t),
)
for size in (0, 1, 2, 4, 9, 130, 1025, 2050):
    for kind, make in KINDS:
        table = [make(i) for i in range(size)]
        for name, way in LIST_WAYS:
            made = way(table)
            if made != [*way([*table])] and made != way([*table]):
                print("differs", size, kind, name)
            print(size, kind, name, type(made).__name__, len(made), hash(repr(made)) == hash(repr(way(table))), repr(made)[:60],
                  sum(1 for a, b in zip(made, table) if a is b))
        whole = tuple(table)
        for name, way in TUPLE_WAYS:
            made = way(whole)
            print(size, kind, "of tuple", name, type(made).__name__, len(made), repr(made)[-60:], made is whole)

# Every slice of a short list and tuple, with steps up to the largest.
table = list(range(6))
whole = tuple(table)
edges = (None, -9, -7, -6, -5, -1, 0, 1, 3, 5, 6, 7, 2 ** 63 - 1, -2 ** 63, 2 ** 70, -2 ** 70)
steps = (None, 1, 2, 3, 5, 6, 7, 2 ** 62, 2 ** 63 - 1, 2 ** 70, -1, -2, -3, -5, -6, -7, -2 ** 62, -2 ** 63 + 1, -2 ** 63, -2 ** 70)
checked = 0
for low in edges:
    for high in edges:
        for step in steps:
            wanted = [table[i] for i in range(*slice(low, high, step).indices(6))]
            if table[low:high:step] != wanted or whole[low:high:step] != tuple(wanted):
                print("slice", low, high, step, table[low:high:step], whole[low:high:step], wanted)
            changed = table[:]
            changed[low:high:step] = wanted
            if changed != table:
                print("store", low, high, step, changed)
            changed = table[:]
            del changed[low:high:step]
            if changed != [item for item in table if item not in wanted]:
                print("delete", low, high, step, changed)
            checked += 1
print("slices", checked)
for wrong in ([1], [1, 2, 3, 4]):
    try:
        table[::2] = wrong
    except ValueError as error:
        print(error)

# Each copy keeps the items, and lets go of them when it ends.
ways = dict(LIST_WAYS)
for name, way in LIST_WAYS:
    for size in (1, 5, 1500):
        table = [Item(i) for i in range(size)]
        watch = weakref.ref(table[0])
        made = way(table)
        del table
        kept = Item.alive
        same = sum(1 for item in made if item is watch())
        made = None
        print("owners", name, size, kept, same, Item.alive, watch() is None)
for name, way in TUPLE_WAYS:
    whole = tuple([Item(i) for i in range(5)])
    made = way(whole)
    del whole
    kept = Item.alive
    made = None
    print("tuple owners", name, kept, Item.alive)

# One item many times: every place owns it.
one = Item("one")
watch = weakref.ref(one)
many = [one] * 5000
del one
while many:
    many.pop()
    if (watch() is None) != (not many):
        print("ended early", len(many))
        break
print("many", watch() is None)

# A copy in a cycle is found by the collector.
gc.collect()
for name, way in (*LIST_WAYS, *(("tuple " + name, way) for name, way in TUPLE_WAYS)):
    inner = []
    held = Item("cycle")
    source = [inner, held, 1, inner]
    if name.startswith("tuple "):
        source = tuple(source)
    made = way(source)
    inner.append(made)
    del inner, held, source, made
    gc.collect()
    if Item.alive:
        print("left", name, Item.alive)
        Item.alive = 0
print("cycles", Item.alive)


# Too long.
def attempt(name, call):
    try:
        print(name, len(call()))
    except (MemoryError, OverflowError) as error:
        print(name, type(error).__name__)


attempt("list", lambda: [1, 2] * (1 << 62))
attempt("tuple", lambda: (1, 2) * (1 << 62))
attempt("tuple max", lambda: (1, 2) * sys.maxsize)
attempt("empty list", lambda: [] * sys.maxsize)
attempt("empty tuple", lambda: () * sys.maxsize)
attempt("too large", lambda: [1] * (1 << 70))
table = [1, 2, 3]
attempt("in place", lambda: times_in_place(table, 1 << 62))
print(table)
'''

THREADS_PROGRAM = r'''
import threading

# Copies while other threads change the list: a copy has whole items only, and
# no item is lost or freed early.
shared = []
start = threading.Barrier(6)
problems = []


def extend(number):
    start.wait()
    for turn in range(200):
        shared.extend([(number, turn, k) for k in range(5)])


def copy_it(way):
    start.wait()
    for _ in range(200):
        for item in way(shared):
            if len(item) != 3 or item[2] > 4:
                problems.append(item)


threads = [threading.Thread(target=extend, args=(number,)) for number in range(3)]
threads += [threading.Thread(target=copy_it, args=(way,)) for way in (list, tuple, lambda l: l[-300:] + l[:300])]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(problems[:3], len(shared), len(set(shared)))
for number in range(3):
    print([item for item in shared if item[0] == number] == [(number, turn, k) for turn in range(200) for k in range(5)])

# Two lists that extend each other.
left, right = [0], [1]
gate = threading.Barrier(2)


def cross(mine, other):
    gate.wait()
    for _ in range(300):
        mine.extend(other)
        del mine[4:]


pair = [threading.Thread(target=cross, args=(left, right)), threading.Thread(target=cross, args=(right, left))]
for thread in pair:
    thread.start()
for thread in pair:
    thread.join()
print(set(left) <= {0, 1}, set(right) <= {0, 1}, len(left) <= 4, len(right) <= 4)
'''


@pytest.mark.parametrize("program", (COPIES_PROGRAM, THREADS_PROGRAM), ids=("copies", "threads"))
def test_whole_lists_match_cpython(tmp_path, pcc_runtime_archive, program):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "whole.py", tmp_path / "whole.out"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=120)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
