"""sorted() and list.sort() order like CPython's listsort, NaN included.

A NaN compares neither less nor greater than anything, so the result of a
sort containing one depends on exactly which comparisons the algorithm
makes. The general path ran a bottom-up merge sort and placed NaNs where
CPython's timsort does not. It now runs CPython 3.15's listsort over the
key index array: count_run, binary insertion to minrun, powersort merging
and galloping, with reverse=True sorting a reversed array and reversing the
result. Sizes cross the 64-element minrun boundary.
"""
from __future__ import annotations

import ast
import functools
import os
from pathlib import Path
import random
import subprocess
import sys
import types

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_STR,
    PYLISTOBJECT_ITEMS_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
)


PROGRAM = r'''
NAN = float("nan")


class Lcg:
    # A fixed generator: the comparison is about sorting, not about random.
    def __init__(self, seed):
        self.state = seed

    def random(self):
        self.state = (self.state * 6364136223846793005 + 1442695040888963407) % (1 << 64)
        return (self.state >> 11) / float(1 << 53)

    def randrange(self, stop):
        return int(self.random() * stop)


class Word(str):
    # A str subclass orders by its own method, not by its bytes.
    def __lt__(self, other):
        return str.__lt__(other, self)


class Ranked:
    def __init__(self, rank, label):
        self.rank = rank
        self.label = label

    def __lt__(self, other):
        return self.rank < other.rank


def show(values):
    return [("nan" if v != v else v) for v in values]


def nan_positions(values):
    return [index for index, value in enumerate(values) if value != value]


def main():
    print(show(sorted([3.0, NAN, 1.0, 2.0])))
    print(show(sorted([NAN, 3.0, 1.0, 2.0])))
    print(show(sorted([2.0, 1.0, NAN, 0.5, 4.0, 3.0])))
    print(show(sorted([5, NAN, 2, NAN, 1, 7, 3], reverse=True)))
    print(show(sorted([3.0, NAN, 1.0], key=lambda v: -v if v == v else v)))
    data = [3.0, NAN, 1.0, 2.0]
    data.sort()
    print(show(data))
    mixed = [3, NAN, 1.0, 2, NAN, 0.5]
    mixed.sort()
    print(show(mixed))
    rng = Lcg(5)
    for size in (8, 30, 63, 64, 65, 100, 300, 1000, 2500):
        values = [rng.random() for _ in range(size)]
        for index in range(0, size, 7):
            values[index] = NAN
        ascending = sorted(values)
        descending = sorted(values, reverse=True)
        print(size, nan_positions(ascending)[:12], nan_positions(descending)[:12],
              show(ascending[:2]), show(descending[-2:]))
    runs = [float(index % 50) for index in range(400)] + [NAN] * 3 + [float(400 - index) for index in range(400)]
    print(nan_positions(sorted(runs))[:6], show(sorted(runs)[395:405]))
    people = [Ranked(rng.randrange(5), str(index)) for index in range(200)]
    print("".join(person.label[-1] for person in sorted(people)[:40]))
    print("".join(person.label[-1] for person in sorted(people, reverse=True)[:40]))
    prepared(rng)


def prepared(rng):
    """Keys that are all ints or all strs are compared through words."""
    for size in (7, 8, 9, 64, 65, 700):
        for span in (1, 5, 1 << 40, 1 << 61):
            for low in (0, -span // 2, -(1 << 62), (1 << 62) - span):
                people = [Ranked(low + rng.randrange(span), index) for index in range(size)]
                for reverse in (False, True):
                    found = sorted(people, key=lambda person: person.rank, reverse=reverse)
                    print(size, span, low, reverse, [(p.rank, p.label) for p in found[:4] + found[-3:]])
    limits = [(1 << 62) - 1, -(1 << 62), 0, 1 << 62, -(1 << 62) - 1, 1, True, -1, 1 << 70, False]
    print(sorted(limits), sorted(limits, reverse=True))
    print(sorted(limits[:3] * 3), sorted(limits[:3] * 3, reverse=True))
    words = ["", "a", "a\0", "a\0\0", "abcdefg", "abcdefgh", "abcdefgh\0", "abcdefghi", "abcdefgi",
             "\x7f", "\x80", "\u00e9", "\u4e2d\u6587", "\u4e2d\u6588", "\U0001f600", "abcdefg\u00ff", "z" * 30, "z" * 31]
    for size in (8, 18, 200):
        chosen = [words[rng.randrange(len(words))] for _ in range(size)]
        for reverse in (False, True):
            print([ascii(word) for word in sorted(chosen, reverse=reverse)][:40])
            pairs = sorted(enumerate(chosen), key=lambda pair: pair[1], reverse=reverse)
            print([index for index, word in pairs][:60])
    chosen.sort()
    print(chosen == sorted(chosen), len(chosen))
    print([str(word) for word in sorted([Word(word) for word in words[:10]])] == sorted(words[:10], reverse=True))
    print(["%s" % word for word in sorted([Word("b")] + ["c", "a", "d", "f", "e", "h", "g"])])
    for bad in ([1, 2, 3, 4, 5, 6, 7, "8"], ["1", "2", "3", "4", "5", "6", "7", None]):
        try:
            print(sorted(bad))
        except TypeError as error:
            print("TypeError", error)


main()
'''


@pytest.mark.integration
def test_sort_order_matches_cpython_listsort_on_five_collectors(tmp_path, threaded_pcc_runtime_archive):
    source = tmp_path / "timsort_order.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    executable = tmp_path / "timsort_order"
    compile_python(str(source), str(executable), backend="self",
                   ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    for backend in (0,):
        ran = subprocess.run([str(executable)], capture_output=True, text=True, timeout=120,
                             env=dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(backend)))
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, ""), backend


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime/py/py_obj_ops_compare.py"


class _Key:
    def __init__(self, value):
        self.value = value


class _Pointer:
    def __init__(self, buffer, offset=0):
        self.buffer, self.offset = buffer, offset


@functools.cache
def _listsort_source():
    """The sort's functions compiled once, with its constants."""
    tree = ast.parse(RUNTIME.read_text())
    nodes = [node for node in tree.body
             if (isinstance(node, ast.FunctionDef)
                 and (node.name.startswith("_tim_") or node.name in (
                     "_sorted_merge_indices", "_sort_by_words", "_pack_int_keys", "_str_prefix_word", "_str_key_prefixes")))
             or (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and node.targets[0].id.startswith(("_TIM_", "_KEYED_", "_SORT_WORDS_")))]
    return nodes, compile(ast.Module(nodes, type_ignores=[]), str(RUNTIME), "exec")


def _listsort_port(keys):
    """The ported merge over a byte-buffer memory, comparing keys[a] < keys[b].

    A key is an address into ``keys``: a load of the key array gives back the
    index, so the preparation of int and str keys runs over real values.
    """
    nodes, code = _listsort_source()

    def signed(value):
        return (value + (1 << 63)) % (1 << 64) - (1 << 63)

    def load_i64(pointer, offset):
        if isinstance(pointer, _Key):
            data = pointer.value.encode()
            if offset == PYSTROBJECT_BYTE_LEN_OFFSET:
                return len(data)
            assert offset == PYSTROBJECT_DATA_OFFSET
            # Whatever follows the str in memory.
            return int.from_bytes((data + b"\xee" * 8)[:8], "little", signed=True)
        start = pointer.offset + offset
        assert 0 <= start and start + 8 <= len(pointer.buffer)
        return int.from_bytes(pointer.buffer[start:start + 8], "little", signed=True)

    def store_i64(pointer, offset, value):
        start = pointer.offset + offset
        assert 0 <= start and start + 8 <= len(pointer.buffer)
        pointer.buffer[start:start + 8] = value.to_bytes(8, "little", signed=True)

    def load_ptr(pointer, offset):
        if isinstance(pointer, dict):
            return pointer[offset]
        if pointer == "keys":
            assert offset % 8 == 0
            return _Key(keys[offset // 8])
        assert (pointer, offset) == ("list", PYLISTOBJECT_ITEMS_OFFSET)
        return "keys"

    def order_of_strings(first, second):
        a, b = first.value.encode(), second.value.encode()
        return (a > b) - (a < b)

    def stack_alloc(size):
        # The pair of pointers handed to the str comparison, or timsort's state.
        return {} if size == 16 else _Pointer(bytearray(size))

    def memmove(destination, source, size):
        assert size >= 0
        chunk = bytes(source.buffer[source.offset:source.offset + size])
        assert len(chunk) == size
        destination.buffer[destination.offset:destination.offset + size] = chunk

    namespace = {
        "load_i64": load_i64, "store_i64": store_i64, "memmove": memmove,
        "ptr_add": lambda pointer, offset: _Pointer(pointer.buffer, pointer.offset + offset),
        "stack_alloc": stack_alloc, "load_ptr": load_ptr,
        "store_ptr": lambda pointer, offset, value: pointer.__setitem__(offset, value),
        "malloc": lambda size: _Pointer(bytearray(size)), "free": lambda pointer: None, "null": lambda: None,
        "PYLISTOBJECT_ITEMS_OFFSET": PYLISTOBJECT_ITEMS_OFFSET,
        "PYSTROBJECT_BYTE_LEN_OFFSET": PYSTROBJECT_BYTE_LEN_OFFSET,
        "PYSTROBJECT_DATA_OFFSET": PYSTROBJECT_DATA_OFFSET, "PY_TYPE_STR": PY_TYPE_STR,
        "is_tagged_int": lambda key: int(type(key.value) is int and -(1 << 62) <= key.value < 1 << 62),
        "untag_int": lambda key: key.value, "ptr_to_int": lambda key: key.value * 2 + 1,
        "_type_of": lambda key: PY_TYPE_STR if type(key.value) is str else -1,
        "_str_threeway": order_of_strings,
        "logical_shift_left_i64": lambda value, count: signed(value << count),
        "logical_shift_right_i64": lambda value, count: signed((value % (1 << 64)) >> count),
        "_sorted_less": lambda slots, first, second: int(keys[first] < keys[second]),
        "ptr_is_null": lambda pointer: pointer is None,
    }
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            namespace[const.co_name] = types.FunctionType(const, namespace)
    for node in nodes:
        if isinstance(node, ast.Assign):
            namespace[node.targets[0].id] = node.value.value
    return namespace["_sorted_merge_indices"]


def _ported_permutation(keys, reverse, slots="slots", keyed=1):
    count = len(keys)
    order = _Pointer(bytearray(b"".join(index.to_bytes(8, "little") for index in range(count))))
    scratch = _Pointer(bytearray(8 * count))
    assert _listsort_port(keys)(slots, keyed, order, scratch, count, int(reverse)) == 0
    result = [int.from_bytes(order.buffer[i * 8:i * 8 + 8], "little") for i in range(count)]
    assert scratch.buffer == order.buffer
    return result


def test_ported_listsort_matches_cpython_permutations():
    nan = float("nan")
    chooser = random.Random(15)
    sizes = list(range(2, 72)) + [100, 127, 128, 129, 200, 500, 1000, 3000]
    for size in sizes:
        for trial in range(3):
            shapes = (
                [chooser.random() for _ in range(size)],
                [float(chooser.randrange(4)) for _ in range(size)],
                [float(index) for index in range(size)],
                [float(size - index) for index in range(size)],
                [float(index % 9) for index in range(size)],
            )
            for keys in shapes:
                keys = list(keys)
                for index in range(trial, size, 5 + trial):
                    keys[index] = nan
                for reverse in (False, True):
                    expected = sorted(range(size), key=keys.__getitem__, reverse=reverse)
                    assert _ported_permutation(keys, reverse) == expected, (size, trial, reverse)


def test_int_and_str_keys_sort_through_words_as_cpython_does():
    chooser = random.Random(16)
    letters = ["\0", "a", "b", "\x7f", "\u00e9", "\u4e2d", "\U0001f600"]
    for size in (8, 9, 63, 64, 65, 130, 1000):
        shapes = [[low + chooser.randrange(span) for _ in range(size)]
                  for span in (1, 6, 1 << 30, 1 << 62)
                  for low in (0, -(1 << 62), -(span // 2))]
        shapes += [["".join(chooser.choices(letters, k=chooser.randrange(length))) for _ in range(size)]
                   for length in (2, 9, 12)]
        shapes.append(["common prefix %d" % chooser.randrange(size) for _ in range(size)])
        for keys in shapes:
            for reverse in (False, True):
                expected = sorted(range(size), key=keys.__getitem__, reverse=reverse)
                assert _ported_permutation(keys, reverse, "list", 0) == expected, (size, keys[:3], reverse)
