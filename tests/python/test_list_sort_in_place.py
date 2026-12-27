"""list.sort() and sorted() where no comparison runs user code.

The runtime then sorts the array that the list has, in one transaction of the
list (pcc_list_sort_plain). The order is CPython's, equal items keep theirs, a
list that needs the protocol after all is as it was, and other threads and the
collector see a list with all of its items.
"""

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

ORDER = '''
import random

chooser = random.Random(11)
letters = ["\\0", "a", "b", "\\x7f", "\\u00e9", "\\u4e2d", "\\U0001f600"]


class Other:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


def shapes(size):
    ints = [chooser.randrange(-50, 50) for _ in range(size)]
    wide = [chooser.randrange(-(1 << 62), 1 << 62) for _ in range(size)]
    texts = ["".join(chooser.choices(letters, k=chooser.randrange(12))) for _ in range(size)]
    floats = [chooser.choice([0.0, -0.0, 1.5, -1.5, 5e-324, float("inf"), float("-inf"), chooser.uniform(-9, 9)]) for _ in range(size)]
    yield ints
    yield wide
    yield texts
    yield floats
    yield list(range(size))
    yield list(range(size, 0, -1))
    yield [number // 7 for number in range(size)] + [2]
    yield ["https://example.org/item/%d" % number for number in ints]
    yield [chooser.choice(ints + floats) for _ in range(size)]
    yield ints + [1 << 70, -(1 << 65), True, False]
    yield [(number, text) for number, text in zip(ints, texts)]
    yield [(text, number) for number, text in zip(ints, texts)]
    yield [(number, ints[0]) for number in floats]
    yield [(number % 3, 1.5, text) for number, text in zip(ints, texts)]
    yield [(number % 3, 0.5) if number % 2 else (number % 3, 0.5, text) for number, text in zip(ints, texts)]
    yield ["same" * (number % 40) + text for number, text in zip(ints, texts)]
    yield [(1, 2, Other("same"))] + [(number % 3, 5, at, Other("o")) for at, number in enumerate(ints)]
    yield [((number,), text) for number, text in zip(ints, texts)]
    yield [(number,) for number in ints] + [(), (1, 2)]
    yield [(at * 7919 % 100003, Other("o%d" % at)) for at in range(size)]
    yield [text.encode() for text in texts]
    yield [[number, text] for number, text in zip(ints, texts)]


def digest(values):
    total = 7
    for value in values:
        for letter in ascii(value):
            total = (total * 31 + ord(letter)) % 1000000007
    return total


for size in (0, 1, 2, 3, 16, 24, 25, 40, 64, 65, 200, 1500):
    for number, values in enumerate(shapes(size)):
        for reverse in (False, True):
            here = values[:]
            same = here
            result = here.sort(reverse=reverse)
            other = sorted(values, reverse=reverse)
            print(size, number, reverse, result, same is here, len(here), here == other, digest(here), digest(other), digest(values))

# Equal items are the ones that they were, in their order.
twins = [(1.0, "one"), (1, "one"), (True, "one"), (0, "z"), (1.0, "one")]
marked = twins * 9
for reverse in (False, True):
    here = marked[:]
    here.sort(reverse=reverse)
    print([type(item[0]).__name__ for item in here])
zeros = [0.0, -0.0, 0, False] * 10
zeros.sort()
print(zeros)

# No order: the items are all still there.
nothing = float("nan")
for bad in ([3, 1, "2"], [2.5, None, 1], [(1, 2), (1, "a"), (0, 0)], ["b", "a", 1] * 20, [(5, Other("x")), (5, Other("y")), (2, 0)] * 8,
            list(range(40)) + ["end"], [1.5, 0.5] * 20 + [object], [(1, None), (1, None)]):
    here = bad[:]
    try:
        here.sort()
        print("sorted", len(here))
    except TypeError as error:
        print("TypeError", error)
    print(sorted(map(ascii, map(type, here))) == sorted(map(ascii, map(type, bad))), len(here))
here = [3.0, nothing, 1.0, 2.0] * 6
here.sort()
print(here)


class Many(list):
    pass


here = Many([3, 1, 2])
here.sort()
print(here, type(here).__name__)
here = [3, 1, 2]
ordering = here.sort
ordering()
print(here)
print(list.sort(here, reverse=True), here)
'''

THREADS = '''
import gc
import random
import threading

chooser = random.Random(4)
SIZE = 1500
numbers = [chooser.randrange(1000) for _ in range(SIZE)]
texts = ["key %d" % chooser.randrange(500) for _ in range(SIZE)]
pairs = [(chooser.randrange(9), [at]) for at in range(SIZE)]
pairs = [(at * 7919 % SIZE, pair) for at, pair in enumerate(pairs)]
shared = [numbers, texts, pairs]
want = [sorted(numbers), sorted(texts), sorted(pairs)]
problems = []
done = threading.Event()


def sorts(seed):
    mine = random.Random(seed)
    for turn in range(60):
        for values in shared:
            values.sort(reverse=mine.random() < 0.5)


def reads():
    while not done.is_set():
        for values, expected in zip(shared, want):
            copied = values[:]
            if len(copied) != SIZE or sorted(copied) != expected:
                problems.append(len(copied))


def moves():
    while not done.is_set():
        for values in shared:
            values.append(values.pop(0)) if len(values) > SIZE else values.reverse()


def collects():
    while not done.is_set():
        gc.collect()
        [[at] for at in range(200)]


workers = [threading.Thread(target=sorts, args=(seed,)) for seed in range(3)]
helpers = [threading.Thread(target=target) for target in (reads, moves, collects)]
for thread in workers + helpers:
    thread.start()
for thread in workers:
    thread.join()
done.set()
for thread in helpers:
    thread.join()
print(len(problems), [sorted(values) == expected for values, expected in zip(shared, want)])

grown = list(range(500))


def grows():
    for value in range(500, 3000):
        grown.append(value)


def orders():
    for turn in range(200):
        grown.sort(reverse=turn % 2 == 0)


threads = [threading.Thread(target=target) for target in (grows, orders, grows, orders)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(len(grown), sorted(grown) == sorted(list(range(3000)) + list(range(500, 3000))))
'''


@pytest.mark.parametrize("name, source, settings", [
    ("order", ORDER, ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
    ("threads", THREADS, ({}, {}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
], ids=["order", "threads"])
def test_the_programs_do_what_cpython_does(tmp_path, threaded_pcc_runtime_archive, name, source, settings):
    from pcc.frontends.python.pipeline import compile_python

    program, binary = tmp_path / f"{name}.py", tmp_path / f"{name}.out"
    program.write_text(source, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(program)], capture_output=True, text=True, timeout=120)
    assert (expected.returncode, expected.stderr) == (0, "")
    compile_python(str(program), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(threaded_pcc_runtime_archive))
    for values in settings:
        native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, ""), values
