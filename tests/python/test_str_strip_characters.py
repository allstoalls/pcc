"""``str.strip`` with an argument takes whole characters off, not bytes.

A character of the argument that shares bytes with one of the text took part
of it away: ``"日本".strip("月")`` was no text at all.
"""

from __future__ import annotations

import contextlib
import io
import random
import subprocess
from pathlib import Path

from pcc.frontends.python.pipeline import compile_python
from tests.python.runtime_body_model import load_functions

SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_str_accessors.py"
ALPHABET = "ab?@\x00\x7f 0éèê日本月\u0800\uffff\U0001f600\U0001f601"


class Memory:
    """The strings of a call, and what ``py_str_new`` is asked to make."""

    def __init__(self):
        self.bytes, self.made = bytearray(8), None
        names = {"_strip_characters", "py_str_unchanged", "_ascii_members", "_wide_member", "_utf8_non_ws_width", "_utf8_char_width_before"}
        self.functions = {
            "ptr_is_null": lambda pointer: int(pointer == 0), "ptr_add": lambda pointer, offset: pointer + offset, "null": lambda: 0,
            "load_i8": lambda pointer, offset: self.load(pointer + offset, 1), "load_i32": lambda pointer, offset: self.load(pointer + offset, 4),
            "load_i64": lambda pointer, offset: self.load(pointer + offset, 8), "store_i64": self.store,
            "store_i8": self.mark, "memset": self.fill, "stack_alloc": self.room,
            "py_incref": lambda pointer: None, "py_str_new": self.make,
            "_memcmp": lambda left, right, count: int(self.bytes[left:left + count] != self.bytes[right:right + count]),
        }
        load_functions(SOURCE, names, self.functions, local_helpers=False)

    def room(self, count):
        self.bytes += bytes(count)
        return len(self.bytes) - count

    def load(self, address, size):
        assert 0 < address and address + size <= len(self.bytes), "a read past the text"
        return int.from_bytes(self.bytes[address:address + size], "little", signed=True)

    def store(self, pointer, offset, value):
        self.bytes[pointer + offset:pointer + offset + 8] = (value & (1 << 64) - 1).to_bytes(8, "little")

    def mark(self, pointer, offset, value):
        self.bytes[pointer + offset] = value

    def fill(self, pointer, value, count):
        self.bytes[pointer:pointer + count] = bytes([value]) * count

    def make(self, pointer, count):
        return bytes(self.bytes[pointer:pointer + count])

    def text(self, value):
        data = value.encode("utf-8")
        where = self.room(self.functions["PYSTROBJECT_DATA_OFFSET"])
        self.bytes += data + b"\0"
        self.bytes[where + self.functions["PYOBJECTHEADER_TYPE_TAG_OFFSET"]] = self.functions["PY_TYPE_STR"]
        self.store(where, self.functions["PYSTROBJECT_BYTE_LEN_OFFSET"], len(data))
        return where


def test_the_sides_are_those_of_cpython():
    chance = random.Random(168)
    for _ in range(3000):
        value = "".join(chance.choices(ALPHABET, k=chance.randrange(7)))
        chars = "".join(chance.choices(ALPHABET, k=chance.randrange(5)))
        for left, right, name in ((1, 1, "strip"), (1, 0, "lstrip"), (0, 1, "rstrip")):
            memory = Memory()
            text = memory.text(value)
            answer = memory.functions["_strip_characters"](text, memory.text(chars), left, right)
            wanted = getattr(value, name)(chars)
            assert answer == (text if wanted == value else wanted.encode("utf-8")), (value, name, chars)


PROGRAM = '''
class Text(str):
    pass


def of(value, chars):
    return [value.strip(chars), value.lstrip(chars), value.rstrip(chars)]


def typed(value: str, chars: str) -> list:
    return [value.strip(chars), value.lstrip(chars), value.rstrip(chars)]


WORDS = ["", "a", "éa", "aé", "日本日", "xxabcxx", "a\\0b\\0", "éèa", "\\U0001f600x\\U0001f600", "0123", " a "]
for word in WORDS:
    for chars in WORDS + ["è", "月", "\\U0001f601", "0é", "\\x7f@", None]:
        print(ascii(of(word, chars)), ascii(of(Text(word), chars)), type(Text(word).strip(chars)).__name__)
        if chars is not None:
            print(ascii(typed(word, chars)), len(word.strip(chars)), word.strip(chars) == word)
plain = "plain"
print(plain.strip("x") is plain, Text("a").strip("x") == "a")
for bad in (1, b"a"):
    try:
        print("a".strip(bad))
    except TypeError as error:
        print(error)
'''


def test_a_program_strips_as_in_cpython(tmp_path, pcc_runtime_archive):
    source, binary = tmp_path / "strip.py", tmp_path / "strip"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = io.StringIO()
    with contextlib.redirect_stdout(expected):
        exec(compile(PROGRAM, str(source), "exec"), {"__name__": "__main__"})  # noqa: S102
    compile_python(str(source), str(binary), runtime_archive=pcc_runtime_archive)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.splitlines() == expected.getvalue().splitlines()
