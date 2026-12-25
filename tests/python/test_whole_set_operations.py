"""Operations on whole sets answer as in CPython, and own what they keep.

Sets whose keys compare without a callback go through words of keys
(_set_keep_keys, _set_put_words); every other set goes the general way.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = '''import sys


class Key:
    def __init__(self, value, log=None):
        self.value = value
        self.log = log

    def __hash__(self):
        return hash(self.value)

    def __eq__(self, other):
        if self.log is not None:
            self.log.append(self.value)
        if isinstance(other, Key):
            return self.value == other.value
        return self.value == other

    def __repr__(self):
        return 'Key(%r)' % (self.value,)


class Broken(Key):
    __hash__ = Key.__hash__

    def __eq__(self, other):
        raise ValueError('compared ' + str(self.value))


class Plain:
    pass


class Named(set):
    pass


def shown(value):
    if isinstance(value, (set, frozenset)):
        return type(value).__name__ + str(sorted(value, key=repr))
    return repr(value)


def attempt(call):
    try:
        return shown(call())
    except Exception as error:
        return type(error).__name__ + ': ' + str(error)


def operators(a, b):
    return [attempt(lambda: a | b), attempt(lambda: a & b), attempt(lambda: a - b), attempt(lambda: a ^ b),
            attempt(lambda: b - a), a <= b, a < b, a >= b, a > b, a == b, a != b, a.isdisjoint(b)]


def methods(a, b):
    return [attempt(lambda: a.union(b)), attempt(lambda: a.intersection(b)), attempt(lambda: a.difference(b)),
            attempt(lambda: a.symmetric_difference(b)), a.issubset(b), a.issuperset(b), attempt(lambda: a.copy()),
            attempt(lambda: set(a)), attempt(lambda: frozenset(b)), attempt(lambda: a.union()),
            attempt(lambda: a.union(b, [1, 2], ('x', 'y')))]


def changes(a, b):
    out = []
    for change in (lambda s: s.update(b), lambda s: s.update(list(b)), lambda s: s.update(tuple(b), a),
                   lambda s: s.__ior__(b), lambda s: s.update(s), lambda s: s.difference_update(b),
                   lambda s: s.intersection_update(b), lambda s: s.symmetric_difference_update(b)):
        target = set(a)
        change(target)
        out.append(shown(target))
        target.add('more')
        target.discard('more')
        out.append(len(target))
    return out


def pairs():
    numbers = set(range(40))
    words = {'w%d' % i for i in range(30)}
    return [
        (set(), set()), (set(), {1}), ({1}, set()), ({1, 2, 3}, {2, 3, 4}), ({1, 2}, {1, 2, 3}), ({1, 2}, {2, 1}),
        (numbers, set(range(20, 70))), (numbers, words), (words, {'w3', 'w29', 'z'}),
        ({-1, -2, 0, 1}, {-2, 5, -9}), ({2 ** 61 - 1, 2 ** 61 - 2, 0}, {0, 2 ** 61, 2 ** 62, 2 ** 70}),
        ({1, 'a', None, 2.5, (1, 2)}, {True, 'a', (1, 2), 2.5}), ({1.0, 2}, {1, 2.0, 3}),
        ({'\\u00e9', 'e', ''}, {'e', '\\u00e9', '\\u4e2d'}), ({b'x', 'x'}, {'x'}),
        (frozenset([1, 2, 3]), {3, 4}), ({3, 4}, frozenset([1, 2, 3])),
        ({Key(1), Key(2), 3}, {1, 2, Key(3)}), (Named([1, 2]), {2, 3}), ({2, 3}, Named([1, 2])),
        ({frozenset([1]), frozenset([2])}, {frozenset([2]), 1}),
    ]


def sizes():
    out = []
    for n in (0, 1, 4, 5, 6, 10, 11, 21, 22, 43, 44, 85, 86, 700, 2047, 2048, 2049, 5000):
        items = list(range(0, n * 3, 3))
        made = set(items)
        other = set(range(0, n * 2, 2))
        names = set(map(str, items))
        out.append((len(made), len(set(tuple(items))), len(set(made)), len(made | other), len(made & other),
                    len(made - other), len(made ^ other), made == set(items), sorted(made) == items,
                    sorted(names) == sorted(map(str, items)), len(names | made), sum(made.copy()),
                    len(set(items + items)), all(item in made for item in items), -1 in made))
        grown = made.copy()
        for item in range(n):
            grown.add(-item)
        for item in items:
            grown.remove(item)
        out.append((len(grown), sum(grown), sum(grown | made)))
    return out


def errors():
    broken = {Broken(1), Broken(2)}
    log = []
    keys = {Key(1, log), Key(2, log)}
    out = [attempt(lambda: {1, 2} & broken), attempt(lambda: broken | {1}), attempt(lambda: broken == {1, 2}),
           attempt(lambda: set([1, Broken(1)])), attempt(lambda: set([1, []])), attempt(lambda: {1}.union([2, {}])),
           attempt(lambda: {1} | [2]), attempt(lambda: {1}.union(3)), attempt(lambda: {1}.update(3)),
           attempt(lambda: {1}.copy(2)), attempt(lambda: {1}.isdisjoint(4)), attempt(lambda: {1} < 4),
           attempt(lambda: frozenset([1]).add(2)), attempt(lambda: keys & {1, 5}), len(log) > 0]
    target = {5}
    out.append(attempt(lambda: target.update([1, 2, [], 3])))
    out.append(shown(target))
    return out


def identities():
    small = frozenset([1, 2])
    old = 'some text of ' + str(12)
    new = 'some text of ' + str(12)
    kept = {old}
    kept |= {new}
    united = {old} | {new}
    met = {old, 'a', 'b'} & {new}
    listed = set([old, new])
    copied = small.copy()
    return [next(iter(kept)) is old, next(iter(united)) is old, next(iter(met)) is new, next(iter(listed)) is old,
            frozenset(small) is small, copied is small, type(small | {3}).__name__, type({3} | small).__name__,
            type(small.union([3])).__name__, type(Named([1]) | {2}).__name__, type(Named([1]).copy()).__name__]


def aliased():
    s = {1, 2, 3}
    out = [shown(s | s), shown(s & s), shown(s - s), shown(s ^ s), s <= s, s == s, s.isdisjoint(s)]
    s |= s
    s &= s
    out.append(shown(s))
    s -= s
    out.append(shown(s))
    return out


def owners(items):
    a = set(items)
    b = set(items[1:])
    for _ in range(50):
        len(a | b), len(a & b), len(a - b), len(a ^ b), a <= b, a == b, a.isdisjoint(b)
        a.copy(), set(a), frozenset(items), set(items), set(tuple(items)), list(a), sorted(a, key=repr)
        c = set(b)
        c.update(a)
        c.update(items)
        c |= a
        c -= b
        c.union(items, a)
        for item in a:
            pass
        try:
            c.update([items[0], []])
        except TypeError:
            pass


def main():
    for a, b in pairs():
        print(operators(a, b))
        print(methods(a, b))
        if type(a) is set:
            print(changes(a, b))
    print(sizes())
    print(errors())
    print(identities(), aliased())
    for items in (['name' + str(i) for i in range(9)], [Plain() for _ in range(4)],
                  [Key(i) for i in range(3)] + ['a' + str(1)]):
        before = [sys.getrefcount(item) for item in items]
        owners(items)
        print([sys.getrefcount(item) for item in items] == before)


main()
'''

THREADS = '''import gc
import threading

shared = set(range(100))
names = {'n' + str(i) for i in range(100)}
grown = set()


class Item:
    def __init__(self, value):
        self.value = value
        self.me = self


def steps(results, seed):
    total = 0
    for index in range(250):
        low = index % 50
        part = set(range(low, low + 60))
        total += len(shared | part) + len(shared & part) + len(part - shared) + len(shared ^ part)
        text = {'n' + str(i) for i in range(low, low + 60)}
        total += len(names | text) + len(names & text) + len(set(list(text)))
        total += (part <= shared) + (names == text) + len(shared.copy()) + sum(set(shared))
        items = {Item(i) for i in range(8)}
        total += len(items | part) + len(items.copy()) + sum(item.value for item in items)
        grown.update([seed * 1000 + index, 'g' + str(index)])
        grown.update(part)
        seen = grown.copy()
        total += (seed * 1000 + index in seen) + (part <= seen) + (len(seen & part) == len(part))
        total += len(list(grown)) >= len(seen)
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
print(sorted(results), len(grown))
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program,settings", [
    ("whole", PROGRAM, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"},
                       {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3", "PCC_GC_KNOWN_REF_CHECKS": "1"})),
    ("threads", THREADS, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
])
def test_whole_set_operations_answer_as_in_cpython(tmp_path: Path, pcc_runtime_archive, name, program, settings):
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
