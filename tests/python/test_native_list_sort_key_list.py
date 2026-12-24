"""list.sort() orders through a list of keys, or as sorted() does without one.

A key the compiler evaluates inline (an attribute, an index, ``len``, a
tuple of those) was put into a (key, index, item) tuple for every item, and
the tuples were sorted. That compared keys with ``==`` first, which
list.sort never calls, and cost three times sorted(). The keys now go into a
parallel list, by which the runtime rearranges the items
(py_list_sort_by_keys). Without a key, list.sort copied the items through
the iterator protocol; it now shares sorted()'s path.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python


PROGRAM = r'''
class Rank:
    calls = []

    def __init__(self, value):
        self.value = value

    def __lt__(self, other):
        Rank.calls.append("lt")
        return self.value < other.value

    def __eq__(self, other):
        Rank.calls.append("eq")
        return self.value == other.value


class Item:
    def __init__(self, rank, label):
        self.rank = rank
        self.label = label
        self.order = Rank(rank)
        self.pair = (rank, label)


def labels(items):
    return "".join(item.label for item in items)


def build(ranks):
    return [Item(rank, chr(97 + index % 26)) for index, rank in enumerate(ranks)]


def attempt(name, items, action):
    before = labels(items)
    try:
        action()
    except Exception as error:
        print(name, type(error).__name__ + ":", error, labels(items) == before, len(items))
    else:
        print(name, "sorted", labels(items))


def keyed():
    ranks = [5, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5, 8, 9, 7, 9, 3, 2, 3, 8, 4]
    for reverse in (False, True):
        items = build(ranks)
        if reverse:
            items.sort(key=lambda item: item.rank, reverse=True)
        else:
            items.sort(key=lambda item: item.rank)
        print(labels(items))
        if reverse:
            items.sort(key=lambda item: (item.rank, item.label), reverse=True)
        else:
            items.sort(key=lambda item: (item.rank, item.label))
        print(labels(items))
        if reverse:
            items.sort(key=lambda item: item.pair[1], reverse=True)
        else:
            items.sort(key=lambda item: item.pair[1])
        print(labels(items))
    words = ["pear", "fig", "banana", "kiwi", "apple", "date", "plum", "lime", "cherry", "nut"]
    words.sort(key=len)
    print(words)
    words.sort(key=lambda word: word[-1])
    print(words)
    words.sort(key=lambda word: -len(word))
    print(words)
    empty = []
    empty.sort(key=len)
    one = ["only"]
    one.sort(key=len, reverse=True)
    print(empty, one)


def only_less_than():
    items = build([3, 1, 2, 1, 3, 2])
    Rank.calls.clear()
    items.sort(key=lambda item: item.order)
    print(labels(items), sorted(set(Rank.calls)), len(Rank.calls))
    ranks = [item.order for item in items]
    Rank.calls.clear()
    ranks.sort(reverse=True)
    print([rank.value for rank in ranks], sorted(set(Rank.calls)))


def errors():
    items = build([3, 1, 2])
    items[1].rank = "one"
    attempt("mixed keys", items, lambda: items.sort(key=lambda item: item.rank))
    items = build([3, 1, 2])
    del items[2].label
    items[2].label = "z"
    del items[1].rank
    attempt("missing key", items, lambda: items.sort(key=lambda item: item.rank, reverse=True))
    mixed = [3, "1", 2.0]
    try:
        mixed.sort()
    except TypeError as error:
        print("mixed items", error, mixed)
    try:
        mixed.sort(reverse=True)
    except TypeError as error:
        print("mixed items reversed", error, mixed)


def unkeyed():
    for size in (0, 1, 2, 3, 15, 16, 17, 40, 300):
        numbers = [(index * 7919) % 101 - 50 for index in range(size)]
        texts = ["n%d" % number for number in numbers]
        halves = [number / 2 for number in numbers]
        pairs = [(number % 7, text) for number, text in zip(numbers, texts)]
        for values in (numbers, texts, halves, pairs):
            up = values[:]
            up.sort()
            down = values[:]
            down.sort(reverse=True)
            print(size, up == sorted(values), down == sorted(values, reverse=True), up[:3], down[:3])
    same = [1, True, 1.0, 0, False, 0.0] * 3
    same.sort()
    print(same)
    same.sort(reverse=True)
    print(same)


class Watcher:
    seen = []

    def __init__(self, owner, value):
        self.owner = owner
        self.value = value

    def __lt__(self, other):
        Watcher.seen.append(len(self.owner))
        return self.value < other.value


def receiver_is_empty_meanwhile():
    watched = []
    for value in (3, 1, 2):
        watched.append(Watcher(watched, value))
    watched.sort()
    print([w.value for w in watched], set(Watcher.seen))
    Watcher.seen.clear()
    watched.sort(key=lambda w: (w, 0))
    print([w.value for w in watched], set(Watcher.seen))


keyed()
only_less_than()
errors()
unkeyed()
receiver_is_empty_meanwhile()
'''


@pytest.mark.integration
def test_list_sort_matches_cpython(tmp_path, threaded_pcc_runtime_archive):
    source = tmp_path / "list_sort.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    executable = tmp_path / "list_sort"
    compile_python(str(source), str(executable), backend="self",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    ran = subprocess.run([str(executable)], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, PATH="/nonexistent"))
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")
