"""importlib loads a Python source file into a module at run time.

spec_from_file_location, module_from_spec and SourceFileLoader.exec_module
run the file through pcc's eval interpreter: its encoding declaration, its
imports, a SyntaxError with the file's name and line, and an exception raised
by the source all behave as in CPython. NumPy's code generators load
conv_template.py this way.
"""
from __future__ import annotations

import os
import subprocess
import sys

_LOADER = r'''
import importlib.util, os, sys, tempfile
d = tempfile.mkdtemp()
p = os.path.join(d, "helper_mod.py")
with open(p, "w") as f:
    f.write("# coding: latin-1\nimport os\nX = 3\ndef twice(v):\n    return [v, v] + list('12')\nclass K:\n    def m(self):\n        return os.sep + __name__\n")
spec = importlib.util.spec_from_file_location("helper_mod", p)
print(spec.name, spec.origin == p, type(spec.loader).__name__, spec.parent, spec.has_location)
mod = importlib.util.module_from_spec(spec)
print(type(mod).__name__, mod.__name__, mod.__file__ == p, mod.__spec__ is spec, mod.__loader__ is spec.loader, repr(mod.__package__))
spec.loader.exec_module(mod)
print(mod.X, mod.twice(4), mod.K().m(), "helper_mod" in sys.modules)
with open(p, "w") as f:
    f.write("x = (\n")
try:
    spec.loader.exec_module(mod)
except SyntaxError as e:
    print(type(e).__name__, e.filename == p, e.lineno)
with open(p, "w") as f:
    f.write("raise ValueError('inside')\n")
try:
    spec.loader.exec_module(mod)
except ValueError as e:
    print("ValueError", e)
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


def test_source_file_loader_runs_a_module(tmp_path):
    expected, native = _outputs(tmp_path, "loader", _LOADER)
    assert native == expected
