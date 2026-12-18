"""os.isatty, os.get_terminal_size and shutil.get_terminal_size.

argparse sizes its help to the terminal through shutil.get_terminal_size,
which reads COLUMNS and LINES first and asks the terminal on standard output
otherwise. Run with pipes, standard output is no terminal: the query raises
OSError and the fallback size answers. The program prints the same in CPython
and compiled with pcc's self backend, under each environment.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAM = '''\
import os, shutil
print(os.isatty(0), os.isatty(1), os.isatty(2), os.isatty(99))
try:
    os.get_terminal_size(1)
except OSError as e:
    print(type(e).__name__, e.errno)
print(shutil.get_terminal_size(), shutil.get_terminal_size((10, 5)))
t = os.terminal_size((3, 4))
print(t, t.columns, t.lines, t == (3, 4), len(t), isinstance(t, tuple))
try:
    os.terminal_size((1,))
except TypeError as e:
    print(e)
'''


@pytest.mark.parametrize("environment", (
    {}, {"COLUMNS": "100", "LINES": "33"}, {"COLUMNS": "x", "LINES": "0"}, {"COLUMNS": "7"},
))
def test_terminal_size_matches_cpython(tmp_path, environment):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "terminal.py"
    binary = tmp_path / "terminal.out"
    source.write_text(_PROGRAM, encoding="utf-8")
    base = {key: value for key, value in os.environ.items() if key not in ("COLUMNS", "LINES")}
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
        stdin=subprocess.DEVNULL, env={**base, **environment},
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        stdin=subprocess.DEVNULL, env={**base, **environment, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout == expected.stdout


def test_freestanding_modules_may_ask_the_terminal_size():
    # A freestanding module that imports the intrinsic may call what it
    # calls on Darwin: ioctl, and __error for its errno.
    from pcc.frontends.python.pipeline_freestanding import (
        freestanding_allowed_external_symbols,
    )

    allowed = freestanding_allowed_external_symbols(
        "from pcc.unsafe import terminal_window_size\n"
    )
    assert {"ioctl", "__error"} <= allowed
