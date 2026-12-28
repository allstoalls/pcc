"""io.StringIO and io.BytesIO behave as CPython's C implementations.

The programs cover newline translation and the newlines attribute, writes
past the end, truncate, iteration, readline limits, argument errors, the
closed-file errors and a stream built from many writes, and print the same
in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_STREAMS = r'''
import io
s=io.StringIO(newline=None); s.write('a\r'); s.write('\nb\r\nc'); print(repr(s.getvalue()), s.newlines)
s=io.StringIO('x\ry\r\nz\n', newline=''); print(list(s), s.newlines)
s=io.StringIO('x\ny', newline='\r\n'); print(repr(s.getvalue())); s.seek(0); print(s.readlines())
s=io.StringIO('x\ry\nz', newline='\r'); print(list(s), repr(s.getvalue()))
s=io.StringIO('abc'); s.seek(6); s.write('d'); print(repr(s.getvalue()), s.tell())
s=io.StringIO('abcdef'); s.seek(2); s.write('X'); print(repr(s.getvalue())); print(s.truncate(), repr(s.getvalue()), s.tell())
for bad in [lambda: io.StringIO(newline='x'), lambda: io.StringIO(newline=3), lambda: io.StringIO(3), lambda: io.StringIO().write(3), lambda: io.StringIO().seek(-1), lambda: io.StringIO().seek(1,1), lambda: io.StringIO().seek(1,2), lambda: io.StringIO().seek(0,3), lambda: io.StringIO().read('x'), lambda: io.StringIO().truncate(-1), lambda: io.StringIO().fileno()]:
    try: bad()
    except Exception as e: print(type(e).__name__, e)
c=io.StringIO(); c.close()
for m in ('read','getvalue','write','tell','readable','closed', '__next__'):
    try: print(m, getattr(c, m) if m=='closed' else getattr(c,m)('x') if m=='write' else getattr(c,m)())
    except Exception as e: print(type(e).__name__, e)
b=io.BytesIO(b'a\nb'); print(list(b), bytes(b.getbuffer()), b.read1(), b.readinto(bytearray(2)))
print(io.StringIO().encoding, io.StringIO().errors, io.StringIO().line_buffering, io.StringIO('x').newlines)
w = io.StringIO()
for i in range(200000):
    w.write("line %d\n" % i)
print(len(w.getvalue()), w.tell())
w.seek(0); n = 0
for line in w: n += 1
print(n, isinstance(w, io.TextIOBase), isinstance(io.BytesIO(), io.BufferedIOBase))
print(io.SEEK_END, io.DEFAULT_BUFFER_SIZE, io.text_encoding(None), io.open is open, issubclass(io.UnsupportedOperation, ValueError), issubclass(io.UnsupportedOperation, OSError))
try: raise io.UnsupportedOperation("x")
except ValueError as e: print("caught", e)
with io.StringIO("q\nr") as f: print(f.readline(), f.read(), f.read(), f.readline(5))
print(io.StringIO("abc\ndef").readline(2), io.StringIO("abc\ndef").readlines(2))
print(print("hi", file=(t := io.StringIO())), repr(t.getvalue()))
bb = io.BytesIO(); bb.write(b"xyz"); bb.seek(1); bb.write(memoryview(b"Q")); bb.seek(5); bb.write(bytearray(b"E")); print(bb.getvalue(), bb.tell(), bb.seek(-2, 2), bb.read(), bb.truncate(2), bb.getvalue())
'''


def _outputs(tmp_path, name, program):
    """CPython's and the self-backend program's standard output."""
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(source)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_in_memory_streams_match_cpython(tmp_path):
    expected, native = _outputs(tmp_path, "streams", _STREAMS)
    assert native == expected


_STRING_IO_LINES = r'''
import io

class Width:
    def __getattribute__(self, name):
        if name == "__index__":
            raise AssertionError("sizes use the type slot")
        return object.__getattribute__(self, name)

    def __index__(self):
        print("width")
        return 2

class Huge:
    def __index__(self):
        return 1 << 64

class NoIndex:
    def __getattr__(self, name):
        raise AssertionError("no instance lookup for sizes")

class Size(int):
    def __eq__(self, other):
        raise AssertionError("sizes use the integer payload")

class Text(str):
    def __len__(self):
        raise AssertionError("write must read the Unicode payload")

    def __str__(self):
        raise AssertionError("write must not convert its argument")

for newline in ("\n", None, "", "\r", "\r\n"):
    stream = io.StringIO(newline=newline)
    print(stream.write(Text("π\n")), stream.write("abc\n"), stream.write(""))
    print(stream.tell(), repr(stream.getvalue()))
    stream.seek(0)
    print(repr(stream.readline(Width())), repr(stream.readline(None)))
    print(repr(stream.readline()), repr(stream.readline()))
    stream.seek(1)
    print(stream.write("z"), repr(stream.getvalue()))

for source in (io.StringIO("tail"), io.BytesIO(b"tail")):
    for size in (1 << 64, -(1 << 64), "bad", NoIndex(), Huge()):
        try:
            source.read(size)
        except (TypeError, OverflowError) as error:
            print(type(error).__name__, str(error), source.tell())
        else:
            raise AssertionError("invalid read size")
    print(source.read(Width()), source.read(None))
    source.seek(0)
    print(source.readline(Size(-1)))
'''


def test_stringio_append_and_line_bounds(tmp_path):
    expected, native = _outputs(tmp_path, "stringio_lines", _STRING_IO_LINES)
    assert native == expected


_TEXT_WRAPPER = r'''
import io

for newline in (None, "", "\n", "\r", "\r\n"):
    raw = io.BytesIO(b"one\r\ntwo\rthree\nlast")
    with io.TextIOWrapper(raw, encoding="utf-8", errors=None, newline=newline) as f:
        print(f.buffer is raw, f.encoding, f.errors, f.read(1))
        print(f.seek(0), f.readline(2), f.readlines(), f.newlines)
    print(raw.closed, f.closed)
    f.close()

for data, codec in (
    (b"z" * 8191 + b"\r\nlast", "utf-8"),
    (b"z" * 8191 + b"\xf0\x9f\x8c\x8d\nlast", "utf-8"),
    (b"z\x00" * 4095 + b"\x3c\xd8\x0d\xdf\n\x00a\x00", "utf-16-le"),
):
    with io.TextIOWrapper(io.BytesIO(data), encoding=codec) as f:
        line = f.readline()
        print(len(line), repr(line[-3:]), f.tell(), repr(f.read()))

raw = io.BytesIO()
text = io.TextIOWrapper(raw, encoding="utf-8", newline="\r\n")
print(text.write("abc\n"), raw.getvalue())
text.flush()
print(raw.getvalue(), text.tell())
print(text.seek(0), text.read())
print(text.detach() is raw, raw.closed)
try:
    text.read()
except ValueError:
    print("detached")

with open("source.bin", "wb") as out:
    out.write(b"\xef\xbb\xbfsource\r\nline\n")
raw = open("source.bin", "rb")
raw.read(2)
raw.seek(0)
with io.TextIOWrapper(raw, encoding="utf-8") as stream:
    if stream.read(1) != "\ufeff":
        stream.seek(0)
    print(stream.read(4), stream.read(4096), stream.read())
print(raw.closed)
'''


def test_text_wrapper_over_binary_streams_matches_cpython(tmp_path):
    expected, native = _outputs(tmp_path, "text_wrapper", _TEXT_WRAPPER)
    assert native == expected
