"""s[i] on a long str that is not ASCII does not count from the first byte.

A str is stored as UTF-8, so a character position is a byte position only in
ASCII text. s[i], a slice, find() and count() with bounds all scanned from
byte 0: one index into the middle of 30,000 two-byte characters took 32 us,
1,215 times CPython's. Such a str now records where every 32nd character
begins, once a position needs it. The record hangs off the cached character
count, so nothing changes for a str that is short, ASCII or never indexed.
"""

from __future__ import annotations

import ast
import ctypes
import os
from pathlib import Path
import random
import subprocess
import sys

import pytest

from pcc.runtime.py import py_abi_constants as abi

SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_str_accessors.py"
DEALLOC = SOURCE.with_name("py_obj_dealloc.py")
FUNCTIONS = {
    "_utf8_codepoint_count", "_utf8_word_starts", "_utf8_skip", "_byte_offset_to_cp_offset",
    "_str_known_cp_len", "_str_cp_len", "_str_count_cp", "_str_offsets", "py_str_len",
    "_utf8_byte_offset_for_codepoint",
}


def wrap(value):
    return (value + (1 << 63)) % (1 << 64) - (1 << 63)


class Runtime:
    """The position functions of py_str_accessors.py over real memory."""

    def __init__(self):
        self.blocks = {}
        self.no_memory = False
        self.before_cas = None
        self.scanned = 0
        names = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
        names.update({
            "i64": int, "null": lambda: 0,
            "ptr_is_null": lambda value: int(value == 0),
            "ptr_add": lambda base, offset: base + offset,
            "ptr_to_int": lambda value: value, "int_to_ptr": lambda value: value,
            "load_i8": self.load(ctypes.c_int8), "load_i32": self.load(ctypes.c_int32),
            "load_i64": self.load(ctypes.c_int64), "store_i32": self.store(ctypes.c_int32),
            "store_i64": self.store(ctypes.c_int64),
            "atomic_load_i64": lambda base, offset, order: self.load(ctypes.c_int64)(base, offset),
            "atomic_rmw_i32": self.rmw, "atomic_cas_i64": self.cas,
            "wrapping_mul_i64": lambda left, right: wrap(left * right),
            "malloc": self.malloc, "free": self.free,
            "is_tagged_int": lambda value: 0,
            "py_str_forget_interned": lambda value: None,
            "_type_of": lambda value: abi.PY_TYPE_STR,
            "pcc_gc_free_object_memory": lambda value: self.free(value),
        })
        tree = ast.parse(SOURCE.read_text())
        nodes = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS
                 or isinstance(node, ast.Assign) and node.targets[0].id.startswith("_OFFSETS_")]
        assert {node.name for node in nodes if isinstance(node, ast.FunctionDef)} == FUNCTIONS
        nodes += [node for node in ast.parse(DEALLOC.read_text()).body
                  if isinstance(node, ast.FunctionDef) and node.name == "py_dealloc_str"]
        for node in nodes:
            node.decorator_list = []
        exec(compile(ast.Module(nodes, type_ignores=[]), str(SOURCE), "exec"), names)
        self.names = names
        self.offset = names["_utf8_byte_offset_for_codepoint"]
        self.position = names["_byte_offset_to_cp_offset"]
        self.length = names["py_str_len"]
        self.dealloc = names["py_dealloc_str"]

    def check(self, address, size):
        for start, block in self.blocks.items():
            if start <= address and address + size <= start + len(block):
                return
        raise AssertionError("access outside every live block")

    def load(self, kind):
        size = ctypes.sizeof(kind)

        def load(base, offset):
            self.check(base + offset, size)
            self.scanned += 1
            return kind.from_address(base + offset).value
        return load

    def store(self, kind):
        def store(base, offset, value):
            self.check(base + offset, ctypes.sizeof(kind))
            kind.from_address(base + offset).value = value
        return store

    def rmw(self, how, base, offset, value, order):
        assert how == "or"
        cell = ctypes.c_int32.from_address(base + offset)
        old, cell.value = cell.value, cell.value | value
        return old

    def cas(self, base, offset, expected, value, success, failure):
        if self.before_cas is not None:
            action, self.before_cas = self.before_cas, None
            action()
        cell = ctypes.c_int64.from_address(base + offset)
        old = cell.value
        if old == expected:
            cell.value = value
        return old

    def malloc(self, size):
        if self.no_memory:
            return 0
        block = ctypes.create_string_buffer(size)
        self.blocks[ctypes.addressof(block)] = block
        return ctypes.addressof(block)

    def free(self, address):
        del self.blocks[address]

    def text(self, value, flags=0):
        data = value.encode("utf-8", "surrogatepass")
        s = self.malloc(abi.PYSTROBJECT_SIZE + len(data) + 1)
        ctypes.memmove(s + abi.PYSTROBJECT_DATA_OFFSET, data, len(data))
        store = self.names["store_i64"]
        store(s, abi.PYSTROBJECT_BYTE_LEN_OFFSET, len(data))
        store(s, abi.PYSTROBJECT_CP_LEN_OFFSET, -1)
        self.names["store_i32"](s, abi.PYOBJECTHEADER_FLAGS_OFFSET, flags)
        return s

    def flags(self, s):
        return self.names["load_i32"](s, abi.PYOBJECTHEADER_FLAGS_OFFSET)


ALPHABETS = ["a", "é", "中", "😀", "aé", "ab中", "aé中😀", "\ud800a", "aaaaaaaaaaaaaaa中"]


def starts(value):
    """The byte offset of every character and of the end."""
    offsets = [0]
    for ch in value:
        offsets.append(offsets[-1] + len(ch.encode("utf-8", "surrogatepass")))
    return offsets


@pytest.mark.parametrize("alphabet", ALPHABETS)
@pytest.mark.parametrize("size", [0, 1, 7, 8, 31, 32, 33, 63, 64, 65, 95, 96, 97, 128, 129, 300])
def test_every_position_both_ways(alphabet, size):
    value = "".join(random.Random(size).choices(alphabet, k=size))
    runtime = Runtime()
    s = runtime.text(value)
    offsets = starts(value)
    assert runtime.length(s) == size
    for index, at in enumerate(offsets):
        assert runtime.offset(s, index) == at
    assert runtime.offset(s, -3) == 0 and runtime.offset(s, size + 9) == offsets[-1]
    for index, at in enumerate(offsets):
        assert runtime.position(s, at) == index
    assert runtime.length(s) == size
    runtime.dealloc(s)
    assert not runtime.blocks


def test_the_first_use_may_be_either_direction():
    value = "é中" * 200
    runtime = Runtime()
    s = runtime.text(value)
    assert runtime.position(s, 5 * 150) == 300
    assert runtime.flags(s) & abi.PY_FLAG_STR_OFFSETS
    assert runtime.offset(s, 300) == 5 * 150
    runtime.dealloc(s)
    assert not runtime.blocks


def test_only_a_position_far_from_both_ends_makes_offsets():
    runtime = Runtime()
    s = runtime.text("é" * 1000)
    assert runtime.length(s) == 1000
    for index in (0, 1, 32, 968, 999, 1000):
        assert runtime.offset(s, index) == 2 * index
    assert not runtime.flags(s) & abi.PY_FLAG_STR_OFFSETS
    assert runtime.offset(s, 33) == 66
    assert runtime.flags(s) & abi.PY_FLAG_STR_OFFSETS
    for short in ("a" * 5000, "é" * 127):
        s = runtime.text(short)
        for index in range(len(short)):
            runtime.offset(s, index)
        assert not runtime.flags(s) & abi.PY_FLAG_STR_OFFSETS


def test_a_position_costs_the_same_anywhere():
    runtime = Runtime()
    s = runtime.text("é中" * 20000)
    runtime.offset(s, 20000)
    for index in (40, 9999, 20001, 39950):
        runtime.scanned = 0
        assert runtime.offset(s, index) == (index // 2) * 5 + (index % 2) * 2
        assert runtime.scanned < 60
        runtime.scanned = 0
        assert runtime.position(s, (index // 2) * 5) == index // 2 * 2
        assert runtime.scanned < 60


def test_two_threads_that_make_offsets_at_once_keep_one():
    runtime = Runtime()
    s = runtime.text("é" * 500)
    runtime.length(s)
    runtime.before_cas = lambda: runtime.offset(s, 200)
    assert runtime.offset(s, 100) == 200
    assert len(runtime.blocks) == 2
    assert runtime.offset(s, 201) == 402 and runtime.length(s) == 500
    runtime.dealloc(s)
    assert not runtime.blocks


def test_a_late_count_does_not_replace_offsets():
    runtime = Runtime()
    s = runtime.text("é" * 500)
    runtime.before_cas = lambda: (runtime.length(s), runtime.offset(s, 200))
    assert runtime.length(s) == 500
    assert runtime.flags(s) & abi.PY_FLAG_STR_OFFSETS
    assert runtime.length(s) == 500
    runtime.dealloc(s)
    assert not runtime.blocks


def test_no_memory_for_offsets_is_no_error():
    runtime = Runtime()
    s = runtime.text("é" * 500)
    runtime.no_memory = True
    assert runtime.offset(s, 200) == 400 and runtime.position(s, 600) == 300
    assert not runtime.flags(s) & abi.PY_FLAG_STR_OFFSETS


def test_a_literal_keeps_its_flags():
    runtime = Runtime()
    s = runtime.text("é" * 500, abi.PY_FLAG_IMMORTAL)
    assert runtime.offset(s, 200) == 400 and runtime.offset(s, 201) == 402
    assert runtime.flags(s) == abi.PY_FLAG_IMMORTAL


PROGRAM = '''import sys
import threading


def text(alphabet: str, size: int, seed: int) -> str:
    out = ""
    state = seed
    for index in range(size):
        state = (state * 1103515245 + 12345) % 2147483648
        out += alphabet[(state >> 8) % len(alphabet)]
    return out


def digest(values) -> int:
    total = 7
    for value in values:
        if isinstance(value, str):
            for ch in value:
                total = (total * 31 + ord(ch)) % 1000000007
            total = (total * 31 + len(value)) % 1000000007
        else:
            total = (total * 31 + value + 5) % 1000000007
    return total


def positions(s: str, model: list, seed: int):
    n = len(model)
    state = seed
    found = []
    for step in range(400):
        state = (state * 1103515245 + 12345) % 2147483648
        i = (state >> 8) % n
        state = (state * 1103515245 + 12345) % 2147483648
        j = (state >> 8) % (n + 1)
        if s[i] != model[i] or s[i - n] != model[i] or ord(s[i]) != ord(model[i]):
            return -1, step
        if s[i:j] != "".join(model[i:j]) or s[i:j:3] != "".join(model[i:j:3]):
            return -2, step
        if len(s[i:j]) != max(0, j - i) or s[j:i:-2] != "".join(model[j:i:-2]):
            return -3, step
        found.append(s.find(model[i], i))
        found.append(s.rfind(model[i], 0, j))
        found.append(s.find(s[i:i + 5]))
        found.append(s.count(model[i], i, j))
        found.append(int(s.startswith(model[i], i)))
    return digest(found), len(found)


def copies(s: str):
    list(s)
    s[len(s) // 2]
    parts = [s.upper(), s.lower(), s * 3, s + s, s + "x", "x" + s, s.replace("a", "bb"), s.strip(),
             s.center(len(s) + 9, "*"), s.encode("utf-8").decode("utf-8")]
    lengths = [len(part) for part in parts]
    # These three leave a letter outside ASCII as it is, in pcc alone.
    lengths += [len(s.swapcase()), len(s.title()), len(s.capitalize())]
    middles = [part[len(part) // 2] for part in parts]
    middles.append(s[len(s) // 2])
    return lengths, middles, digest(parts), len(s)


def growing(count: int) -> int:
    out = str(1)
    model = ["1"]
    for index in range(count):
        out += "\\u00e9\\u4e2d"
        model.append("\\u00e9")
        model.append("\\u4e2d")
        middle = len(model) // 2
        if out[middle] != model[middle] or out[-1] != "\\u4e2d" or len(out) != len(model):
            return -index
    kept = out
    out += "\\U0001f600"
    return len(kept) if kept[-1] == "\\u4e2d" and out[-1] == "\\U0001f600" else -1


def many(count: int) -> int:
    total = 0
    for index in range(count):
        s = "\\u00e9" * 400 + str(index)
        total += len(s[200:202]) + ord(s[300])
    return total


def shared(workers: int) -> list:
    results = [0] * workers
    for turn in range(40):
        s = "\\u00e9\\u4e2d" * 3000 + str(turn)

        def read(which: int) -> None:
            good = 0
            for index in range(which, 6000, 997):
                good += s[index] == ("\\u4e2d" if index % 2 else "\\u00e9")
                good += len(s) == 6000 + len(str(turn))
            results[which] += good

        threads = [threading.Thread(target=read, args=(which,)) for which in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    return results


def main() -> None:
    alphabets = ["a", "a\\u00e9", "\\u4e2d", "ab\\u4e2d\\U0001f600", "aaaaaaaaaaaaaaaaaaaa\\u00e9"]
    for alphabet in alphabets:
        for size in (5, 90, 256, 1000):
            s = text(alphabet, size, size)
            print(size, positions(s, list(s), size + 1), digest([s]))
            print(copies(s))
    literal = "\\u4e2d\\u6587 text \\u00e9 " * 40
    print(literal[300], literal[301:310], len(literal))
    print(growing(500), many(3000), shared(4))


main()
'''


@pytest.mark.integration
def test_a_compiled_program_agrees_with_cpython(tmp_path):
    source = tmp_path / "positions.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "positions"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self", str(source), "-o", str(binary)],
        capture_output=True, text=True, timeout=900, cwd=SOURCE.parents[3],
    )
    assert build.returncode == 0, build.stdout + build.stderr
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120, env=env)
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120, env=env)
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, "")
