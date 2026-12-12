"""Methods called on a ``vars(obj)`` or ``open(...)`` result run natively.

``vars(obj)`` lowers to ``py_obj_vars`` (a native dict, ``obj.__dict__`` for
an instance) and an unshadowed ``open(path[, mode], encoding=...)`` to a
native file object (``native_files._emit_native_open_call``). Their results
were still classed as CPython objects (``cpy_return_analysis``), so a method
called on them -- ``vars(obj).update(...)``, ``open(path).read()`` -- took the
CPython attribute route, and strict no-libpython replaced the whole function
with a NotImplementedError stub. Library Reference, Built-in Functions
(``vars``, ``open``) and Mapping Types (``dict.update``, ``dict.pop``).
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


SOURCE = r'''class Box:
    def __init__(self):
        self.size = 1


def vars_chains() -> None:
    b = Box()
    vars(b).update(size=9, extra=10)
    print(b.size, b.extra, sorted(vars(b).items()))
    vars(b).pop("extra")
    print(hasattr(b, "extra"), list(vars(b).keys()))


def open_chains() -> None:
    with open("chain.txt", "w") as out:
        out.write("first line\nsecond line\n")
    print(open("chain.txt").read().strip().split("\n"))
    print(open("chain.txt", "r", encoding="utf-8").readline().upper())
    print(len(open("chain.txt").readlines()))


vars_chains()
open_chains()
'''

EXPECTED = '''9 10 [('extra', 10), ('size', 9)]
False ['size']
['first line', 'second line']
FIRST LINE

2
'''


def test_reference_output_matches_cpython(tmp_path):
    source = tmp_path / "native_builtin_result_chains.py"
    source.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_native_builtin_result_chains_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "native_builtin_result_chains.py"
    binary = tmp_path / "native_builtin_result_chains"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
