"""``a, b = source`` moves the items of a tuple or list into the locals in one step.

A loop such as ``for a, b in pairs`` copied the source, read its length and
each item through a separate call and gave every item a root of its own. One
runtime call now retains the items and stores them in the locals
(pcc/proof/unpack_roots.py). Any other source, another length and subclasses
go through the iterator as before. What the program prints, which covers old
values kept after an error, finalizers that change the source, closures,
generators and reference counts, must equal CPython's.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

PROGRAM = '''import sys


class Loud:
    def __init__(self, name, log):
        self.name = name
        self.log = log

    def __del__(self):
        self.log.append(self.name)


class Items:
    def __init__(self, *items):
        self.items = items

    def __iter__(self):
        return iter(self.items)


class Pair(tuple):
    pass


class Reversed(tuple):
    def __iter__(self):
        return iter((9, 8))


class Listed(list):
    def __iter__(self):
        return iter((7, 6))


def two(source):
    a, b = source
    return a, b


def keeps_old(source):
    a, b = 'old', 'values'
    try:
        a, b = source
    except (ValueError, TypeError) as error:
        return type(error).__name__, str(error), a, b
    return a, b


def unbound(source):
    try:
        a, b = source
    except ValueError:
        pass
    try:
        return a, b
    except UnboundLocalError as error:
        return str(error)


def parameter(a, b, source):
    try:
        a, b = source
    except ValueError:
        pass
    return a, b


def into_itself(a):
    a = [a, a + 1]
    a, b = a
    return a, b


def source_is_target():
    pair = (1, (2, 3))
    first, pair = pair
    second, pair = pair
    return first, second, pair


def swap(n):
    a, b, c = 1, 2, 3
    for _ in range(n):
        a, b, c = [b, c, a]
    return a, b, c


def loops(rows):
    out = []
    for a, b in rows:
        out.append((b, a))
    for i, (a, b) in enumerate(rows):
        out.append((i, a, b))
    for a, b in zip(rows, rows):
        out.append(a is b)
    for (a, b), c in zip(rows, 'xyz'):
        out.append((a, b, c))
    return out


def leftovers(rows):
    for a, b in rows:
        pass
    return a, b


def eight(source):
    a, b, c, d, e, f, g, h = source
    return h, g, f, e, d, c, b, a


def nine(source):
    a, b, c, d, e, f, g, h, i = source
    return i, h, g, f, e, d, c, b, a


def one(source):
    a, = source
    [b] = source
    return a, b


def captured(source):
    a, b = source

    def inner():
        return a, b
    a, b = b, a
    return inner()


def changes(source):
    a, b = source

    def set_both(other):
        nonlocal a, b
        a, b = other
    set_both((b, a))
    return a, b


def generated(rows):
    for a, b in rows:
        yield a
        yield b
        a, b = [b, a]
        yield a, b


def deleted(source):
    a, b = source
    del a
    a, b = source
    del b
    try:
        return a, b
    except UnboundLocalError as error:
        return a, str(error)


def finalizers():
    log = []
    a, b = Loud('a1', log), Loud('b1', log)
    pair = (Loud('a2', log), Loud('b2', log))
    a, b = pair
    log.append('stored')
    pair = [Loud('a3', log), Loud('b3', log)]
    a, b = pair
    log.append('stored')
    pair = None
    a, b = (None, 2)[:]
    log.append('numbers')
    return log


def evil():
    holder = [1, 2]

    class Clears:
        def __del__(self):
            holder.clear()
            holder.append('changed')
    a, b = Clears(), Clears()
    a, b = holder
    return a, b, holder


def typed(rows: list[tuple[int, float]]) -> float:
    total = 0.0
    for number, scale in rows:
        total += number * scale
    count, scale = rows[0]
    return total + count + scale


def nested(rows):
    out = []
    for name, (x, y), [z] in rows:
        out.append((name, x, y, z))
    return out


def split(line):
    key, value = line.split('=')
    head, _, tail = line.partition('=')
    return key, value, head, tail


def counts(objects):
    x, y = objects
    for _ in range(200):
        x, y = objects
        x, y = tuple(objects)
        y, x = objects
        for x, y in (objects, tuple(objects)):
            pass
        try:
            x, y = objects + objects
        except ValueError:
            pass
        try:
            x, y, z = objects
        except ValueError:
            pass
    x = y = None


def main():
    for source in ((1, 2), [1, 2], 'ab', {3: 4, 5: 6}, Items(1, 2), Pair((1, 2)), Reversed((1, 2)), Listed([1, 2]),
                   (item for item in (1, 2)), range(2), b'xy', (None, 'text'), ([], {})):
        print(two(source))
    for source in ((1,), (1, 2, 3), [1], [1, 2, 3], (), [], Items(1), Items(1, 2, 3), 5, None, 'abc'):
        print(keeps_old(source), end=' ')
        if source is not None and source != 5:
            print(unbound(source), parameter('p', 'q', source))
    print(parameter('p', 'q', (1, 2)), parameter('p', 'q', [3, 4]), into_itself(5), source_is_target(), swap(7))
    rows = [(1, 'a'), [2, 'b'], (3, 'c')]
    print(loops(rows), leftovers(rows), leftovers(tuple(rows)))
    print(eight(range(8)), eight(tuple(range(8))), eight(list(range(8))), nine(tuple(range(9))), nine(list(range(9))))
    print(one([4]), one((5,)), captured((1, 2)), changes([1, 2]), list(generated(rows)))
    print(deleted((1, 2)), finalizers(), evil())
    print(typed([(1, 0.5), (2, 0.25)]), nested([('n', (1, 2), [3]), ('m', [4, 5], (6,))]))
    print(split('left=right'))
    objects = [Items(1), Items(2)]
    before = [sys.getrefcount(item) for item in objects]
    counts(objects)
    print([sys.getrefcount(item) for item in objects] == before)


main()
'''

THREADS = '''import gc
import threading

shared = [None, None]
ended = []


class Item:
    def __init__(self, value):
        self.value = value
        self.me = self


class Loud:
    def __init__(self, value):
        self.value = value

    def __del__(self):
        ended.append(self.value)


def work(results, seed):
    total = 0
    first = second = Item(0)
    for index in range(12000):
        shared[:] = [Item(1), Item(2)]
        first, second = shared
        total += first.value + second.value
        first, second = (Item(index), Item(seed))[:]
        total += first.value + second.value
        try:
            first, second, third = shared
        except ValueError:
            total += 1
        first, second = [Loud(index), Loud(index)][:]
    first = second = None
    results.append(total)


def collect(stop):
    while not stop.is_set():
        gc.collect()
        stop.wait(0.002)


results = []
stop = threading.Event()
collector = threading.Thread(target=collect, args=(stop,))
workers = [threading.Thread(target=work, args=(results, seed)) for seed in range(3)]
collector.start()
for worker in workers:
    worker.start()
for worker in workers:
    worker.join()
stop.set()
collector.join()
print(sorted(results), len(ended), sum(ended))
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program,settings", [
    ("unpack", PROGRAM, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"},
                       {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3", "PCC_GC_KNOWN_REF_CHECKS": "1"})),
    ("threads", THREADS, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
])
def test_unpacking_answers_as_in_cpython(tmp_path: Path, pcc_runtime_archive, name, program, settings):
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
