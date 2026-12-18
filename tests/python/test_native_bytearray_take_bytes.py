"""bytearray.take_bytes moves bytes out of a bytearray (Python 3.15).

``take_bytes(n)`` returns the first ``n`` bytes as bytes and removes them,
``take_bytes()`` all of them; a negative ``n`` counts from the end, an index
outside the bytearray raises IndexError and a non-integer TypeError. The
program prints the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = '''\
def t(f):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
class I:
    def __index__(self): return 2
b = bytearray(b"abcdef")
t(lambda: b.take_bytes(2)); t(lambda: b); t(lambda: b.take_bytes(-1)); t(lambda: b)
t(lambda: b.take_bytes(5)); t(lambda: b.take_bytes(-5)); t(lambda: b.take_bytes("x"))
t(lambda: b.take_bytes(1.0)); t(lambda: b.take_bytes(I())); t(lambda: b.take_bytes(None))
t(lambda: b.take_bytes(1, 2)); t(lambda: b.take_bytes(n=1)); t(lambda: b.take_bytes())
t(lambda: b"a".take_bytes()); t(lambda: bytearray.take_bytes(bytearray(b"xy")))
t(lambda: bytearray.take_bytes(b"xy"))
taken = bytearray(b"xyz")
method = taken.take_bytes
print(method(1), taken, method(), taken)
'''


def test_take_bytes_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "take_bytes.py"
    binary = tmp_path / "take_bytes.out"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout == expected.stdout
