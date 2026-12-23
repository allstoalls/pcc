"""Sets, bytearrays and dict.get(key, default) stay consistent under four carriers.

In container mode a contains or an add of a tagged int or a str holds only
the set's container lock, a bytearray item read or write and a pop hold only
the bytearray's, and dict.get(key, default) of such a key is one lookup
transaction under the dict's (test_set_container_lock.py,
test_bytearray_container_lock.py, test_dict_gc0_locked_get_set.py). Here
eight tasks on four carriers add to one shared set while readers check its
members; remove from a shared set exactly once; write and read their own
bytearray ranges, pop one shared bytearray while bytes() copies it (every
copy is a prefix of the original); and read a shared dict with get() while
writers insert. Equal-hash keys of another type still compare equal through
the rooted operation.

An insert grows the table after its transaction, so four carriers that start
on one new set can fill its eight slots before the first of them has grown
it. The other operations then met a table without an empty slot, and one
carrier raised RuntimeError in most rounds of the second program.
"""
from __future__ import annotations

import os
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python


PROGRAM = r'''
import gc
import pcc.virtual_thread as vt
from pcc.extern import extern, c_int64

pause = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)

COUNT = 240
GROUPS = 8


def set_adder(shared, base):
    private = set()
    index = 0
    while index < COUNT:
        value = base + index
        shared.add(value)
        shared.add("s" + str(value))
        private.add(value)
        assert value in private and value in shared
        assert ("s" + str(value)) in shared
        if index % 16 == 0:
            vt.yield_now()
        index += 1
    return len(private)


def set_reader(shared, rounds):
    last = 0
    round_index = 0
    while round_index < rounds:
        assert -7 in shared and "seed" in shared
        assert not (-5 in shared) and not ("absent" in shared)
        size = len(shared)
        assert size >= last
        last = size
        if round_index % 4 == 0:
            vt.yield_now()
        round_index += 1
    return -1


def set_remover(shared, base):
    index = 0
    while index < COUNT:
        shared.remove(base + index)
        assert not ((base + index) in shared)
        if index % 16 == 0:
            vt.yield_now()
        index += 1
    return COUNT


def byte_writer(buf, base):
    index = base
    while index < base + COUNT:
        buf[index] = (index * 7) & 255
        assert buf[index] == (index * 7) & 255
        assert buf[-len(buf) + index] == (index * 7) & 255
        if index % 16 == 0:
            vt.yield_now()
        index += 1
    return COUNT


def byte_popper(buf):
    taken = []
    done = False
    while not done:
        try:
            taken.append(buf.pop())
        except IndexError:
            done = True
        if len(taken) % 16 == 0:
            vt.yield_now()
    return taken


def byte_copier(buf, original, rounds):
    copies = []
    round_index = 0
    while round_index < rounds:
        copies.append(bytes(buf))
        if round_index % 4 == 0:
            vt.yield_now()
        round_index += 1
    return [copy == original[:len(copy)] for copy in copies]


def dict_writer(shared, base):
    index = 0
    while index < COUNT:
        shared[base + index] = base + index
        shared["k" + str(base + index)] = base + index
        if index % 16 == 0:
            vt.yield_now()
        index += 1
    return COUNT


def dict_reader(shared, base, rounds):
    bad = 0
    round_index = 0
    while round_index < rounds:
        index = 0
        while index < COUNT:
            key = base + index
            found = shared.get(key, -1)
            named = shared.get("k" + str(key), -1)
            if not (found == key or found == -1):
                bad += 1
            if not (named == key or named == -1):
                bad += 1
            if shared.get("fixed", 0) != 99 or shared.get(-3, 0) != 98:
                bad += 1
            index += 1
        vt.yield_now()
        round_index += 1
    return -bad - 1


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


def main():
    expected = universe()
    # Equal-hash keys of another type compare through the rooted operation.
    mixed = {1, "a"}
    mixed.add(True)
    print("mixed", True in mixed, 1.0 in mixed, 2 in mixed, "a" in mixed, "b" in mixed, len(mixed))

    shared = {-7, "seed"}
    tasks = []
    group = 0
    while group < GROUPS:
        tasks.append(vt.spawn(set_adder, shared, group * 100000))
        if group % 2 == 0:
            tasks.append(vt.spawn(set_reader, shared, 200))
        group += 1
    results = run(tasks)
    ints = sorted(value for value in shared if isinstance(value, int))
    names = sorted(value for value in shared if isinstance(value, str))
    print("set adds", len(shared), ints == [-7] + expected,
          names == sorted(["seed"] + ["s" + str(value) for value in expected]),
          [result for result in results if result != -1] == [COUNT] * GROUPS)

    shared = set(expected)
    tasks = []
    group = 0
    while group < GROUPS:
        tasks.append(vt.spawn(set_remover, shared, group * 100000))
        group += 1
    run(tasks)
    print("set removes", len(shared))

    buf = bytearray(GROUPS * COUNT)
    tasks = []
    group = 0
    while group < GROUPS:
        tasks.append(vt.spawn(byte_writer, buf, group * COUNT))
        group += 1
    run(tasks)
    print("bytes written", buf == bytearray((index * 7) & 255 for index in range(GROUPS * COUNT)))

    original = bytes((index % 250) + 1 for index in range(GROUPS * COUNT))
    buf = bytearray(original)
    tasks = []
    group = 0
    while group < GROUPS:
        tasks.append(vt.spawn(byte_popper, buf))
        if group % 2 == 0:
            tasks.append(vt.spawn(byte_copier, buf, original, 48))
        group += 1
    results = run(tasks)
    taken = []
    copies = []
    group = 0
    while group < len(results):
        if group % 3 == 1:
            copies.extend(results[group])
        else:
            taken.extend(results[group])
        group += 1
    print("bytes popped", len(buf), sorted(taken) == sorted(original), len(copies), all(copies))

    shared = {"fixed": 99, -3: 98}
    tasks = []
    group = 0
    while group < GROUPS:
        tasks.append(vt.spawn(dict_writer, shared, group * 100000))
        tasks.append(vt.spawn(dict_reader, shared, group * 100000, 6))
        group += 1
    results = run(tasks)
    gc.collect()
    print("dict gets", len(shared), [result for result in results if result < 0] == [-1] * GROUPS,
          shared.get(expected[-1], -1) == expected[-1], shared.get("missing", "d"))


main()
'''


EXPECTED = (
    "mixed True True False True False 2\n"
    "set adds 3842 True True True\n"
    "set removes 0\n"
    "bytes written True\n"
    "bytes popped 0 True 192 True\n"
    "dict gets 3842 True True d\n"
)


@pytest.mark.integration
def test_sets_bytearrays_and_dict_gets_stay_consistent_under_four_carriers(
        tmp_path, threaded_pcc_runtime_archive):
    source = tmp_path / "container_races.py"
    source.write_text(PROGRAM, encoding="utf-8")
    executable = tmp_path / "container_races"
    compile_python(str(source), str(executable), backend="self",
                   ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    for run in range(2):
        ran = subprocess.run([str(executable)], capture_output=True, text=True, timeout=180,
                             env=dict(os.environ, PATH="/nonexistent"))
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, EXPECTED, ""), run


SMALL_SETS = r'''
import threading

WORKERS = 4
ROUNDS = 400
sets = [set() for _ in range(ROUNDS)]
progress = [0] * WORKERS
errors = []


def worker(seed):
    turn = 0
    while turn < ROUNDS:
        shared = sets[turn]
        progress[seed] = turn + 1
        other = 0
        while other < WORKERS:  # all four start on this round's set together
            if progress[other] > turn:
                other += 1
        try:
            step = 0
            while step < 6:
                item = seed * 100 + step
                shared.add(item)
                if item not in shared:
                    errors.append(("lost", str(item)))
                if (item + 1000) in shared:
                    errors.append(("extra", str(item)))
                shared.discard(item + 1000)
                step += 1
        except Exception as error:
            errors.append((type(error).__name__, str(error)))
        turn += 1


threads = [threading.Thread(target=worker, args=(seed,)) for seed in range(WORKERS)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
expected = sorted(seed * 100 + step for seed in range(WORKERS) for step in range(6))
print(len(errors), sorted(set(errors))[:3], sum(1 for shared in sets if sorted(shared) != expected))
'''


@pytest.mark.integration
def test_carriers_that_fill_a_new_set_together_lose_nothing(tmp_path, threaded_pcc_runtime_archive):
    source = tmp_path / "small_sets.py"
    source.write_text(SMALL_SETS, encoding="utf-8")
    executable = tmp_path / "small_sets"
    compile_python(str(source), str(executable), backend="self",
                   ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    for run in range(3):
        ran = subprocess.run([str(executable)], capture_output=True, text=True, timeout=180,
                             env=dict(os.environ, PATH="/nonexistent"))
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, "0 [] 0\n", ""), run
