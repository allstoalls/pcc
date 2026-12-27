"""A deque over the runtime's list of its items answers as in CPython.

The items live in the words of one hidden list (py_deque.py). The collector
must find each of them once, wherever they lie, and other threads must see
each method as one step.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = '''import copy
import gc
import pickle
import sys
import weakref
from collections import deque


class Item:
    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        return isinstance(other, Item) and self.value == other.value

    def __repr__(self):
        return 'Item(%r)' % (self.value,)


class Loud:
    def __init__(self, name, log):
        self.name = name
        self.log = log

    def __del__(self):
        self.log.append(self.name)


class Named(deque):
    pass


class Index:
    def __init__(self, value):
        self.value = value

    def __index__(self):
        return self.value


def attempt(call):
    try:
        return repr(call())
    except Exception as error:
        return type(error).__name__ + ': ' + str(error)


class Numbers:
    """The same numbers everywhere."""
    def __init__(self, seed):
        self.state = seed

    def below(self, limit):
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state >> 8) % limit


def walk(seed, limit, steps):
    """Many steps on one deque; ``model`` is what a plain list says."""
    numbers = Numbers(seed)
    d = deque(maxlen=limit)
    model = []
    check = 0
    for step in range(steps):
        kind = numbers.below(16)
        value = numbers.below(50)
        if kind < 3:
            d.append(value)
            model.append(value)
            if limit is not None:
                del model[:max(len(model) - limit, 0)]
        elif kind < 6:
            d.appendleft(value)
            model.insert(0, value)
            if limit is not None:
                del model[limit:]
        elif kind == 6 and model:
            assert d.pop() == model.pop()
        elif kind == 7 and model:
            assert d.popleft() == model.pop(0)
        elif kind == 8:
            d.rotate(value - 25)
            if model:
                turn = (value - 25) % len(model)
                model = model[len(model) - turn:] + model[:len(model) - turn]
        elif kind == 9 and model:
            place = numbers.below(len(model))
            del d[place]
            del model[place]
        elif kind == 10 and (limit is None or len(model) < limit):
            place = numbers.below(len(model) + 3) - 1
            d.insert(place, value)
            model.insert(place, value)
        elif kind == 11:
            more = [value + i for i in range(numbers.below(9))]
            d.extend(more)
            model.extend(more)
            if limit is not None:
                del model[:max(len(model) - limit, 0)]
        elif kind == 12:
            more = tuple(value - i for i in range(numbers.below(9)))
            d.extendleft(more)
            for one in more:
                model.insert(0, one)
            if limit is not None:
                del model[limit:]
        elif kind == 13:
            d.reverse()
            model.reverse()
        elif kind == 14 and model:
            place = numbers.below(len(model))
            d[place] = value
            model[place] = value
            assert d[place - len(model)] == value
        elif kind == 15 and numbers.below(12) == 0:
            d.clear()
            model = []
        assert len(d) == len(model)
        if step % 5 == 0:
            assert list(d) == model, (list(d), model)
            assert list(reversed(d)) == model[::-1]
            assert d == deque(model) and not d != deque(model)
        check = (check * 31 + sum(model) + len(model)) % 1000003
    return check


def owners():
    """No operation loses or adds an owner."""
    items = [Item(i) for i in range(40)]
    before = [sys.getrefcount(item) for item in items]
    d = deque(items)
    d.extend(items)
    d.extendleft(items)
    d.rotate(7)
    d.rotate(-19)
    d.insert(3, items[5])
    d.insert(0, items[6])
    d.insert(-1, items[7])
    d.remove(items[9])
    del d[4], d[-3]
    d[2] = items[11]
    d.reverse()
    d.append(items[0])
    d.appendleft(items[1])
    short = deque(d, 10)
    short.append(items[2])
    short.appendleft(items[3])
    short *= 3
    both = d + short
    again = copy.copy(both)
    d *= 2
    many = [d.pop(), d.popleft(), short.pop(), both[3], again[-1]]
    many.extend(both)
    many.extend(reversed(again))
    many.append(items[4] in d)
    many.append(both.count(items[5]))
    many.append(both.index(items[5]))
    d.clear()
    attempt(lambda: d.pop())
    attempt(lambda: short.insert(1, items[0]))
    del d, short, both, again, many
    return [sys.getrefcount(item) for item in items] == before


def cycles():
    """The collector ends cycles through a deque wherever the items lie."""
    seen = []
    for shape in range(8):
        d = Named()
        for i in range(shape * 5):
            d.append(i)
        d.append(d)
        for i in range(shape):
            d.appendleft([d, i])
        d.rotate(shape - 3)
        for i in range(shape // 2):
            d.popleft()
        item = Item(d)
        d.append(item)
        d.appendleft(item)
        seen.append((weakref.ref(d), weakref.ref(item), len(d)))
        del d, item
    kept = Named([1, 2])
    kept.append(kept)
    kept.appendleft(Item(kept))
    gc.collect()
    alive = [(d() is not None, item() is not None, size) for d, item, size in seen]
    return alive, len(kept), kept[-1] is kept, kept[0].value is kept


def ends():
    """An owner ends when it leaves, after the deque has changed."""
    out = []
    log = []
    d = deque([Loud(i, log) for i in range(12)], maxlen=12)
    d.append(1)
    out.append(list(log))
    d.appendleft(2)
    out.append(list(log))
    del d[5]
    out.append(list(log))
    d[4] = 3
    out.append(list(log))
    d.popleft()
    d.popleft()
    out.append(list(log))
    d.pop()
    out.append(list(log))
    d.clear()
    out.append((sorted(log), len(d)))

    class Again:
        def __init__(self, owner):
            self.owner = owner

        def __del__(self):
            self.owner.append('again')

    d = deque()
    d.append(Again(d))
    d.append(Again(d))
    d.popleft()
    out.append(len(d))
    d[0] = 5
    out.append(list(d))
    d.append(Again(d))
    d.clear()
    out.append(list(d))
    return out


def changing():
    """An iterator or a search refuses a deque that changed its length."""
    out = []
    for change in (lambda d: d.append(1), lambda d: d.pop(), lambda d: d.popleft(), lambda d: d.rotate(1),
                   lambda d: d.clear(), lambda d: d.__setitem__(0, 7), lambda d: d.extend([1, 2]),
                   lambda d: d.insert(1, 1), lambda d: d.__delitem__(1)):
        for turned in (iter, reversed):
            d = deque([1, 2, 3])
            walk = turned(d)
            next(walk)
            change(d)
            out.append(attempt(lambda: next(walk)))

    class Meddler:
        def __init__(self, owner):
            self.owner = owner

        def __eq__(self, other):
            self.owner.append(0)
            return False

    for use in (lambda d: 5 in d, lambda d: d.count(5), lambda d: d.index(5), lambda d: d.remove(5)):
        d = deque()
        d.extend([Meddler(d), 1, 2])
        out.append(attempt(lambda: use(d)))
    return out


def live_search():
    """An equality hook can replace an unvisited item without changing size."""
    class Edit:
        def __init__(self, owner, replacement, log):
            self.owner = owner
            self.replacement = replacement
            self.log = log

        def __eq__(self, value):
            self.log.append(value)
            self.owner[2] = self.replacement
            return False

    out = []
    for before, after in ((10, 5), (5, 10)):
        for search in (lambda d: 5 in d, lambda d: d.count(5), lambda d: d.index(5, 1, -1),
                       lambda d: d.remove(5)):
            log = []
            d = deque([0])
            d.extend([Edit(d, after, log), before, 7])
            out.append((attempt(lambda: search(d)), log, len(d), d[2]))

    class Bound:
        def __init__(self, owner):
            self.owner = owner

        def __index__(self):
            self.owner.append(5)
            return 1

    d = deque([5])
    out.append(attempt(lambda: d.index(5, Bound(d))))
    d = deque([5, 8, 'a', 5, 'aa', True])
    d.appendleft(11)
    d.popleft()
    out.append((d.index(5, 1), d.index(''.join(['a', 'a'])), d.count(5), d.count(1)))
    out.append((d.index(5, -2 ** 80), d.index(8, 0, 2 ** 80), attempt(lambda: d.index(5, 2 ** 80))))
    out.append((attempt(lambda: d.index(5, None)), attempt(lambda: d.index(5, 0, None))))
    return out


def errors():
    d = deque([1, 2, 3], 5)
    calls = [lambda: deque().pop(), lambda: deque().popleft(), lambda: d[3], lambda: d[-4], lambda: d[2 ** 80],
             lambda: d['a'], lambda: d[1.0], lambda: d[Index(1)], lambda: d[Index(-9)],
             lambda: d.__setitem__(9, 1), lambda: d.__delitem__(-9), lambda: d.remove(9), lambda: d.index(9),
             lambda: d.index(1, 1), lambda: d.index(3, -1), lambda: d.index(2, 0, 1), lambda: d.rotate('a'),
             lambda: deque([1], -1), lambda: deque(5), lambda: deque([1, 2], 2).insert(0, 1), lambda: d + [1],
             lambda: d < [1], lambda: d == [1, 2, 3], lambda: hash(d), lambda: d.rotate(Index(1)), lambda: d]
    return [attempt(call) for call in calls]


def plain():
    d = deque('abcdef')
    out = [d, d.maxlen, deque(d, 3), deque([], 0), bool(deque()), len(Named('xy')), Named('xy')]
    d.extend(d)
    d.extendleft(d)
    out.append(''.join(d))
    e = deque(range(5), maxlen=4)
    e.extend(e)
    e.extendleft(range(2))
    out.append(e)
    e += (8, 9)
    out.append((e, e * 2, 2 * e, e * 0, e * -1, e.copy(), e.copy().maxlen))
    z = deque(maxlen=0)
    z.append(1)
    z.appendleft(2)
    z.extend([1, 2])
    out.append((z, len(z)))
    out.append([deque([1, 2]) < deque([1, 3]), deque([1]) <= deque([1]), deque([2]) > deque([1, 5]),
                deque([1]) >= deque([1, 0]), deque([1]) == deque([1], 4)])
    for one in (deque([1, [2]]), deque([1, 2], 7), Named('pq')):
        for turned in (copy.copy(one), copy.deepcopy(one), pickle.loads(pickle.dumps(one))):
            out.append((type(turned).__name__, turned, turned.maxlen, turned == one))
    own = deque([1])
    own.append(own)
    out.append(repr(own))
    match deque([1, 2, 3]):
        case [first, *rest]:
            out.append((first, rest))
    large = deque()
    for i in range(3000):
        large.append(i)
        if i % 3 == 0:
            large.appendleft(-i)
    while len(large) > 10:
        large.pop()
        large.popleft()
    out.append(large)
    return out


for seed in range(6):
    print(walk(seed, None, 700), walk(seed + 50, 7, 500), walk(seed + 90, 1, 100))
print(owners())
print(cycles())
for part in (ends, changing, live_search, errors, plain):
    for line in part():
        print(line)
'''

THREADS = '''import gc
import threading
from collections import deque

shared = deque()
short = deque(maxlen=16)
turning = deque(range(100))


class Item:
    def __init__(self, value, owner):
        self.value = value
        self.owner = owner


def steps(results, seed):
    """Every item a worker puts in comes out once; cycles through deques of
    its own end while the others work."""
    total = 0
    mine = deque()
    for index in range(400):
        shared.append(seed * 1000 + index)
        shared.appendleft(seed * 1000 + index)
        total += shared.pop() + shared.popleft()
        short.append(Item(index, mine))
        short.extendleft([Item(index, short), index])
        turning.rotate(index % 7 - 3)
        total += (len(turning) == 100) + (len(short) <= 16)
        ring = deque(maxlen=20)
        for value in range(30):
            ring.append(Item(value, ring))
        ring.rotate(index)
        total += sum(item.value for item in ring) + len(ring)
        mine.append(ring)
        if len(mine) > 5:
            total += len(mine.popleft())
        if index % 50 == 0:
            total += sum(turning.copy()) + sum(list(deque(range(index))))
            mine.reverse()
    results.append(total)


def look(stop, wrong):
    while not stop.is_set():
        seen = turning.copy()
        if sorted(seen) != list(range(100)):
            wrong.append(list(seen))
        for item in short.copy():
            if type(item) is not int and item.owner is None:
                wrong.append(item.value)


def collect(stop):
    while not stop.is_set():
        gc.collect()
        stop.wait(0.002)


results, wrong = [], []
stop = threading.Event()
others = [threading.Thread(target=collect, args=(stop,)), threading.Thread(target=look, args=(stop, wrong))]
workers = [threading.Thread(target=steps, args=(results, seed)) for seed in range(3)]
for thread in others + workers:
    thread.start()
for worker in workers:
    worker.join()
stop.set()
for thread in others:
    thread.join()
print(sum(results), len(shared), len(short), sorted(turning) == list(range(100)), wrong)
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program,settings", [
    ("core", PROGRAM, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"},
                      {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3", "PCC_GC_KNOWN_REF_CHECKS": "1"})),
    ("threads", THREADS, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
])
def test_deques_answer_as_in_cpython(tmp_path: Path, pcc_runtime_archive, name, program, settings):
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
