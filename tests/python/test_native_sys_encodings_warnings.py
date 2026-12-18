"""sys's encoding queries and the default warning filters.

Compiled programs run in UTF-8 mode, as CPython 3.15 does:
sys.getfilesystemencoding() is "utf-8" and getfilesystemencodeerrors()
"surrogateescape", also through ``from sys import ...``. warnings starts with
CPython's filters of a release build: DeprecationWarning shows in __main__,
PendingDeprecationWarning, ImportWarning and ResourceWarning do not. The
program prints the same in CPython and compiled with pcc's self backend, and
shows the same warnings; pcc names no source line for them yet.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

_PROGRAM = r'''
import sys, warnings
print(sys.getfilesystemencoding(), sys.getfilesystemencodeerrors(), sys.getdefaultencoding())
def rd(p, m="r", b=-1, e=None, r=None): return open(p, m, b, e, r)
with open("op.txt", "w", encoding="utf-8") as f: f.write("héllo\nx\n")
with rd("op.txt") as f: print(f.read().splitlines())
with open("op.txt", encoding=sys.getfilesystemencoding(), errors=sys.getfilesystemencodeerrors()) as f: print(f.read().splitlines())
for e, r in (("ascii", "replace"), ("ascii", None), ("latin-1", "strict"), ("ascii", "surrogateescape"), ("nope", None)):
    try:
        with rd("op.txt", "r", -1, e, r) as f: print(ascii(f.read()))
    except Exception as x: print(type(x).__name__, x)
with rd("op.txt", "rb", 0) as f: print(f.read())
try: rd("/nope/x")
except OSError as x: print(x)
def w(): warnings.warn("pending", PendingDeprecationWarning); warnings.warn("dep", DeprecationWarning); warnings.warn("user"); warnings.warn("imp", ImportWarning)
w()
import os; os.remove("op.txt")
from sys import getfilesystemencoding as gfe
print(gfe())
'''

_WARNING = re.compile(r"(\w+Warning): (.*)$")


def _warnings(stderr):
    return [m.groups() for m in map(_WARNING.search, stderr.splitlines()) if m]


def test_sys_encodings_and_warning_filters_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "encodings.py"
    binary = tmp_path / "encodings.out"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True,
        timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout == expected.stdout
    assert _warnings(native.stderr) == _warnings(expected.stderr)
    assert _warnings(expected.stderr) == [("DeprecationWarning", "dep"), ("UserWarning", "user")]
