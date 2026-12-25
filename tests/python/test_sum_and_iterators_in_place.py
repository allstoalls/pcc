"""sum() of lists and tuples, reversed lists and range iterators as in CPython.

The programs also cover lists that change during the iteration, by the
iterated items themselves or by another thread.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = '''import math
import sys


def total(items, *start):
    try:
        result = sum(items, *start)
    except (TypeError, OverflowError, ValueError) as error:
        return type(error).__name__, str(error)
    return type(result).__name__, repr(result)


class Clears:
    def __init__(self, items, value):
        self.items = items
        self.value = value

    def __radd__(self, other):
        self.items.clear()
        self.items.extend([100, 200, 300, 400, 500])
        return other + self.value

    __add__ = __radd__


class Doubled(list):
    def __iter__(self):
        for item in list.__iter__(self):
            yield item * 2


class Plain(list):
    pass


class Number(int):
    def __add__(self, other):
        return 'added'

    def __radd__(self, other):
        return 1000 + other


class Real(float):
    def __radd__(self, other):
        return 0.5


def sums():
    small = (1 << 62) - 1
    print(total([]), total(()), total([], 5), total([], 'x'), total([], 0.5))
    print(total([1, 2, 3]), total((1, 2, 3)), total([1, True, False]), total([True, True]), total([1], True))
    print(total([small, 1]), total([small, small, small, -small]), total([-small - 1, -1, 5]))
    print(total([small, 1, -5, 7]), total([10 ** 30, 1, 2]), total([1, 2, 10 ** 30, 3]), total([1, 2], 10 ** 30))
    print(total([0.1] * 10), total([0.1] * 700), total([1, 0.1, 2, 0.2, True]), total([0.1, 10 ** 20, 1, -10 ** 20]))
    print(total([1e308, 1e308, -1e308]), total([math.inf, 1, 0.5]), total([math.inf, -math.inf]), total([-0.0, -0.0]))
    print(total([-0.0], -0.0), total([0.5, 10 ** 400]), total([1, 2], 0.5), total([0.5, 1j, 2]), total([1, 1j, 0.5, True]))
    print(total([1, 'a']), total([1, 0.5, None]), total(['a', 'b'], 'x'), total([[1], [2]], []), total([(1,), (2,)], ()))
    print(total(list(range(2000))), total(tuple(range(2000))), total([i / 7 for i in range(1500)]))
    print(total([1, Number(2), 3]), total([Number(2), 3]), total([0.25, Real(2.0), 3]), total(Doubled([1, 2])), total(Plain([1, 2])))
    for first in ([1, 2], [1, 0.5]):
        items = list(first)
        items.append(Clears(items, 7))
        items.append(9)
        print(total(items), items)
    items = [1, 2, 3, 4, 5]
    it = iter(items)
    print(next(it), next(it), sum(it), next(it, 'end'), sum(it))
    items.append(6)
    print(next(it, 'end'))
    pairs = iter((1, 2, 'x', 4))
    print(total(pairs), next(pairs), next(pairs, 'end'))
    items = [1, 2, 3]
    it = iter(items)
    next(it)
    del items[:2]
    print(sum(it))
    print(total({1, 2, 3}), total({1: 'a', 2: 'b'}), total({1: 2, 3: 4}.values()), total(range(10)), total(reversed([1, 2, 3])))
    print(total(iter({5: 1, 6: 2})), total(iter({5, 6})), total(i * i for i in range(10)), total(map(float, [1, 2])))
    big = [1000, 2000] + [10 ** 25]
    before = [sys.getrefcount(item) for item in big]
    for _ in range(200):
        sum(big)
        sum(big, 0.5)
    print([sys.getrefcount(item) for item in big] == before)


def backwards():
    items = [1, 2, 3, 4, 5]
    print(list(reversed(items)), list(reversed([])), [x for x in reversed((1, 2))], list(reversed('abc')))
    it = reversed(items)
    print(next(it), it.__length_hint__(), next(it))
    items.clear()
    print(next(it, 'end'), it.__length_hint__())
    items.extend([1, 2, 3, 4, 5, 6])
    print(next(it, 'end'))
    it = reversed(items)
    seen = []
    for value in it:
        seen.append(value)
        if value == 5:
            del items[2:]
        if value == 2:
            items.append(9)
    print(seen, next(it, 'end'))
    log = []

    class Loud:
        def __init__(self, name):
            self.name = name

        def __del__(self):
            log.append(self.name)

    for item in reversed([Loud('a'), Loud('b')]):
        log.append('body ' + item.name)
    item = None
    print(log)
    print(list(reversed({1: 2, 3: 4})), list(reversed({1: 2, 3: 4}.items())))


def ranges():
    small = (1 << 62) - 1
    for made in (range(3), range(5, 0, -2), range(small - 2, small + 3), range(-small, -small - 4, -1),
                 range(0, 1 << 64, 1 << 62), range(1 << 70, (1 << 70) + 2), range(3, 3)):
        it = iter(made)
        out = []
        for value in it:
            out.append(value)
        print(out, next(it, 'end'), it.__length_hint__(), sum(iter(made)))
    it = iter(range(4))
    print(next(it), it.__length_hint__(), list(it), list(it))
    it = reversed(range(1, 8, 3))
    print(next(it), list(it))


sums()
backwards()
ranges()
'''

THREADS = '''import gc
import threading

numbers = [1] * 1000
reals = [0.5] * 1000
wrong = []


def add():
    for _ in range(1500):
        if not 900 <= sum(numbers) <= 1100:
            wrong.append('int')
        if not 450.0 <= sum(reals) <= 550.0:
            wrong.append('float')
        count = 0
        for item in reversed(numbers):
            count += item
            if count == 40:
                break
        count = 0
        for item in reals:
            count += 1
        if not 900 <= count <= 1100:
            wrong.append('loop')


def change():
    for index in range(6000):
        numbers.append(1)
        reals.append(index % 2 + 0.0)
        numbers.pop()
        reals.pop()
        if index % 200 == 0:
            numbers[:] = [1] * 1000
            reals[:] = [0.5] * 1000


def collect(stop):
    while not stop.is_set():
        gc.collect()
        stop.wait(0.002)


stop = threading.Event()
collector = threading.Thread(target=collect, args=(stop,))
workers = [threading.Thread(target=add), threading.Thread(target=add), threading.Thread(target=change)]
collector.start()
for worker in workers:
    worker.start()
for worker in workers:
    worker.join()
stop.set()
collector.join()
print(len(numbers), len(reals), wrong)
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program,settings", [
    ("sums", PROGRAM, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"},
                       {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3", "PCC_GC_KNOWN_REF_CHECKS": "1"})),
    ("threads", THREADS, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
])
def test_sums_and_iterators_answer_as_in_cpython(tmp_path: Path, pcc_runtime_archive, name, program, settings):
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
