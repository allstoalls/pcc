"""``text += more`` extends the str when the variable has its only reference.

``out += piece`` copied the variable's reference into an operand root, made a
new str of both parts and then released the old one, so a loop that builds a
text of n bytes from small pieces copied about n * n / 2 bytes: 84 times
CPython's time for 20,000 pieces. py_str_append_local gets the variable
itself. It writes into the str only while nobody else can see it, and there
must be room for the bytes; every other append makes a new str as before.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.test_slot_call_lexical_roots import _emit

SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_str_accessors.py"
DATA = abi.PYSTROBJECT_DATA_OFFSET
# The address of the character offsets of a four-character str.
OFFSETS = 4096


class Str:
    def __init__(self, text, usable, count=1, flags=0, cp_len=-1, tag=abi.PY_TYPE_STR):
        self.memory = bytearray(usable)
        self.fields = {
            abi.PYOBJECTHEADER_REFCOUNT_OFFSET: count,
            abi.PYOBJECTHEADER_FLAGS_OFFSET: flags,
            abi.PYOBJECTHEADER_TYPE_TAG_OFFSET: tag,
            abi.PYSTROBJECT_BYTE_LEN_OFFSET: len(text),
            abi.PYSTROBJECT_CP_LEN_OFFSET: cp_len,
            abi.PYSTROBJECT_HASH_OFFSET: 1234,
        }
        self.write(DATA, text + b"\0")

    def write(self, start, data):
        assert start >= DATA and start + len(data) <= len(self.memory), "write past the block"
        self.memory[start:start + len(data)] = data

    @property
    def text(self):
        end = DATA + self.fields[abi.PYSTROBJECT_BYTE_LEN_OFFSET]
        assert self.memory[end] == 0, "no NUL after the text"
        return bytes(self.memory[DATA:end])

    count = property(lambda self: self.fields[abi.PYOBJECTHEADER_REFCOUNT_OFFSET])
    flags = property(lambda self: self.fields[abi.PYOBJECTHEADER_FLAGS_OFFSET])


class At:
    """An address inside a str."""

    def __init__(self, base, offset):
        self.base, self.offset = base, offset


def runtime(round_up=16, no_memory=False):
    """The functions of py_str_accessors.py over Str objects."""
    made, raised, generic, freed = [], [], [], []

    def locate(pointer, offset):
        while isinstance(pointer, At):
            pointer, offset = pointer.base, pointer.offset + offset
        return pointer, offset

    def move(target, source, size):
        base, offset = locate(source, 0)
        data = bytes(base.memory[offset:offset + size])
        assert len(data) == size
        base, offset = locate(target, 0)
        base.write(offset, data)

    def alloc(size, tag, flags):
        if no_memory:
            return None
        made.append(Str(b"", (size + round_up - 1) // round_up * round_up))
        return made[-1]

    def release(value):
        value.fields[abi.PYOBJECTHEADER_REFCOUNT_OFFSET] -= 1

    def retain(value):
        value.fields[abi.PYOBJECTHEADER_REFCOUNT_OFFSET] += 1

    def load(pointer, offset):
        if pointer == OFFSETS:
            assert offset == 0
            return 4
        return pointer.fields[offset]

    def store(pointer, offset, value):
        pointer.fields[offset] = value

    def store_ptr(slot, offset, value):
        slot[0] = value

    def take(slot, value):
        old, slot[0] = slot[0], value
        release(old)

    def fallback(name):
        def call(left, right, *code):
            generic.append((name, left, right) + code)
            return Str(b"generic", 64) if right is not None else None
        return call

    names = {
        "_str_alloc", "_type_of", "_str_append_in_place", "py_str_append_local", "_str_append_publish",
        "_str_known_cp_len", "py_str_unchanged",
    }
    tree = ast.parse(SOURCE.read_text())
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in nodes} == names
    for node in nodes:
        node.decorator_list = []
    namespace = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
    namespace.update({
        "null": lambda: None,
        "ptr_is_null": lambda value: int(value is None),
        "ptr_eq": lambda left, right: int(left is right),
        "is_tagged_int": lambda value: 0,
        "ptr_add": At,
        "load_ptr": lambda slot, offset: slot[0],
        "store_ptr": store_ptr,
        "load_i32": lambda value, offset: value.fields[offset],
        "load_i64": load,
        "atomic_load_i64": lambda value, offset, order: value.fields[offset],
        "store_i32": store,
        "store_i64": store,
        "store_i8": lambda value, offset, byte: locate(value, offset)[0].write(
            locate(value, offset)[1], bytes([byte])),
        "memmove": move,
        "malloc_usable_size": lambda value: len(value.memory),
        "pcc_gc_alloc": alloc,
        "pcc_gc_store_root_take": take,
        "py_incref": retain,
        "py_obj_add": fallback("+"),
        "py_obj_inplace_op": fallback("+="),
        "py_err_occurred": lambda: len(raised),
        "py_exc_new": lambda kind, message: kind,
        "py_raise_owned": raised.append,
        "cstr": str,
        "_str_cp_len": lambda value: len(value.text.decode()),
        "int_to_ptr": lambda address: address,
        "free": freed.append,
    })
    exec(compile(ast.Module(nodes, type_ignores=[]), str(SOURCE), "exec"), namespace)
    namespace.update(made=made, raised=raised, generic=generic, freed=freed)
    return namespace


def append(left, right, mode=1, **options):
    space = runtime(**options)
    slot = [left]
    status = space["py_str_append_local"](right, slot, mode)
    return status, slot[0], space


def test_the_only_reference_grows_in_place_up_to_the_last_byte():
    for room in range(0, 8):
        left = Str("aé".encode(), DATA + 3 + 1 + room, cp_len=2)
        right = Str(b"wxyz", DATA + 5)
        status, value, space = append(left, right)
        assert status == 0 and value.text == "aéwxyz".encode()
        assert value.fields[abi.PYSTROBJECT_CP_LEN_OFFSET] == 6
        assert value.fields[abi.PYSTROBJECT_HASH_OFFSET] == -1
        assert (value is left) == (room >= 4), room
        assert value.count == 1 and left.count == (1 if value is left else 0)
        assert right.text == b"wxyz" and right.count == 1


def test_an_unknown_length_stays_unknown():
    left = Str(b"ab", 96)
    status, value, _ = append(left, Str("é".encode(), 64))
    assert status == 0 and value is left
    assert value.fields[abi.PYSTROBJECT_CP_LEN_OFFSET] == -1


def test_growth_drops_the_character_offsets_of_the_shorter_text():
    left = Str(b"left", 256, flags=abi.PY_FLAG_STR_OFFSETS, cp_len=-OFFSETS)
    status, value, space = append(left, Str(b"right", 64))
    assert status == 0 and value is left and value.text == b"leftright"
    assert space["freed"] == [OFFSETS] and value.fields[abi.PYSTROBJECT_CP_LEN_OFFSET] == 9
    left = Str(b"left", 256, flags=abi.PY_FLAG_STR_OFFSETS, cp_len=-OFFSETS, count=2)
    status, value, space = append(left, Str(b"right", 64))
    assert status == 0 and value is not left and not space["freed"]
    assert value.fields[abi.PYSTROBJECT_CP_LEN_OFFSET] == 9
    assert left.fields[abi.PYSTROBJECT_CP_LEN_OFFSET] == -OFFSETS


@pytest.mark.parametrize("shared", [
    {"count": 2}, {"flags": abi.PY_FLAG_IMMORTAL}, {"flags": abi.PY_FLAG_STR_INTERNED},
    {"flags": abi.PY_FLAG_GC_PINNED},
])
def test_a_str_somebody_else_can_see_is_never_written(shared):
    left = Str(b"left", 256, **shared)
    count = left.count
    status, value, _ = append(left, Str(b"right", 64))
    assert status == 0 and value is not left and value.text == b"leftright"
    assert left.text == b"left" and left.count == count - 1
    assert left.fields[abi.PYSTROBJECT_HASH_OFFSET] == 1234


def test_a_borrowed_value_is_neither_written_nor_released():
    left = Str(b"left", 256)
    status, value, _ = append(left, Str(b"right", 64), mode=0)
    assert status == 0 and value is not left and value.text == b"leftright"
    assert left.text == b"left" and left.count == 1 and value.count == 1


@pytest.mark.parametrize("mode", [0, 1])
def test_an_empty_side_keeps_the_other_object(mode):
    left, right = Str(b"left", 256), Str(b"", 64)
    status, value, space = append(left, right, mode)
    assert status == 0 and value is left and not space["made"]
    assert left.count == 2 - mode and right.count == 1
    left, right = Str(b"", 64), Str(b"right", 256)
    status, value, space = append(left, right, mode)
    assert status == 0 and value is right and not space["made"]
    assert right.count == 2 and left.count == 1 - mode


def test_the_same_str_on_both_sides():
    text = Str(b"ab", 256)
    status, value, _ = append(text, text)
    assert status == 0 and value is not text and value.text == b"abab"


@pytest.mark.parametrize("mode,name", [(1, "+"), (3, "+="), (0, "+"), (2, "+=")])
def test_another_type_uses_the_operator_the_source_has(mode, name):
    left = Str(b"left", 256)
    other = Str(b"", 64, tag=abi.PY_TYPE_INSTANCE)
    status, value, space = append(left, other, mode)
    assert status == 0 and value.text == b"generic"
    assert [call[0] for call in space["generic"]] == [name]
    assert left.text == b"left" and left.count == 1 - (mode & 1)


def test_a_failure_leaves_the_variable_alone():
    left = Str(b"left", DATA + 5)
    status, value, space = append(left, Str(b"right", 64), no_memory=True)
    assert status == -1 and value is left and left.count == 1 and left.text == b"left"
    assert space["raised"] == [19]
    status, value, _ = append(left, None)
    assert status == -1 and value is left and left.count == 1


def test_building_a_text_copies_few_bytes():
    space = runtime()
    slot = [Str(b"", DATA + 1)]
    piece = Str(b"0123456", 64)
    for _ in range(20000):
        assert space["py_str_append_local"](piece, slot, 1) == 0
    assert slot[0].text == b"0123456" * 20000
    copied = sum(value.fields[abi.PYSTROBJECT_BYTE_LEN_OFFSET] for value in space["made"])
    assert copied < 12 * 140000
    assert len(slot[0].memory) < DATA + 140000 * 9 // 8 + 32
    assert all(value.count == 0 for value in space["made"] if value is not slot[0])


def test_one_append_leaves_no_room_to_spare():
    status, value, _ = append(Str(b"a" * 1000, DATA + 1001), Str(b"b", 64))
    assert status == 0 and len(value.memory) < DATA + 1002 + 16


def uses(source):
    return _emit(source)[1].count("@py_str_append_local(") - 1


@pytest.mark.parametrize("body", [
    "    out += more\n",
    "    out = out + more\n",
    "    for i in range(3):\n        out += str(i)\n",
    "    out += 'literal'\n",
    "    out += anything\n",
    "    out += out\n",
    "    try:\n        out += more\n    finally:\n        print(out)\n",
])
def test_a_local_variable_is_appended_to(body):
    source = "def main(more: str, anything):\n    out = str(more)\n" + body + "    return out\n"
    assert uses(source) == 1


@pytest.mark.parametrize("source", [
    # The left operand is the value from before the assignment expression.
    "def main(more: str):\n    out = str(more)\n    out += (out := more)\n    return out\n",
    "def main(more: str):\n    out = str(more)\n    out += str([out := more])\n    return out\n",
    # Another thread can read these at any time.
    "out = ''\ndef main(more: str):\n    global out\n    out += more\n    return out\n",
    "out = ''\nout += str(4)\ndef main():\n    return out\n",
    "def main(more: str):\n    out = str(more)\n    def add():\n        nonlocal out\n        out += more\n"
    "    add()\n    return out\n",
    "def main(more: str):\n    out = str(more)\n    out += more\n    yield out\n",
    # Not the variable's own value.
    "def main(more: str):\n    out = str(more)\n    out = more + out\n    return out\n",
    "def main(more: str):\n    out = str(more)\n    other = out + more\n    return other\n",
])
def test_other_statements_keep_the_ordinary_route(source):
    assert uses(source) == 0


PROGRAM = '''import sys


class Text(str):
    def __add__(self, other):
        return "sub(" + str.__str__(self) + "," + other + ")"


class Reflected:
    def __radd__(self, other):
        return "radd(" + other + ")"


class Holder:
    def __init__(self):
        self.text = ""


def build(count: int) -> str:
    out = ""
    for index in range(count):
        out += str(index)
        out += ","
    return out


def addresses(count: int) -> int:
    out = str(count)
    seen = set()
    for index in range(count):
        out += "abcdefg"
        seen.add(id(out))
    assert len(out) == len(str(count)) + 7 * count
    return len(seen)


def aliases(text: str):
    out = str(text) * 3
    kept = []
    other = out
    out += "1"
    kept.append(other)
    kept.append(out)
    out += "2"
    names = {out: "before"}
    out += "3"
    pair = (out, out)
    out += "4"
    holder = Holder()
    holder.text = out
    out += "5"
    holder.text += "h"
    view = out
    del view
    out += "6"
    return kept, names, pair, holder.text, out, names.get(out), other


def argument(out: str, more: str) -> str:
    out += more
    out += more
    return out


def callers():
    text = str(12345)
    first = argument(text, "x")
    second = argument(text, text)
    third = argument(str(9) + "y", first)
    fourth = argument("literal", "")
    return text, first, second, third, fourth


def hashes(count: int) -> int:
    out = str(count) + "k"
    table = {}
    for index in range(count):
        hash(out)
        table[out] = index
        out += chr(97 + index % 26)
        assert out not in table
    good = 0
    probe = str(count) + "k"
    for index in range(count):
        good += table[probe] == index
        probe += chr(97 + index % 26)
    return good


def unicode(count: int):
    out = str(1)
    for index in range(count):
        assert len(out) == 1 + 2 * index
        out += "\\u00e9\\U0001f600" if index % 2 else "ab"
    return len(out), out[-1], out[count], out.count("\\u00e9"), out == str(1) + "ab\\u00e9\\U0001f600" * (count // 2)


def reading(text: str):
    text += "!"
    seen = []
    for ch in text:
        text += ch.upper()
        seen.append(ch)
    letters = [c for c in text]
    text += "?"
    return "".join(seen), "".join(letters), text


def conditional(flag, text: str):
    if flag:
        out = "constant"
    else:
        out = text
    out += "+"
    out += "+"
    return out, text


def doubled(text: str):
    out = str(text) + "-"
    out += out
    out += out + out
    out += out[1:3]
    out = out + "end"
    return out


def subclasses():
    out: str = Text("ab")
    out += "cd"
    first = out
    text = str(7)
    text += Text("ef")
    more = str(8)
    more += Reflected()
    return first, text, type(text).__name__, more


def errors(value):
    out = str(5) + "z"
    messages = []
    for step in range(2):
        try:
            out += value
        except TypeError as error:
            messages.append(str(error))
        out += "."
    try:
        out += str(1 // (step - 1))
    except ZeroDivisionError as error:
        messages.append(str(error))
    try:
        out += 5
    except TypeError as error:
        messages.append(str(error))
    out += "!"
    return out, messages


def unbound(flag):
    if flag:
        out = "a"
    try:
        out += "b"
    except UnboundLocalError as error:
        return str(error)
    return out


def nested(depth: int) -> str:
    out = "<"
    if depth:
        out += nested(depth - 1)
        out += nested(depth - 1)
    out += ">"
    return out


def comprehension(items):
    out = ""
    for item in items:
        line = ""
        for part in item:
            line += part
            line += " "
        line = line + "|"
        out += line
    return out


def random_steps(seed: int, steps: int) -> int:
    a = str(seed)
    b = a
    c = "start"
    model = [list(a), list(b), list(c)]
    kept = []
    state = seed
    for step in range(steps):
        state = (state * 1103515245 + 12345) % 2147483648
        kind = (state >> 8) % 9
        if kind == 0:
            a += "xy"
            model[0] += "xy"
        elif kind == 1:
            b += a[:5]
            model[1] += model[0][:5]
        elif kind == 2:
            c += b
            model[2] += model[1]
        elif kind == 3:
            b = a
            model[1] = list(model[0])
        elif kind == 4:
            kept.append((a, "".join(model[0])))
        elif kind == 5:
            a = a + "\\u4e2d"
            model[0] += "\\u4e2d"
        elif kind == 6:
            c = b
            model[2] = list(model[1])
        elif kind == 7 and len(a) > 60:
            a = a[-7:]
            model[0] = model[0][-7:]
        elif kind == 8:
            kept.append((c, "".join(model[2])))
            if len(c) > 200:
                c = str(step)
                model[2] = list(c)
        if len(b) > 300:
            b = "short"
            model[1] = list(b)
        for text, letters in ((a, model[0]), (b, model[1]), (c, model[2])):
            if text != "".join(letters) or len(text) != len(letters):
                return -step - 1
    for text, expected in kept:
        if text != expected or hash(text) != hash(expected):
            return -1000000
    return len(kept)


def main() -> None:
    text = build(3000)
    print(len(text), text[:20], text[-20:], text.count(","))
    print(addresses(4000) < 400)
    print(aliases(str(42)))
    print(callers())
    print(hashes(600))
    print(unicode(400))
    print(reading(str(123) + "abc"))
    local = str(77)
    print(conditional(True, local), conditional(False, local), conditional(False, local), local)
    print(doubled("ab"))
    print(subclasses())
    print(errors(3), errors(None), errors(b"x"))
    print(unbound(False), unbound(True))
    print(nested(4))
    print(comprehension([["a", "bc"], [], ["def"]]))
    print([random_steps(seed, 700) for seed in range(1, 9)])


main()
'''


@pytest.mark.integration
def test_a_compiled_program_agrees_with_cpython(tmp_path):
    source = tmp_path / "appends.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "appends"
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
