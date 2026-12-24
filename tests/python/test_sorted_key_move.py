"""sorted(key=...) moves each key into its own key list.

The list is made with room for every key and no one else has it, so the
reference moves out of the frame's result slot without a lock or a count.
"""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.runtime.py import py_abi_constants as abi

SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_obj_ops_compare.py"
KEYS, ITEMS, RESULT = 1000, 2000, 3000


def move(index, *, value="key", length=None, capacity=4):
    """(result, memory) of the real _sorted_key_moved for key ``index``."""
    node = next(node for node in ast.parse(SOURCE.read_text()).body
                if isinstance(node, ast.FunctionDef) and node.name == "_sorted_key_moved")
    memory = {
        KEYS + abi.PYLISTOBJECT_LENGTH_OFFSET: index if length is None else length,
        KEYS + abi.PYLISTOBJECT_CAPACITY_OFFSET: capacity,
        KEYS + abi.PYLISTOBJECT_ITEMS_OFFSET: ITEMS,
        RESULT: value,
    }
    writes = []

    def store(base, offset, word):
        writes.append(base + offset)
        memory[base + offset] = word

    namespace = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
    namespace.update(
        load_ptr=lambda base, offset: memory[base + offset],
        load_i64=lambda base, offset: memory[base + offset],
        store_ptr=store, store_i64=store, null=lambda: None,
        ptr_is_null=lambda word: int(word is None),
    )
    exec(compile(ast.Module([node], type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace["_sorted_key_moved"](KEYS, RESULT, index), memory, writes


def test_a_key_moves_to_the_end_before_its_slot_forgets_it():
    moved, memory, writes = move(2)
    assert moved == 1
    assert memory[ITEMS + 16] == "key" and memory[RESULT] is None
    assert memory[KEYS + abi.PYLISTOBJECT_LENGTH_OFFSET] == 3
    assert writes == [ITEMS + 16, KEYS + abi.PYLISTOBJECT_LENGTH_OFFSET, RESULT]


@pytest.mark.parametrize("change", (
    {"value": None}, {"length": 0}, {"length": 3}, {"capacity": 2},
))
def test_a_list_that_a_key_function_changed_is_left_to_the_append(change):
    moved, _memory, writes = move(2, **change)
    assert moved == 0 and writes == []


PROGRAM = """
import gc


class Key:
    live = 0

    def __init__(self, rank):
        self.rank = rank
        Key.live += 1

    def __del__(self):
        Key.live -= 1

    def __lt__(self, other):
        return self.rank < other.rank


def by_key(item):
    return Key(-item)


def failing(item):
    if item == 3:
        raise ValueError("no key for " + str(item))
    return Key(item)


def nested(item):
    return sorted([item, 2, 1], key=lambda value: -value)


def bound(item):
    return str(item).zfill(3)


def main():
    items = [5, 3, 9, 1, 7, 3]
    print(sorted(items, key=by_key), Key.live)
    print(sorted(items, key=by_key, reverse=True), Key.live)
    try:
        sorted(items, key=failing)
    except ValueError as error:
        print("failed", error, Key.live)
    print(sorted(items, key=nested))
    print(sorted(items, key=bound), sorted(items, key=str), sorted(items, key=None))
    print(sorted((), key=by_key), sorted((4,), key=by_key), Key.live)
    words = ["b", "A", "c", "B", "a"]
    print(sorted(words, key=str.lower), sorted(words, key=len), sorted(words, key="cabBA".index))
    print(sorted({3: 1, 1: 2, 2: 0}, key={3: 1, 1: 2, 2: 0}.get))
    shared = Key(1)
    print(sorted(range(6), key=lambda item: shared), Key.live)
    try:
        sorted([1, "a", 2], key=lambda item: item)
    except TypeError as error:
        print("type", error)
    many = sorted(range(5000), key=lambda item: (item * 7919) % 5003)
    print(many[:5], many[-3:], len(set(many)))
    del shared
    gc.collect()
    print(Key.live)


main()
"""


@pytest.mark.integration
def test_sorted_with_keys_matches_python(tmp_path):
    source = tmp_path / "sorted_keys.py"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "sorted_keys"
    compile_python(str(source), str(binary), backend="self")
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout) == (0, expected.stdout), run.stderr
