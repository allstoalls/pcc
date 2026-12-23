"""Run a program under CPython and as a native pcc executable."""

from __future__ import annotations

import difflib
import os
import subprocess
import sys


def run_both(directory, archive, main, **modules):
    """Assert that ``main`` prints the same under both.

    ``modules`` are the texts of the modules it imports, by name; the compiler
    finds them, and those of the standard library, through its imports.
    """
    from pcc.frontends.python.pipeline import compile_python

    source = directory / "main.py"
    source.write_text(main, encoding="utf-8")
    for name, text in modules.items():
        (directory / (name + ".py")).write_text(text, encoding="utf-8")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True,
                              timeout=60, env=environment)
    assert (expected.returncode, expected.stderr) == (0, "")
    native = directory / "native"
    compile_python(str(source), str(native), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(archive))
    actual = subprocess.run([str(native)], capture_output=True, text=True, timeout=60, env=environment)
    if (actual.returncode, actual.stdout, actual.stderr) != (0, expected.stdout, ""):
        lines = difflib.unified_diff(expected.stdout.splitlines(), actual.stdout.splitlines(),
                                     "CPython", "pcc", lineterm="")
        raise AssertionError("\n".join(["return code " + str(actual.returncode), *lines, actual.stderr[-4000:]]))
