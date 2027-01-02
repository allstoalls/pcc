"""The runtime's conversions of 16-bit units against CPython's codecs."""

from __future__ import annotations

import codecs
import ctypes
import platform
import random
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline

RUNTIME = Path(__file__).absolute().parents[2] / "pcc" / "runtime" / "py"
TARGET = "arm64-apple-darwin"
pytestmark = pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64"
                                  else "requires a native Darwin arm64 library")
# Characters of each length, both ends of the surrogates, and plain runs.
CHARACTERS = "a\x7f\x80\u07ff\u0800\ud7ff\ue000\uffff\U00010000\U0010ffff\ud800\udbff\udc00\udfff"
# First bytes of each length, the limits of second bytes, and what is never valid.
BYTES = bytes([0x41, 0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC0, 0xC2, 0xDF, 0xE0, 0xE1, 0xED, 0xEF, 0xF0, 0xF1, 0xF4, 0xF5, 0xFF])


@pytest.fixture(scope="module")
def own(tmp_path_factory):
    from pcc.backend.owned_object_emit import emit_owned_object

    folder = tmp_path_factory.mktemp("units")
    text, program, path = folder / "units.ll", folder / "units.o", folder / "units.dylib"
    pipeline.compile_python(str(RUNTIME / "freestanding_text_units.py"), str(text), emit_llvm_only=True, python_library=True,
                            target_triple=TARGET)
    program.write_bytes(emit_owned_object(text.read_text("utf-8"), TARGET))
    subprocess.run(["cc", "-dynamiclib", "-o", path, program], check=True)
    library = ctypes.CDLL(str(path))
    for name in ("pcc_units_to_utf8", "pcc_units_of_utf8", "pcc_units_utf8_size", "pcc_utf8_unfinished", "pcc_units_to_bytes",
                 "pcc_units_of_bytes", "pcc_units_swap", "pcc_units_of_hex", "pcc_units_to_hex_bytes"):
        getattr(library, name).restype = ctypes.c_int64
    return library


def written(function, room, *arguments, size=None):
    """The bytes that a function writes; those after them must stay as they are."""
    out = ctypes.create_string_buffer(b"\xaa" * (room + 16))
    count = function(out, *(ctypes.c_int64(item) if isinstance(item, int) else item for item in arguments))
    size = count if size is None else size
    assert set(out.raw[size:-1]) == {0xAA}
    return out.raw[:size], count


def units(text):
    return text.encode("utf-16-be", "surrogatepass")


def texts():
    random.seed(7)
    for size in range(12):
        yield "x" * size
    for _ in range(3000):
        # A pair of halves is one character, as in the reference.
        found = "".join(random.choice(CHARACTERS + "abcdef" * random.randrange(6)) for _ in range(random.randrange(20)))
        yield units(found).decode("utf-16-be", "surrogatepass")


def test_units_become_utf8_with_a_mark_for_half_a_pair(own):
    for text in texts():
        data = units(text)
        expected = "".join("\ufffd" if 0xD800 <= ord(item) < 0xE000 else item for item in text).encode()
        assert written(own.pcc_units_to_utf8, len(data) * 2, data, len(data) // 2)[0] == expected
        assert own.pcc_units_utf8_size(data, ctypes.c_int64(len(data) // 2)) == len(expected)


def test_bytes_of_utf8_become_units(own):
    random.seed(8)
    for _ in range(20000):
        data = bytes(random.choice(BYTES + b"text" * random.randrange(4)) for _ in range(random.randrange(14)))
        found, count = written(own.pcc_units_of_utf8, len(data) * 2, data, len(data), size=len(units(data.decode("utf-8", "replace"))))
        assert found == units(data.decode("utf-8", "replace")) and count * 2 == len(found), data
        whole = codecs.getincrementaldecoder("utf-8")("replace")
        whole.decode(data)
        # CPython waits for the last byte of half a pair, which no byte completes.
        rest = b"" if data[-2:-1] == b"\xed" and 0xA0 <= data[-1] < 0xC0 else whole.getstate()[0]
        assert own.pcc_utf8_unfinished(data, ctypes.c_int64(len(data))) == len(rest), data


def test_latin_and_swapped_units_and_hexadecimal_digits(own):
    data = bytes(range(256))
    assert written(own.pcc_units_of_bytes, 512, data, 256, 255, size=512)[0] == units(data.decode("latin-1"))
    assert written(own.pcc_units_of_bytes, 512, data, 256, 127, size=512)[0] == units(bytes(item & 127 for item in data).decode())
    assert written(own.pcc_units_to_bytes, 256, units(data.decode("latin-1")), 256, size=256)[0] == data
    assert written(own.pcc_units_to_bytes, 2, units("\u1234\uabcd"), 2, size=2)[0] == b"\x34\xcd"
    assert written(own.pcc_units_swap, 6, units("a\u1234\ud800"), 3, size=6)[0] == "a\u1234\ud800".encode("utf-16-le", "surrogatepass")
    assert written(own.pcc_units_of_hex, 1024, data, 256, size=1024)[0] == units(data.hex())
    for text, expected in ((data.hex().upper(), data), ("abc", b"\xab"), ("12g4", b"\x12"), ("1\u0661", b""), ("/0:0", b""),
                           ("@0G0", b""), ("`0", b""), ("", b"")):
        assert written(own.pcc_units_to_hex_bytes, 256, units(text), len(text))[0] == expected
