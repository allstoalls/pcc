"""``struct`` accepts the same buffers and formats as CPython.

``unpack`` once took only exact ``bytes``. Other entry points converted their
argument with ``bytes(value)``, which turns an integer into zero bytes and a
list of integers into their byte values, so a wrong argument gave a wrong
answer instead of ``TypeError``. The program below prints every result and every
error; the compiled run must print what CPython prints.
"""

from __future__ import annotations

import subprocess
import sys

PROGRAM = '''
import struct


def show(label, call):
    try:
        print(label, call())
    except Exception as error:
        print(label, type(error).__name__, str(error))


data = struct.pack("<Ihb", 70000, -2, 5)
floats = struct.pack("<2f", 0.5, -1.25)
quads = struct.pack("<2Q", 1, 2 ** 64 - 1)
makers = [
    ("bytes", lambda raw: raw),
    ("bytearray", lambda raw: bytearray(raw)),
    ("memoryview", lambda raw: memoryview(raw)),
]
for name, make in makers:
    record = struct.Struct("<Ihb")
    show(name + " unpack", lambda: struct.unpack("<Ihb", make(data)))
    show(name + " floats", lambda: struct.unpack("<2f", make(floats)))
    show(name + " quads", lambda: struct.unpack("<2Q", make(quads)))
    show(name + " text", lambda: struct.unpack("<2s1s", make(b"xyz")))
    show(name + " method", lambda: record.unpack(make(data)))
    show(name + " from", lambda: struct.unpack_from("<hb", make(data), 4))
    show(name + " from one", lambda: struct.unpack_from(">H", make(data), -2))
    show(name + " iter", lambda: list(struct.iter_unpack("<f", make(floats))))
    show(name + " iter quads", lambda: list(struct.iter_unpack("<2Q", make(quads))))
    show(name + " short", lambda: struct.unpack("<Q", make(b"abc")))
    show(name + " from short", lambda: struct.unpack_from("<H", make(b"a")))
    show(name + " from quads short", lambda: struct.unpack_from("<2Q", make(data)))
    show(name + " from plan short", lambda: struct.unpack_from("<hb", make(data), 6))
    show(name + " from past end", lambda: struct.unpack_from("<H", make(b"abc"), 7))
    show(name + " from before start", lambda: struct.unpack_from("<H", make(b"abc"), -9))
    show(name + " iter short", lambda: struct.iter_unpack("<H", make(b"abc")))

show("slice", lambda: struct.unpack("<H", memoryview(data)[4:6]))
show("iter zero", lambda: struct.iter_unpack("", b"abc"))
for value in ("ab", 2, None, [1, 2], 1.5):
    kind = type(value).__name__
    show(kind + " unpack", lambda: struct.unpack("<H", value))
    show(kind + " method", lambda: struct.Struct("<H").unpack(value))
    show(kind + " from", lambda: struct.unpack_from("<H", value))
    show(kind + " from plan", lambda: struct.unpack_from("<Hb", value))
    show(kind + " iter", lambda: struct.iter_unpack("<H", value))
    show(kind + " into", lambda: struct.pack_into("<H", value, 0, 1))

show("format bytes", lambda: struct.unpack(b"<H", bytearray(b"\\x01\\x02")))
show("format size", lambda: struct.calcsize(b"<IH"))
show("format pack", lambda: struct.pack(b"<H", 513))
show("format kept", lambda: struct.Struct(b"<H").format)
show("format int", lambda: struct.unpack(3, b"abc"))
show("format text", lambda: struct.Struct("<\\u00e9"))
show("format raw", lambda: struct.Struct(b"<\\xff"))

live = bytearray(b"\\x01\\x02")
values = struct.iter_unpack("<B", memoryview(live))
print(next(values))
live[1] = 9
print(next(values))

target = bytearray(6)
struct.pack_into("<H", target, 1, 513)
struct.pack_into("<H", target, 4, 1027)
struct.Struct("<B").pack_into(target, -6, 7)
print(bytes(target))
show("into bytes", lambda: struct.pack_into("<H", bytes(4), 0, 1))
show("into view", lambda: struct.pack_into("<H", memoryview(bytes(4)), 0, 1))
show("into method", lambda: struct.Struct("<H").pack_into(bytes(4), 0, 1))
show("into short", lambda: struct.pack_into("<H", target, 5, 1))
show("into before start", lambda: struct.pack_into("<H", target, -7, 1))
print(bytes(target))
'''


def test_compiled_struct_buffer_arguments_match_cpython(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "struct_buffers.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr

    output = tmp_path / "struct_buffers"
    compile_python(str(source), str(output), backend="self",
                   runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == expected.stdout.splitlines()
