"""``for a, b in zip(...)`` and loops over lists of pairs answer as in CPython.

The step puts the items of a zip, or of a tuple or list inside a list, straight
into the roots of the loop's names (py_obj_private_for_unpack).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = '''import sys


class Loud:
    def __init__(self, name, log):
        self.name = name
        self.log = log

    def __del__(self):
        self.log.append(self.name)


def zipped(*sources, **options):
    out = []
    a = b = 'none'
    try:
        for a, b in zip(*sources, **options):
            out.append((a, b))
    except (ValueError, KeyError) as error:
        out.append((type(error).__name__, str(error)))
    return out, a, b


def three(x, y, z):
    out = []
    for a, b, c in zip(x, y, z):
        out.append(a + b + c)
    return out


def fails(n):
    for i in range(n):
        yield i
    raise KeyError('no more')


def louds(names, log):
    for name in names:
        yield Loud(name, log)


def ends(log):
    for a, b, c in zip(louds('abc', log), louds('defg', log), louds('hi', log)):
        log.append(a.name + b.name + c.name)
    log.append('end')
    a = b = c = None
    log.append('cleared')
    try:
        for a, b, c in zip(louds('jk', log), louds('lm', log), fails(1)):
            log.append(a.name + b.name + str(c))
    except KeyError as error:
        log.append(str(error))
    log.append(a.name + b.name + str(c))
    a = b = c = None
    return log


def mixed(items):
    out = []
    a = b = None
    try:
        for a, b in items:
            out.append((b, a))
    except (ValueError, TypeError) as error:
        out.append(str(error))
    return out, a, b


def grows():
    pairs = [(1, 2), (3, 4)]
    out = []
    for a, b in pairs:
        out.append(a + b)
        if len(pairs) < 6:
            pairs.append((a + 10, b))
    for a, b in pairs:
        out.append(a)
        pairs.clear()
    return out, a, b


def replaces():
    pairs = [(i, str(i)) for i in range(5)]
    out = []
    for pairs, text in pairs:
        out.append((pairs, text))
    return out, pairs


def leaves(pairs):
    for a, b in pairs:
        if a == 2:
            break
        if a == 1:
            continue
        b = b * 2
    else:
        return 'all', a, b
    return 'left', a, b


def nested(rows):
    out = []
    for a, b in rows:
        for b, c in zip(a, b):
            out.append((b, c))
        out.append(b)
    return out


def removes(pairs):
    seen = 0
    for a, b in pairs:
        seen += a
        del a
        try:
            a
        except UnboundLocalError:
            seen += 100
    return seen


def captured(pairs):
    calls = []
    for a, b in pairs:
        calls.append(lambda: (a, b))
    return [call() for call in calls]


def catches(rows):
    out = []
    for a, b in rows:
        try:
            if a == 2:
                raise ValueError(b)
            out.append(a)
        except ValueError as error:
            out.append(error.args)
    return out


def inner_zip(x, y):
    total = 0
    for i, (a, b) in enumerate(zip(x, y)):
        total += i * a - b
    for (a, b), c in zip(zip(x, y), x):
        total += a * b + c
    for a, b in zip(zip(x, y), zip(y, x)):
        total += a[0] - b[1]
    return total


def sources(x):
    out = []
    for a, b in zip(x, range(2, 9)):
        out.append(a * b)
    for a, b in zip('text', {1: 2, 3: 4}):
        out.append((a, b))
    for a, b in zip(reversed(x), map(str, x)):
        out.append((a, b))
    for a, b in {1: 'one', 2: 'two'}.items():
        out.append((a, b))
    for a, b in enumerate(x, 5):
        out.append(a - b)
    for a, b in map(divmod, x, [3, 4, 5]):
        out.append((a, b))
    for a, b in ((i, i * i) for i in x):
        out.append(a + b)
    for a, b in {(1, 2)}:
        out.append((a, b))
    for a, b in ['xy', 'zw']:
        out.append(b + a)
    for a, b in ((1, 2), [3, 4]):
        out.append((a, b))
    for a, in zip(x):
        out.append(a)
    for a, b in zip():
        out.append('never')
    return out


def shared(it):
    pairs = zip(it, it)
    out = []
    for a, b in pairs:
        out.append((a, b))
        if a == 2:
            break
    rest = next(pairs, 'done')
    for a, b in pairs:
        out.append((a, b))
    return out, rest


def counts(x, y):
    for _ in range(100):
        for a, b in zip(x, y):
            pass
        for a, b in [(x[0], y[0]), [x[1], y[1]]]:
            pass
        for a, b, c in zip(x, y, fails(0)) if _ < 0 else []:
            pass
        try:
            for a, b in zip(x, fails(1)):
                pass
        except KeyError:
            pass
        try:
            for a, b in zip(x, y[:1], strict=True):
                pass
        except ValueError:
            pass
        try:
            for a, b in [(x[0], y[0]), (x[0], y[0], x[1])]:
                pass
        except ValueError:
            pass
    a = b = None


def main():
    print(zipped([1, 2, 3], ['a', 'b']))
    print(zipped((1, 2), [3, 4], strict=True))
    print(zipped([1, 2, 3], [4, 5], strict=True), zipped([1], [4, 5], strict=True))
    print(zipped([1, 2, 3], fails(2)), zipped(fails(1), [1, 2]))
    print(zipped([], [1]), zipped([1], []))
    print(zipped([1, 2], [3, 4], [5, 6]), zipped([1, 2]))
    print(three([1, 2], [3, 4], (5, 6, 7)))
    log = []
    print(ends(log))
    print(mixed([(1, 2), [3, 4], 'xy', {5: 6, 7: 8}, (9, None)]))
    print(mixed([(1, 2), (3,)]), mixed([(1, 2), (3, 4, 5)]), mixed([(1, 2), 7]))
    print(grows(), replaces())
    print(leaves([(0, 1), (1, 1), (2, 1), (3, 1)]), leaves([(0, 1), (1, 1)]), leaves(((0, 'a'), (3, 'b'))))
    print(nested([([1, 2], [3, 4]), ((5,), (6,))]), removes([(1, 2), (3, 4)]), captured([(1, 2), (3, 4)]))
    print(catches([(1, 'a'), (2, 'b'), (3, 'c')]), inner_zip([1, 2, 3], [4, 5, 6]))
    print(sources([1, 2, 3]))
    print(shared(iter(range(7))))
    x = [Loud('x', log), Loud('x', log)]
    y = [Loud('y', log), Loud('y', log)]
    before = [sys.getrefcount(item) for item in x + y]
    counts(x, y)
    print([sys.getrefcount(item) for item in x + y] == before)


main()
'''

THREADS = '''import gc
import threading

pairs = [(1, 2)] * 50


class Item:
    def __init__(self, value):
        self.value = value
        self.me = self


def steps(results, seed):
    total = 0
    left = right = None
    for index in range(1500):
        first = [Item(1), Item(2), Item(index)]
        second = [Item(seed), [Item(4)][0], Item(5)]
        for left, right in zip(first, second):
            total += left.value + right.value
        for left, right in zip(first, iter([Item(6), Item(seed)])):
            total += left.value * right.value
        for left, right in [(Item(1), Item(2)), [Item(3), Item(4)]]:
            total += left.value * right.value
        for left, right in pairs:
            total += left + right
    results.append(total)


def collect(stop):
    while not stop.is_set():
        gc.collect()
        stop.wait(0.002)


results = []
stop = threading.Event()
collector = threading.Thread(target=collect, args=(stop,))
workers = [threading.Thread(target=steps, args=(results, seed)) for seed in range(3)]
collector.start()
for worker in workers:
    worker.start()
for worker in workers:
    worker.join()
stop.set()
collector.join()
print(sorted(results))
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program,settings", [
    ("steps", PROGRAM, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"},
                       {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3", "PCC_GC_KNOWN_REF_CHECKS": "1"})),
    ("threads", THREADS, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
])
def test_loop_steps_answer_as_in_cpython(tmp_path: Path, pcc_runtime_archive, name, program, settings):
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
