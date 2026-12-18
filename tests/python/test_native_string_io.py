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
