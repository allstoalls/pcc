"""An attribute of a module that builtin dispatch provides is a call argument.

``bytes(string.ascii_lowercase, "ascii")`` (NumPy's generate_umath.py) read
the attribute through a module object that only CPython provides, and the
compile stopped at the CPython bridge. The value is the module's constant.
"""
from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = r'''
import string
UPPER_TABLE = bytes.maketrans(bytes(string.ascii_lowercase, "ascii"),
                              bytes(string.ascii_uppercase, "ascii"))
print(UPPER_TABLE[97:100], "abc".encode("ascii").translate(UPPER_TABLE))
import string
print(string.ascii_lowercase)
x = str(string.ascii_lowercase)
print(x)
import string
print(bytes(string.ascii_lowercase, "ascii"))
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


def test_string_constants_as_arguments(tmp_path):
    expected, native = _outputs(tmp_path, "string_arguments", _PROGRAM)
    assert native == expected
