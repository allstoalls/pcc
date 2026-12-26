"""Shared lists stay consistent while four carriers mutate and read them.

Without the refcount provenance probe every collector runs in container
mode (pcc_gc_fix_backend: GC0 and the count-free GC1-GC4), and every list
transaction takes the list's own container lock (striped 0/1 words,
pcc_container_lock); the probe keeps the graph lock. Either way one list
operation is one transaction: concurrent
adds through append, extend, insert, `+=`, slice assignment and a tuple
extend lose and duplicate nothing; while writers only append, every copy,
slice, stepped slice, repeat, concatenation, sorted() and str.join is a
snapshot of one prefix of the final list (so are tuple() and bytes.join of
a list of bytes); concurrent removes and pops take
each element exactly once; a concurrent reverse only permutes. The C
program checks which lock pcc_list_lock takes on each collector.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python
from tests.owned_c_execution import compile_owned_c_with_runtime


PROGRAM = r'''
import gc
import pcc.virtual_thread as vt
from pcc.extern import extern, c_int64

pause = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)

COUNT = 240
GROUPS = 8


def adder(shared, base):
    index = 0
    while index < COUNT:
        value = base + index
        op = index % 6
        if op == 0:
            shared.append(value)
        elif op == 1:
            shared.extend([value])
        elif op == 2:
            shared.insert(0, value)
        elif op == 3:
            shared += [value]
        elif op == 4:
            end = len(shared)
            shared[end:end] = [value]
        else:
            shared.extend((value,))
        if index % 16 == 0:
            vt.yield_now()
        index += 1
    return COUNT


def appender(shared, names, encoded, base):
    index = 0
    while index < COUNT:
        value = base + index
        if index % 3 == 0:
            shared.append(value)
        elif index % 3 == 1:
            shared.extend([value])
        else:
            shared += [value]
        names.append(str(value))
        encoded.append(str(value).encode())
        if index % 16 == 0:
            vt.yield_now()
        index += 1
    return COUNT


def reader(shared, names, encoded, rounds):
    snaps = []
    last = 0
    round_index = 0
    while round_index < rounds:
        size = len(shared)
        assert size >= last
        last = size
        assert -7 in shared
        assert not (-5 in shared)
        assert shared.count(-7) == 1
        assert shared.index(-7) == 0
        snaps.append(("copy", shared.copy()))
        snaps.append(("slice", shared[:]))
        snaps.append(("step", shared[::2]))
        snaps.append(("twice", shared * 2))
        snaps.append(("plus", shared + [-1]))
        snaps.append(("sorted", sorted(shared)))
        snaps.append(("join", ",".join(names)))
        snaps.append(("tuple", tuple(shared)))
        snaps.append(("bytes", b",".join(encoded)))
        if round_index % 4 == 0:
            vt.yield_now()
        round_index += 1
    return snaps


def remover(shared, base):
    index = 0
    while index < COUNT:
        shared.remove(base + index)
        if index % 16 == 0:
            vt.yield_now()
        index += 1
    return COUNT


def popper(stack):
    taken = []
    done = False
    while not done:
        try:
            taken.append(stack.pop())
        except IndexError:
            done = True
        if len(taken) % 16 == 0:
            vt.yield_now()
    return taken


def reverser(shared, rounds):
    index = 0
    while index < rounds:
        shared.reverse()
        if index % 4 == 0:
            vt.yield_now()
        index += 1
    return rounds


def run(tasks):
    assert vt.carrier_pool_start(4) == 4
    results = []
    try:
        for task in tasks:
            while vt.outcome(task) == vt.OUTCOME_PENDING:
                pause(200000)
            failure = vt.exception(task)
            if failure is not None:
                raise failure
            results.append(vt.result(task))
    finally:
        assert vt.carrier_pool_stop() == 4
    return results


def universe():
    values = []
    group = 0
    while group < GROUPS:
        index = 0
        while index < COUNT:
            values.append(group * 100000 + index)
            index += 1
        group += 1
    return values


def check_prefix(kind, snap, final, final_names, final_encoded):
    if kind == "copy" or kind == "slice":
        return snap == final[:len(snap)]
    if kind == "step":
        return snap == final[0:2 * len(snap):2]
    if kind == "twice":
        half = len(snap) // 2
        return snap[half:] == snap[:half] and snap[:half] == final[:half]
    if kind == "plus":
        return snap[-1] == -1 and snap[:-1] == final[:len(snap) - 1]
    if kind == "sorted":
        return snap == sorted(final[:len(snap)])
    if kind == "tuple":
        return list(snap) == final[:len(snap)]
    if kind == "bytes":
        pieces = snap.decode().split(",")
        index = 0
        while index < len(pieces):
            if pieces[index] != final_encoded[index].decode():
                return False
            index += 1
        return True
    parts = snap.split(",")
    return parts == final_names[:len(parts)]


def main():
    expected = universe()
    # Adds through every list mutation that inserts one value.
    shared = []
    tasks = []
    group = 0
    while group < GROUPS:
        tasks.append(vt.spawn(adder, shared, group * 100000))
        group += 1
    run(tasks)
    print("adds", len(shared), sorted(shared) == expected)

    # Appends against snapshot readers.
    shared = [-7]
    names = ["seed"]
    encoded = [b"seed"]
    tasks = []
    group = 0
    while group < GROUPS:
        tasks.append(vt.spawn(appender, shared, names, encoded, group * 100000))
        if group % 2 == 0:
            tasks.append(vt.spawn(reader, shared, names, encoded, 24))
        group += 1
    results = run(tasks)
    consistent = True
    snapshots = 0
    for result in results:
        if result != COUNT:
            for kind, snap in result:
                snapshots += 1
                if not check_prefix(kind, snap, shared, names, encoded):
                    consistent = False
    print("snapshots", snapshots, consistent, sorted(shared[1:]) == expected, len(names))

    # Removes and pops take each element once.
    shared = list(expected)
    stack = list(expected)
    tasks = []
    group = 0
    while group < GROUPS:
        tasks.append(vt.spawn(remover, shared, group * 100000))
        if group % 2 == 0:
            tasks.append(vt.spawn(popper, stack))
        group += 1
    results = run(tasks)
    taken = []
    for result in results:
        if result != COUNT:
            taken.extend(result)
    print("removes", len(shared), len(stack), sorted(taken) == expected)

    # A concurrent reverse only permutes.
    shared = []
    tasks = [vt.spawn(reverser, shared, 400)]
    group = 0
    while group < GROUPS:
        tasks.append(vt.spawn(appender, shared, [], [], group * 100000))
        group += 1
    tasks.append(vt.spawn(reverser, shared, 400))
    run(tasks)
    gc.collect()
    print("reverse", len(shared), sorted(shared) == expected)


main()
'''

EXPECTED = (
    "adds 1920 True\n"
    "snapshots 864 True True 1921\n"
    "removes 0 0 True\n"
    "reverse 1920 True\n"
)


@pytest.mark.integration
def test_shared_lists_stay_consistent_under_four_carriers(tmp_path, threaded_pcc_runtime_archive):
    source = tmp_path / "list_races.py"
    source.write_text(PROGRAM, encoding="utf-8")
    executable = tmp_path / "list_races"
    compile_python(str(source), str(executable), backend="self",
                   ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    for backend in (0,):
        for run in range(2):
            ran = subprocess.run([str(executable)], capture_output=True, text=True, timeout=120,
                                 env=dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(backend)))
            assert (ran.returncode, ran.stdout, ran.stderr) == (0, EXPECTED, ""), (backend, run)


C_PROGRAM = r"""
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

extern void pcc_list_lock(PyObject *list);
extern void pcc_list_unlock(PyObject *list);
extern int64_t pcc_thread_no_park_depth(void);
extern int64_t pcc_thread_graph_lock_depth(void);
extern int32_t pcc_sole_thread;

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    /* Check the real entry separately. Each control starts a fresh process
       and sets the word before creating the list or starting any thread. */
    int32_t initial = pcc_sole_thread;
    if (argv[1][0] == 'm') pcc_sole_thread = -1;
    else if (argv[1][0] == 'a') pcc_sole_thread = 1;
    else if (argv[1][0] == 'u') pcc_sole_thread = 0;
    else if (argv[1][0] != 's') return 2;
    PyObject *list = py_list_new(0);
    if (!list) return 3;
    pcc_list_lock(list);
    int64_t held = pcc_thread_no_park_depth();
    int64_t depth = pcc_thread_graph_lock_depth();
    pcc_list_unlock(list);
    if (pcc_thread_no_park_depth() != 0 || pcc_thread_graph_lock_depth() != 0) return 4;
    py_decref(list);
    printf("%d %d %lld %lld\n", (int)initial, (int)pcc_sole_thread, (long long)held, (long long)depth);
    return 0;
}
"""


@pytest.mark.integration
def test_list_lock_is_the_container_lock_without_the_probe(tmp_path, pcc_runtime_archive):
    source = tmp_path / "list_lock_mode.c"
    source.write_text(C_PROGRAM, encoding="utf-8")
    binary = tmp_path / "list_lock_mode"
    compile_owned_c_with_runtime(source, binary, runtime_archive=Path(pcc_runtime_archive))
    # Only the owned Linux entry certifies that a second thread has never
    # existed. Unknown (0) must retain the lock, just like multiple (-1).
    initial = 1 if sys.platform.startswith("linux") else 0
    for state, word in (("startup", initial), ("unknown", 0), ("alone", 1), ("more", -1)):
        for probe in ("0", "1"):
            # The provenance probe takes the graph lock even with one thread.
            held = 0 if word == 1 and probe == "0" else 1
            expected = f"{initial} {word} {held} {probe}\n"
            ran = subprocess.run([str(binary), state], capture_output=True, text=True, timeout=60,
                                 env=dict(os.environ, PATH="/nonexistent",
                                          PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe))
            assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected, ""), (probe, state)
