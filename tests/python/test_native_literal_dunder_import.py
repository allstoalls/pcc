"""``__import__("name")`` with a literal name brings a sibling module along.

NumPy's verify_c_api_version.py imports its neighbour with
``m = __import__('genapi')`` inside a function. The literal names a module as
surely as an import statement does, so the native program contains it and the
call returns it instead of raising ModuleNotFoundError.
"""
from __future__ import annotations

import os
import subprocess
import sys

_ENTRY = '''\
def first():
    m = __import__('literal_first')
    return m.VALUE
def second():
    return __import__("literal_second", globals(), None, ()).twice(4)
print(first(), second())
'''


def test_literal_dunder_import_finds_sibling_modules(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / "literal_first.py").write_text("VALUE = 7\n", encoding="utf-8")
    (tmp_path / "literal_second.py").write_text("def twice(v):\n    return v * 2\n", encoding="utf-8")
    source = tmp_path / "literal_entry.py"
    binary = tmp_path / "literal_entry.out"
    source.write_text(_ENTRY, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-E", "-s", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout == expected.stdout == "7 8\n"
