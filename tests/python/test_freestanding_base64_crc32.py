"""The runtime's base64 and CRC-32 loops against CPython's binascii.

The functions have C signatures, so the test calls them directly. The program
binascii_module.py checks the module on top of them.
"""

from __future__ import annotations

import binascii
import ctypes
import platform
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline

RUNTIME = Path(__file__).absolute().parents[2] / "pcc" / "runtime" / "py"
TARGET = "arm64-apple-darwin"
native = pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64"
                              else "requires a native Darwin arm64 library")
PADDED, STRICT, PAD_IGNORED = 1, 2, 4
SIZES = (*range(0, 40), 63, 64, 65, 255, 256, 1000, 4099)
DIGITS = binascii.BASE64_ALPHABET
TABLE = bytes(DIGITS.index(ch) if ch in DIGITS else 64 if ch == 61 else 255 for ch in range(256))


@pytest.fixture(scope="module")
def own(tmp_path_factory):
    from pcc.backend.owned_object_emit import emit_owned_object

    folder = tmp_path_factory.mktemp("base64")
    objects = []
    for name in ("freestanding_base64", "freestanding_crc32"):
        text = folder / f"{name}.ll"
        pipeline.compile_python(str(RUNTIME / f"{name}.py"), str(text), emit_llvm_only=True, python_library=True,
                                target_triple=TARGET)
        objects.append(folder / f"{name}.o")
        objects[-1].write_bytes(emit_owned_object(text.read_text("utf-8"), TARGET))
    path = folder / "own_base64.dylib"
    subprocess.run(["cc", "-dynamiclib", "-o", path, *objects], check=True)
    library = ctypes.CDLL(str(path))
    word, text = ctypes.c_int64, ctypes.c_char_p
    for name, arguments in (("pcc_base64_encode", (text, text, word, text, word)),
                            ("pcc_base64_decode", (ctypes.POINTER(word), text, text, word, text, word)),
                            ("pcc_zlib_crc32_update", (word, text, word))):
        getattr(library, name).argtypes = arguments
        getattr(library, name).restype = word
    return library


def encode(own, data, digits=DIGITS, padded=1):
    # The bytes after the result must stay as they are.
    out = ctypes.create_string_buffer(b"\xaa" * (len(data) * 2 + 16))
    size = own.pcc_base64_encode(out, data, len(data), digits, padded)
    assert set(out.raw[size:-1]) == {0xAA}
    return out.raw[:size]


def decode(own, data, rules, stops=()):
    """The failure and the bytes; ``stops`` are the ends of the first parts."""
    room = len(data) * 3 // 4
    out = ctypes.create_string_buffer(b"\xaa" * (room + 16))
    state = (ctypes.c_int64 * 5)()
    failure = 0
    for stop in (*stops, len(data)):
        failure = failure or own.pcc_base64_decode(state, out, data, stop, TABLE, rules)
    assert set(out.raw[room:-1]) == {0xAA}
    return failure, out.raw[:state[1]]


def test_crc_table():
    """Each row is the one before it with four more bits of zeros."""
    source = (RUNTIME / "freestanding_crc32.py").read_text("utf-8")
    rows = source.split('"pcc_crc32_half_bytes",')[1].split(")")[0]
    table = [int(word, 16) for word in re.findall(r"0x[0-9A-F]{8}", rows)]
    assert len(table) == 256
    row = []
    for value in range(16):
        for _ in range(4):
            value = (value >> 1) ^ 0xEDB88320 if value & 1 else value >> 1
        row.append(value)
    last = row
    for start in range(0, 256, 16):
        assert table[start:start + 16] == row
        row = [(value >> 4) ^ last[value & 15] for value in row]


@native
def test_crc32(own):
    chance = random.Random(1)
    for size in SIZES:
        data = chance.randbytes(size)
        for start in (0, 1, 0x80000000, 0xFFFFFFFF, chance.getrandbits(32)):
            assert own.pcc_zlib_crc32_update(start, data, size) == binascii.crc32(data, start)


@native
def test_encode(own):
    chance = random.Random(2)
    high = bytes(range(192, 256))
    for size in SIZES:
        data = chance.randbytes(size)
        assert encode(own, data) == binascii.b2a_base64(data, newline=False)
        assert encode(own, data, padded=0) == binascii.b2a_base64(data, newline=False, padded=False)
        assert encode(own, data, high) == binascii.b2a_base64(data, newline=False, alphabet=high)


@native
def test_decode_in_parts(own):
    chance = random.Random(3)
    for size in SIZES:
        data = chance.randbytes(size)
        for text in (binascii.b2a_base64(data, newline=False), binascii.b2a_base64(data, wrapcol=8)):
            for _ in range(4):
                stops = sorted(chance.randrange(len(text) + 1) for _ in range(3))
                assert decode(own, text, PADDED | PAD_IGNORED, stops) == (0, data)


@native
@pytest.mark.parametrize("text,rules,failure,output", [
    (b"=AAA", PADDED | STRICT, 1, b""),
    (b"AAAA=", PADDED | STRICT, 2, b"\0\0\0"),
    (b"AAA==", PADDED | STRICT, 2, b"\0\0"),
    (b"AAA=", STRICT, 3, b"\0\0"),
    (b"AA!A", PADDED | STRICT, 4, b"\0"),
    (b"AA!A", PADDED | PAD_IGNORED, 0, b"\0\0"),
    (b"AA==A", PADDED | STRICT, 5, b"\0"),
    (b"AA=A", PADDED | STRICT, 6, b"\0"),
    (b"A=AA", PADDED | STRICT, 7, b""),
    (b"A=AAA", PADDED | PAD_IGNORED, 0, b"\0\0\0"),
])
def test_decode_failures(own, text, rules, failure, output):
    assert decode(own, text, rules) == (failure, output)
