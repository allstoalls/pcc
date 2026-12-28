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
import struct
import subprocess
import sys
import types

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PYFLOATOBJECT_VALUE_OFFSET,
    PYLISTOBJECT_ITEMS_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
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
WORDS = ROOT / "pcc/runtime/py/py_sort_words.py"


class _Key:
    def __init__(self, value):
        self.value = value


class _Pointer:
    def __init__(self, buffer, offset=0):
        self.buffer, self.offset = buffer, offset


@functools.cache
def _listsort_source():
    """The sort's functions compiled once, with its constants."""
    names = ("_sorted_merge_indices", "_order_by_words", "_key_words", "_str_word", "_strs_alike", "_float_word", "_first_order")
    nodes = [node for node in ast.parse(RUNTIME.read_text()).body
             if (isinstance(node, ast.FunctionDef) and (node.name.startswith("_tim_") or node.name in names))
             or (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and node.targets[0].id.startswith(("_TIM_", "_KEYED_", "_WORD_")))]
    nodes += [node for node in ast.parse(WORDS.read_text()).body
              if isinstance(node, ast.FunctionDef) or isinstance(node, ast.Assign) and node.targets[0].id.startswith(("_FEW", "_BUCKET"))]
    for node in nodes:
        if isinstance(node, ast.FunctionDef):
            node.decorator_list = []
    return nodes, compile(ast.Module(nodes, type_ignores=[]), str(RUNTIME), "exec")


def _listsort_port(keys):
    """The ported merge over a byte-buffer memory, comparing keys[a] < keys[b].

    A key is an address into ``keys``: a load of the key array gives back the
    index, so the preparation of int and str keys runs over real values.
    """
    return _sort_functions(keys)["_sorted_merge_indices"]


def _sort_functions(keys):
    nodes, code = _listsort_source()

    class Word(int):
        """A machine word: its arithmetic wraps."""

        def __add__(self, other):
            return signed(int(self) + int(other))

        def __sub__(self, other):
            return signed(int(self) - int(other))

        def __rsub__(self, other):
            return signed(int(other) - int(self))

        def __xor__(self, other):
            return signed(int(self) ^ int(other))

    def signed(value):
        return Word((value + (1 << 63)) % (1 << 64) - (1 << 63))

    def load_i64(pointer, offset):
        return Word(load_plain(pointer, offset))

    def load_plain(pointer, offset):
        if isinstance(pointer, _Key):
            if type(pointer.value) is tuple:
                assert offset == PYTUPLEOBJECT_LEN_OFFSET
                return len(pointer.value)
            if type(pointer.value) is float:
                assert offset == PYFLOATOBJECT_VALUE_OFFSET
                return int.from_bytes(struct.pack("<d", pointer.value), "little", signed=True)
            data = pointer.value.encode()
            if offset == PYSTROBJECT_BYTE_LEN_OFFSET:
                return len(data)
            assert offset >= PYSTROBJECT_DATA_OFFSET and offset % 8 == 0
            data = data[offset - PYSTROBJECT_DATA_OFFSET:]
            assert data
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
        if isinstance(pointer, _Pointer):
            return load_i64(pointer, offset)
        if isinstance(pointer, _Key):
            return _Key(pointer.value[(offset - PYTUPLEOBJECT_ITEMS_OFFSET) // 8])
        if pointer == "keys":
            assert offset % 8 == 0
            return _Key(keys[offset // 8])
        assert (pointer, offset) == ("list", PYLISTOBJECT_ITEMS_OFFSET)
        return "keys"

    def plain_less(first, second):
        return int(first.value < second.value)

    def word_of(key):
        return key if isinstance(key, int) else signed(key.value * 2 + 1)

    def memset(pointer, value, size):
        pointer.buffer[pointer.offset:pointer.offset + size] = bytes([value]) * size

    def memmove(destination, source, size):
        assert size >= 0
        chunk = bytes(source.buffer[source.offset:source.offset + size])
        assert len(chunk) == size
        destination.buffer[destination.offset:destination.offset + size] = chunk

    namespace = {
        "load_i64": load_i64, "store_i64": store_i64, "memmove": memmove,
        "ptr_add": lambda pointer, offset: _Pointer(pointer.buffer, pointer.offset + offset),
        "stack_alloc": lambda size: _Pointer(bytearray(size)), "load_ptr": load_ptr, "memset": memset,
        "ptr_eq": lambda first, second: int(first is second),
        "malloc": lambda size: _Pointer(bytearray(size)), "free": lambda pointer: None, "null": lambda: None,
        "PYLISTOBJECT_ITEMS_OFFSET": PYLISTOBJECT_ITEMS_OFFSET,
        "PYSTROBJECT_BYTE_LEN_OFFSET": PYSTROBJECT_BYTE_LEN_OFFSET,
        "PYSTROBJECT_DATA_OFFSET": PYSTROBJECT_DATA_OFFSET, "PYFLOATOBJECT_VALUE_OFFSET": PYFLOATOBJECT_VALUE_OFFSET,
        "PYTUPLEOBJECT_LEN_OFFSET": PYTUPLEOBJECT_LEN_OFFSET, "PYTUPLEOBJECT_ITEMS_OFFSET": PYTUPLEOBJECT_ITEMS_OFFSET,
        "PY_TYPE_STR": PY_TYPE_STR, "PY_TYPE_INT": PY_TYPE_INT, "PY_TYPE_FLOAT": PY_TYPE_FLOAT, "PY_TYPE_TUPLE": PY_TYPE_TUPLE,
        "is_tagged_int": lambda key: int(type(key.value) is int and -(1 << 62) <= key.value < 1 << 62),
        "ptr_to_int": word_of, "_type_of": lambda key: KINDS[type(key.value)], "_plain_less": plain_less,
        "logical_shift_left_i64": lambda value, count: signed(int(value) << count),
        "logical_shift_right_i64": lambda value, count: signed((int(value) % (1 << 64)) >> count),
        "_sorted_less": lambda slots, first, second: int(keys[first] < keys[second]),
        "ptr_is_null": lambda pointer: pointer is None,
    }
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            namespace[const.co_name] = types.FunctionType(const, namespace)
    for node in nodes:
        if isinstance(node, ast.Assign):
            namespace[node.targets[0].id] = eval(compile(ast.Expression(node.value), "constant", "eval"))
    return namespace


KINDS = {int: PY_TYPE_INT, str: PY_TYPE_STR, float: PY_TYPE_FLOAT, tuple: PY_TYPE_TUPLE}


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


def test_keys_sort_through_words_as_cpython_does():
    chooser = random.Random(16)
    letters = ["\0", "a", "b", "\x7f", "\u00e9", "\u4e2d", "\U0001f600"]
    floats = [0.0, -0.0, 1.5, -1.5, 5e-324, -5e-324, 1.7e308, -1.7e308, float("inf"), float("-inf")]
    for size in (1, 2, 8, 24, 25, 65, 130, 700):
        shapes = [[low + chooser.randrange(span) for _ in range(size)]
                  for span in (1, 6, 1 << 30, 1 << 62)
                  for low in (0, -(1 << 62), -(span // 2))]
        texts = [["".join(chooser.choices(letters, k=chooser.randrange(length))) for _ in range(size)] for length in (2, 9, 12)]
        shapes += texts
        shapes.append(["common prefix %d" % chooser.randrange(size) for _ in range(size)])
        shapes.append(["a common prefix" + "\0" * chooser.randrange(4) for _ in range(size)])
        shapes.append([chooser.choice(floats) for _ in range(size)])
        shapes.append([chooser.uniform(-1e3, 1e3) for _ in range(size)])
        shapes.append([(first % 3, second) for first, second in zip(shapes[1], texts[1])])
        shapes.append([(text, index % 4) for index, text in enumerate(texts[0])])
        shapes.append([(number,) for number in shapes[-4]])
        shapes.append([(1.5, first % 3, second % 5, text) for first, second, text in zip(shapes[0], shapes[4], texts[2])])
        shapes.append(["same" * chooser.randrange(9) + chooser.choice(letters) for _ in range(size)])
        shapes.append(["x" * chooser.randrange(300) for _ in range(size)])
        # Sorted already, or each below the one before it; and almost so.
        for step in (1, 3):
            up = [float(index // step) for index in range(size)]
            texts = ["%05d" % (index // step) for index in range(size)]
            shapes += [up, up[::-1], up[1:] + [-1.0], up[:0:-1] + [9e9], [9e9] + up[1:], texts, texts[::-1]]
        for keys in shapes:
            for reverse in (False, True):
                expected = sorted(range(len(keys)), key=keys.__getitem__, reverse=reverse)
                assert _ported_permutation(keys, reverse, "list", 0) == expected, (size, keys[:3], reverse)


def test_small_ints_sort_in_place_and_others_stay():
    chooser = random.Random(17)
    for size in (1, 2, 3, 24, 25, 26, 100, 900, 1100):
        shapes = [[low + chooser.randrange(span) for _ in range(size)]
                  for span in (1, 6, 300, 1 << 30, 1 << 62) for low in (0, -(1 << 62), -(span // 2))]
        shapes += [list(range(size)), list(range(size, 0, -1)), [5] * size, list(range(size)) + [3], [7] * size + [1],
                   [index // 3 for index in range(size)], [-(index // 3) for index in range(size)],
                   # Far apart groups of near values, which the first passes leave together.
                   [(index % 3 << 58) + chooser.randrange(1 << 20) for index in range(size)]]
        for values in shapes:
            for reverse in (0, 1):
                for changed in (None, 0, len(values) - 1):
                    words = [value * 2 + 1 for value in values]
                    if changed is not None:
                        words[changed] -= 1
                    items = _Pointer(bytearray(b"".join(word.to_bytes(8, "little", signed=True) for word in words)))
                    spare = _Pointer(bytearray(8 * len(words)))
                    done = _sort_functions(())["pcc_sort_tagged_items"](items, spare, len(words), reverse)
                    found = [int.from_bytes(items.buffer[at:at + 8], "little", signed=True) for at in range(0, len(items.buffer), 8)]
                    assert (done, found) == ((1, sorted(words, reverse=bool(reverse))) if changed is None else (0, words))
