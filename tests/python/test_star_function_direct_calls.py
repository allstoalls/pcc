"""A function with ``*args`` or ``**kwargs`` is entered with its arguments in place.

The call used to build the argument tuple and dict of the general protocol
and the function took them apart again: 1.6 microseconds, 0.09 in CPython.
The vector entry now binds the named arguments from the caller's roots and
makes only the tuple and dict that the function itself receives. What the
program prints, which covers binding errors, receivers, closures, methods and
the reference counts of the arguments, must equal CPython's.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

PROGRAM = '''import functools
import sys


def show(function, *args, **kwargs):
    try:
        print(function.__name__, function(*args, **kwargs))
    except TypeError as error:
        print(function.__name__, 'TypeError', error)


def all_args(*args):
    return args


def all_words(**kw):
    return kw


def both(*args, **kw):
    return args, kw


def mixed(a, b=2, *rest, k=3, **kw):
    return a, b, rest, k, kw


def needs(a, *rest, k):
    return a, rest, k


def only_positional(a, /, *rest, **kw):
    return a, rest, kw


def no_star(a, *, k, **kw):
    return a, k, kw


def many(a, b, c, d, e, f, *g, **h):
    return a, b, c, d, e, f, g, h


def too_many(a, b, c, d, e, f, g, *h, **i):
    return a, b, c, d, e, f, g, h, i


def count(*args, step=1):
    index = 0
    for item in args:
        yield index, item
        index += step


def keep(function):
    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        return function(*args, **kwargs)
    return wrapper


def plain_keep(function):
    def wrapper(*args, **kwargs):
        return function(*args, **kwargs)
    return wrapper


class Box:
    def __init__(self, *values, **names):
        self.values = values
        self.names = names

    def add(self, *more, **names):
        return self.values + more, names

    def unnamed(*everything, **names):
        return len(everything), everything[1:], names

    @classmethod
    def make(cls, *values, **names):
        return cls(*values, **names)

    @staticmethod
    def free(*values, **names):
        return values, names

    @plain_keep
    def kept(self, a, b=5):
        return self.values, a, b

    def __call__(self, *args, **kw):
        return args, kw

    def __getitem__(self, *key):
        return key

    def __add__(*both):
        return len(both)

    def __eq__(self, *other):
        return len(other) == 1


class Child(Box):
    def __init__(self, first, *values, **names):
        super().__init__(*values, **names)
        self.first = first

    def add(self, *more, **names):
        return self.first, super().add(*more, **names)


class Name(str):
    pass


class Mean:
    def __eq__(self, other):
        raise ValueError('compared')

    def __hash__(self):
        return hash('a')


def failing(*args, **kw):
    raise ValueError(args, kw)


def rebinding(*args, **kw):
    args = args + (1,)
    kw['new'] = args
    args = None
    return kw


def deleting(*args, **kw):
    del args
    kw = {}
    return kw


def nested(*args, **kw):
    def inner():
        return args, kw
    return inner


def deep(n, *args, **kw):
    if n == 0:
        return args, kw
    return deep(n - 1, n, *args, **{'k%d' % n: n}, **kw)


def typed(*args: int, scale: int = 2) -> int:
    total = 0
    for item in args:
        total += item * scale
    return total


def main():
    for args in ((), (1,), (1, 2), (1, 2, 3, 4)):
        for kw in ({}, {'k': 9}, {'z': 1, 'k': 2, 'y': 3}, {'a': 7}, {'b': 8, 'x': 0}):
            for function in (all_args, all_words, both, mixed, needs, only_positional, no_star):
                show(function, *args, **kw)
    show(many, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, z=1)
    show(many, 1, 2, 3, 4, 5, f=6, z=1)
    show(too_many, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, z=1)
    show(too_many, 1, 2, 3, 4, 5, 6, g=7, z=1)
    print(mixed(1, k=4), mixed(1, 2, 3, z=5), mixed(b=1, a=2, z=3), mixed(*[1, 2, 3], **{'k': 1}))
    print(all_args(), both(), both(1), both(x=1), all_args(1, 'a', None))
    print(list(count(4, 5, 6)), list(count(4, 5, 6, step=2)), list(count()))
    print(keep(mixed)(1, 2, 3, k=4, z=5), keep(mixed).__name__, plain_keep(mixed)(1))
    box = Box(1, 2, x=3)
    print(box.values, box.names, box.add(3), box.add(3, y=4), box.unnamed(), box.unnamed(1, 2, z=3))
    print(Box.make(5, q=6).values, Box.make(5, q=6).names, Box.free(1, a=2), box.free(3), box.make().values)
    print(box.kept(1), box.kept(1, 2), box.kept(b=3, a=4), box(1, 2), box(1, k=2), box[1], box[1, 2], box + 3, box == 4)
    bound = box.add
    print(bound(), bound(9, z=1), bound(*(7, 8), **{'n': 1}))
    unnamed = box.unnamed
    print(unnamed(), unnamed(1), unnamed(1, w=2))
    child = Child('f', 1, 2, m=3)
    print(child.values, child.names, child.first, child.add(4, n=5))
    dynamic = [box, child]
    for item in dynamic:
        print(item.add(1, 2), item.unnamed(3), item.kept(1), item.kept(1, b=2))
    print(all_words(**{Name('n'): 1}), type(list(all_words(**{Name('n'): 1}))[0]).__name__)
    for bad in ({1: 2}, {(): 1}, {Mean(): 1}):
        try:
            print(both(**bad))
        except (TypeError, ValueError) as error:
            print(type(error).__name__, error)
    try:
        failing(1, 'two', three=3)
    except ValueError as error:
        print(error)
    source = {'p': 1}
    changed = rebinding(5, **source)
    print(source, changed)
    print(deleting(1, 2, k=3))
    inner = nested(1, [2], k=[3])
    print(inner(), inner()[1] is inner()[1])
    print(deep(4, 'end', z=0))
    print(typed(1, 2, 3), typed(1, 2, scale=5), typed())
    print(functools.partial(both, 1, a=2)(3, b=4), functools.partial(box.add, 1)(2, z=0))
    print(list(map(both, [1, 2], [3, 4])), sorted([3, 1, 2], key=lambda *a: -a[0]))
    print((lambda *a, **k: (a, k))(1, 2, z=3), max([1, 5, 2], key=lambda *a, **k: a[0]))
    items = [object() for _ in range(3)]
    before = [sys.getrefcount(item) for item in items]
    for _ in range(100):
        both(*items, x=items[0], y=items[1])
        both(items[0], **{'x': items[2]})
        mixed(items[0], k=items[1], z=items[2])
        needs(items[0], items[1], k=items[2])
        try:
            needs(items[0], items[1])
        except TypeError:
            pass
        try:
            mixed(items[0], a=items[1], z=items[2])
        except TypeError:
            pass
        try:
            both(items[0], **{1: items[2]})
        except TypeError:
            pass
    error = None
    print([sys.getrefcount(item) for item in items] == before)


main()
'''

THREADS = '''import gc
import threading


class Item:
    def __init__(self, value):
        self.value = value
        self.me = self


def every(*args, **words):
    return args, words


def rest(first, *args, key=None, **words):
    return first, args, key, words


def work(results, seed):
    total = 0
    for index in range(12000):
        item = Item(index)
        args, words = every(item, index, name=item, seed=seed)
        total += args[0].value + words['name'].value + words['seed']
        first, args, key, words = rest(item, item, item, key=item, other=item)
        total += first.value + args[1].value + key.value + words['other'].value
        try:
            rest(key=item, other=item)
        except TypeError:
            total += 1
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
print(sorted(results))
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program,settings", [
    ("stars", PROGRAM, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"},
                       {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3", "PCC_GC_KNOWN_REF_CHECKS": "1"})),
    ("threads", THREADS, ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"})),
])
def test_star_functions_answer_as_in_cpython(tmp_path: Path, pcc_runtime_archive, name, program, settings):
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
