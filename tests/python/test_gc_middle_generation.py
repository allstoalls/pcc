"""Automatic collections go through three generations, as CPython's do.

Without a middle one, garbage that outlived a single young collection waited
for a full collection, and full ones ran after every ten young ones. The same
program tells how many collections each generation had under CPython.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

HEAD = '''
import gc
import json
import weakref


class Node:
    __slots__ = ("other", "__weakref__")


def report(start, *more):
    print(json.dumps([d["collections"] - s for d, s in zip(gc.get_stats(), start)] + list(more)))


gc.collect()
start = [d["collections"] for d in gc.get_stats()]
'''
#: Every object stays: a heap that only grows.
GROWS = HEAD + '''
kept = []
for i in range(800000):
    kept.append([i])
report(start, len(kept))
'''
#: Pairs that refer to each other live as long as 1500 more are made, which is
#: often longer than up to the next young collection, and then are garbage.
OUTLIVES = HEAD + '''
freed = []
kept = []
window = []
for i in range(60000):
    a, b = Node(), Node()
    a.other, b.other = b, a
    weakref.finalize(a, freed.append, i)
    window.append(a)
    if len(window) > 1500:
        window.pop(0)
    if i % 30 == 0:
        kept.append([i])
report(start, len(freed), len(window))
'''


def native(tmp_path, archive, program):
    source, binary = tmp_path / "generations.py", tmp_path / "generations"
    source.write_text(program, encoding="utf-8")
    compile_python(str(source), str(binary), runtime_archive=archive)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    return json.loads(ran.stdout)


def host(program):
    ran = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(ran.stdout)


def test_a_growing_heap_is_collected_no_more_often_than_in_cpython(tmp_path, pcc_runtime_archive):
    young, middle, full, kept = native(tmp_path, pcc_runtime_archive, GROWS)
    wanted = host(GROWS)
    assert kept == wanted[3]
    # A full collection of this runtime takes many turns, and none of the middle
    # generation runs until its candidates are judged: there are fewer of both.
    assert wanted[1] // 3 <= middle <= wanted[1] + 1, (young, middle, full, wanted)
    assert 1 <= full <= wanted[2], (young, middle, full, wanted)


def test_garbage_that_outlives_a_young_collection_waits_for_no_full_one(tmp_path, pcc_runtime_archive):
    young, middle, full, freed, window = native(tmp_path, pcc_runtime_archive, OUTLIVES)
    wanted = host(OUTLIVES)
    assert window == wanted[4] == 1500
    assert middle >= 5, (young, middle, full)
    # At most what one round of the middle generation leaves is still there.
    assert freed >= 60000 - 1500 - 11 * 2000, (young, middle, full, freed, wanted)


@pytest.mark.parametrize("program", [GROWS, OUTLIVES], ids=["grows", "outlives"])
def test_the_program_runs_under_the_host(program):
    assert host(program)
