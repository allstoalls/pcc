"""The runtime's own zlib (freestanding_inflate, freestanding_deflate) against the host's.

zlib.py uses it where the system has no library, as on Windows and in
WebAssembly. The functions have C signatures, so the test calls them directly.
"""

from __future__ import annotations

import ctypes
import platform
import random
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline

RUNTIME = Path(__file__).absolute().parents[2] / "pcc" / "runtime" / "py"
TARGET = "arm64-apple-darwin"
pytestmark = pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64"
                                  else "requires a native Darwin arm64 library")
WINDOWS = (15, -15, 31, 9, -9)
CONTAINERS = (15, -15, 31)


class Stream(ctypes.Structure):
    _fields_ = [("next_in", ctypes.c_void_p), ("avail_in", ctypes.c_uint32), ("total_in", ctypes.c_uint64),
                ("next_out", ctypes.c_void_p), ("avail_out", ctypes.c_uint32), ("total_out", ctypes.c_uint64),
                ("msg", ctypes.c_char_p), ("state", ctypes.c_void_p), ("rest", ctypes.c_uint64 * 6)]


@pytest.fixture(scope="module")
def own(tmp_path_factory):
    from pcc.backend.owned_object_emit import emit_owned_object

    folder = tmp_path_factory.mktemp("zlib")
    objects = []
    for name in ("freestanding_inflate", "freestanding_deflate", "freestanding_crc32"):
        text = folder / f"{name}.ll"
        pipeline.compile_python(str(RUNTIME / f"{name}.py"), str(text), emit_llvm_only=True, python_library=True,
                                target_triple=TARGET)
        objects.append(folder / f"{name}.o")
        objects[-1].write_bytes(emit_owned_object(text.read_text("utf-8"), TARGET))
    path = folder / "own_zlib.dylib"
    subprocess.run(["cc", "-dynamiclib", "-o", path, *objects], check=True)
    library = ctypes.CDLL(str(path))
    stream = ctypes.POINTER(Stream)
    signatures = {
        "inflate_init": (stream, ctypes.c_int, ctypes.c_void_p, ctypes.c_int),
        "deflate_init": (stream, *[ctypes.c_int] * 5, ctypes.c_void_p, ctypes.c_int),
    }
    for half in ("inflate", "deflate"):
        signatures |= {half: (stream, ctypes.c_int), f"{half}_end": (stream,), f"{half}_copy": (stream, stream),
                       f"{half}_set_dictionary": (stream, ctypes.c_char_p, ctypes.c_int)}
    for check in ("crc32", "adler32"):
        signatures |= {check: (ctypes.c_uint64, ctypes.c_char_p, ctypes.c_uint32),
                       f"{check}_combine": (ctypes.c_uint64, ctypes.c_uint64, ctypes.c_int64)}
    for name, arguments in signatures.items():
        function = getattr(library, "pcc_zlib_" + name)
        function.argtypes = arguments
        function.restype = ctypes.c_uint64 if "32" in name else ctypes.c_int
    return library


def pump(function, stream, data, flush, room):
    """Feed ``data`` with ``flush``, ``room`` bytes of output at a time."""
    held = ctypes.create_string_buffer(data, len(data) or 1)
    stream.next_in, stream.avail_in = ctypes.addressof(held), len(data)
    output = ctypes.create_string_buffer(room)
    parts = []
    while True:
        stream.next_out, stream.avail_out = ctypes.addressof(output), room
        result = function(ctypes.byref(stream), flush)
        parts.append(output.raw[:room - stream.avail_out])
        if result not in (0, zlib_buffer_error) or stream.avail_out:
            return result, b"".join(parts)


zlib_buffer_error = -5


def parts_of(data, size):
    return [data[start:start + size] for start in range(0, len(data), size)]


def compress(own, data, level=6, wbits=15, strategy=0, zdict=None, flushes=(0,), step=1 << 20, room=70000):
    stream = Stream()
    assert own.pcc_zlib_deflate_init(ctypes.byref(stream), level, 8, wbits, 8, strategy, None, 112) == 0
    if zdict is not None:
        assert own.pcc_zlib_deflate_set_dictionary(ctypes.byref(stream), zdict, len(zdict)) == 0
    output = b""
    for number, part in enumerate(parts_of(data, step)):
        result, written = pump(own.pcc_zlib_deflate, stream, part, flushes[number % len(flushes)], room)
        assert result in (0, zlib_buffer_error)
        output += written
    result, written = pump(own.pcc_zlib_deflate, stream, b"", zlib.Z_FINISH, room)
    assert result == 1
    assert own.pcc_zlib_deflate_end(ctypes.byref(stream)) == 0
    return output + written


def decompress(own, data, wbits=15, zdict=None, step=1 << 20, room=70000):
    """The result, the output, the size of the unused input and the message."""
    stream = Stream()
    assert own.pcc_zlib_inflate_init(ctypes.byref(stream), wbits, None, 112) == 0
    if zdict is not None and wbits < 0:
        assert own.pcc_zlib_inflate_set_dictionary(ctypes.byref(stream), zdict, len(zdict)) == 0
    output = b""
    result = 0
    for part in parts_of(data, step):
        result, written = pump(own.pcc_zlib_inflate, stream, part, 0, room)
        output += written
        if result == 2 and zdict is not None:
            result = own.pcc_zlib_inflate_set_dictionary(ctypes.byref(stream), zdict, len(zdict))
            if result != 0:
                break
            result, written = pump(own.pcc_zlib_inflate, stream, part[len(part) - stream.avail_in:], 0, room)
            output += written
        if result not in (0, zlib_buffer_error):
            break
    unused, message = len(data) - stream.total_in, (stream.msg or b"").decode()
    assert own.pcc_zlib_inflate_end(ctypes.byref(stream)) == 0
    return result, output, unused, message


def samples():
    chance = random.Random(5)
    text = b"".join((RUNTIME / name).read_bytes() for name in ("freestanding_inflate.py", "freestanding_deflate.py"))
    # Frequencies that would need codes of more than 15 bits.
    first, second, steep = 1, 1, bytearray()
    for symbol in range(22):
        steep += bytes([symbol]) * first
        first, second = second, first + second
    chance.shuffle(steep)
    return {"empty": b"", "one": b"a", "three": b"abc", "zeros": bytes(200000), "text": text, "steep": bytes(steep),
            "noise": chance.randbytes(140000), "far": chance.randbytes(32768) * 3, "block": b"x" * 65535,
            "over a block": b"y" * 65536}


@pytest.mark.parametrize("name", samples())
def test_each_library_reads_what_the_other_writes(own, name):
    data = samples()[name]
    for level in (0, 1, 4, 6, 9):
        for wbits in WINDOWS:
            assert zlib.decompress(compress(own, data, level, wbits), wbits) == data
            assert decompress(own, zlib.compress(data, level, wbits), wbits)[:3] == (1, data, 0)
    for strategy in range(5):
        assert zlib.decompress(compress(own, data, strategy=strategy)) == data
    assert len(compress(own, data)) <= len(zlib.compress(data)) * 1.05 + 70


@pytest.mark.parametrize("wbits", CONTAINERS)
def test_a_stream_may_stop_after_any_byte(own, wbits):
    data = samples()["text"][:20000] + samples()["noise"][:2000] + bytes(4000)
    for step, room in ((1, 70000), (7, 1), (1000, 3), (333, 100)):
        assert zlib.decompress(compress(own, data, wbits=wbits, step=step, room=room), wbits) == data
        assert decompress(own, zlib.compress(data, wbits=wbits), wbits, step=step, room=room)[:2] == (1, data)
    for flushes in ((1,), (2,), (3,), (5,), (0, 2, 1, 3, 5)):
        assert zlib.decompress(compress(own, data, wbits=wbits, flushes=flushes, step=2500), wbits) == data


def test_a_flush_makes_the_input_readable_once_and_a_copy_goes_on_alike(own):
    data = samples()["text"][:4000]
    stream, copy = Stream(), Stream()
    assert own.pcc_zlib_deflate_init(ctypes.byref(stream), 6, 8, 15, 8, 0, None, 112) == 0
    reader = zlib.decompressobj()
    for flush in (zlib.Z_SYNC_FLUSH, zlib.Z_FULL_FLUSH, zlib.Z_PARTIAL_FLUSH):
        assert reader.decompress(pump(own.pcc_zlib_deflate, stream, data, flush, 70000)[1]) == data
        assert pump(own.pcc_zlib_deflate, stream, b"", flush, 70000) == (zlib_buffer_error, b"")
    assert own.pcc_zlib_deflate_copy(ctypes.byref(copy), ctypes.byref(stream)) == 0
    ends = [pump(own.pcc_zlib_deflate, one, b"end", zlib.Z_FINISH, 70000) for one in (stream, copy)]
    assert ends[0] == ends[1] and reader.decompress(ends[0][1]) == b"end" and reader.eof
    assert [own.pcc_zlib_deflate_end(ctypes.byref(one)) for one in (stream, copy)] == [0, 0]


@pytest.mark.parametrize("wbits", (15, -15))
def test_dictionaries(own, wbits):
    text = samples()["text"]
    zdict, data = text[1000:9000], text[500:20000]
    ours = compress(own, data, wbits=wbits, zdict=zdict)
    assert len(ours) < len(compress(own, data, wbits=wbits))
    assert zlib.decompressobj(wbits, zdict).decompress(ours) == data
    writer = zlib.compressobj(wbits=wbits, zdict=zdict)
    theirs = writer.compress(data) + writer.flush()
    assert decompress(own, theirs, wbits, zdict)[:2] == (1, data)
    if wbits > 0:
        assert decompress(own, theirs, wbits, b"another")[0] == -3


def test_gzip_headers_with_every_field(own):
    data = samples()["text"][:9000]
    head = b"\x1f\x8b\x08\x1f" + bytes(6) + b"\x03\x00abc" + b"name\0" + b"comment\0"
    full = (head + (zlib.crc32(head) & 65535).to_bytes(2, "little") + zlib.compress(data, wbits=-15)
            + zlib.crc32(data).to_bytes(4, "little") + len(data).to_bytes(4, "little"))
    for step in (1, 1 << 20):
        assert decompress(own, full + b"behind", 31, step=step)[:3] == (1, data, 6)
        assert decompress(own, full, 47, step=step)[:2] == (1, data)
        assert decompress(own, zlib.compress(data), 47, step=step)[:2] == (1, data)
    wrong = full[:25] + bytes([full[25] ^ 1]) + full[26:]
    assert decompress(own, wrong, 31)[::3] == (-3, "header crc mismatch")


@pytest.mark.parametrize("wbits", CONTAINERS)
def test_damaged_streams_end_as_in_zlib(own, wbits):
    chance = random.Random(wbits)
    good = zlib.compress(samples()["text"][:5000] + bytes(200) + b"abc" * 40, wbits=wbits)
    trials = [good[:size] for size in range(1, 60)] + [chance.randbytes(60) for _ in range(300)]
    for _ in range(700):
        bad = bytearray(good)
        bad[chance.randrange(min(len(bad), chance.choice((4, 40, 100000))))] ^= 1 << chance.randrange(8)
        trials.append(bytes(bad))
    refused = 0
    for trial in trials:
        reader = zlib.decompressobj(wbits)
        result, output, _, message = decompress(own, trial, wbits)
        try:
            expected = reader.decompress(trial)
        except zlib.error as error:
            refused += 1
            if "Error 2" in str(error):
                assert result == 2
                continue
            assert result == -3
            # Apple's zlib has one text for the two kinds of code.
            for kind in ("literal/length", "distance"):
                message = message.replace(f"invalid {kind} code", "invalid code")
            text = str(error)
            for kind in ("literal/length/distance", "literal/length", "distance"):
                text = text.replace(f"invalid {kind} code", "invalid code")
            assert text == "Error -3 while decompressing data: " + message
        else:
            assert (result == 1, output) == (reader.eof, expected)
    assert refused > 200


def test_checksums_and_their_combination(own):
    chance = random.Random(9)
    for _ in range(60):
        first, second = chance.randbytes(chance.randrange(7000)), chance.randbytes(chance.randrange(7000))
        for name, start in (("crc32", 0), ("adler32", 1)):
            reference = getattr(zlib, name)
            assert getattr(own, "pcc_zlib_" + name)(start, first, len(first)) == reference(first)
            assert getattr(own, f"pcc_zlib_{name}_combine")(
                reference(first), reference(second), len(second)) == reference(first + second)


def lent(own, half, data, wbits, chunk, room, dictionary=None, damage=False):
    """Feed a half through the functions that borrow a buffer for one call. Gives the last result and what is there."""
    number = ctypes.c_int64

    def call(name, *arguments):
        function = getattr(own, "pcc_zlib_" + name)
        function.restype = number
        return function(*(number(item) if isinstance(item, int) else item for item in arguments))
    stream, out, at, parts, result = ctypes.create_string_buffer(112), ctypes.create_string_buffer(room), 0, [], 0
    assert call(half + "_open", stream, wbits, *((6, 8, 0) if half == "deflate" else ())) == 0
    if dictionary and half == "deflate":
        assert call(half + "_dictionary", stream, dictionary, len(dictionary)) == 0
    while result == 0 or result == 2:
        if result == 2 and (dictionary is None or call(half + "_dictionary", stream, dictionary, len(dictionary)) != 0):
            break
        part = data[at:at + chunk]
        result = call(half + "_step", stream, part, len(part), out, room, 4 if at + chunk >= len(data) else 0)
        assert stream.raw[0:8] == stream.raw[24:32] == bytes(8)  # It keeps no address.
        left, free = call("left", stream, 0), call("left", stream, 1)
        at += len(part) - left
        parts.append(out.raw[:room - free])
        if result == -5 and (len(part) - left or free < room) and (free == 0 or at < len(data)):
            result = 0
    size = call("message", stream, out, room)
    words = out.raw[:size]
    call(half + "_close", stream)
    assert stream.raw[56:64] == bytes(8)
    return result, b"".join(parts), at, words


@pytest.mark.parametrize("wbits", CONTAINERS)
def test_steps_with_borrowed_buffers(own, wbits):
    chance = random.Random(wbits)
    data = b"".join(bytes([chance.randrange(60, 80)]) * chance.randrange(1, 9) for _ in range(9000))
    for chunk, room in ((100, 64), (70000, 300000), (5000, 1000)):
        result, packed, _, _ = lent(own, "deflate", data, wbits, chunk, room)
        assert result == 1 and zlib.decompress(packed, wbits) == data
        assert lent(own, "inflate", packed + b"more", wbits, chunk, room)[:3] == (1, data, len(packed))
    if wbits == 15:
        words = b"abcdef"
        packed = lent(own, "deflate", words * 3, wbits, 99, 99, words)[1]
        assert lent(own, "inflate", packed, wbits, 99, 99, words)[:2] == (1, words * 3)
        assert lent(own, "inflate", packed, wbits, 99, 99)[0] == 2
        assert lent(own, "inflate", b"abc", wbits, 99, 99)[::3] == (-3, b"incorrect header check")
