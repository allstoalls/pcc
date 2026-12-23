"""sys.path is one list for every module of a native program.

The modules of a program read the same list, see what another module puts
into it and see a list that another module assigns to the name.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

_READER = '''
import sys


def current():
    return sys.path


def assign(value):
    sys.path = value
'''

_PROGRAM = '''
import gc
import sys

import path_reader

first = sys.path
print(first is sys.path, first is path_reader.current(), type(first).__name__, isinstance(first[0], str))
start = len(first)
sys.path[:0] = ["front", "second"]
sys.path.append("back")
gc.collect()
print(len(path_reader.current()) - start, path_reader.current()[:2], path_reader.current()[-1])
del sys.path[0]
print(path_reader.current()[0], len(first) - start)
sys.path = ["assigned"]
gc.collect()
print(sys.path, path_reader.current(), first is sys.path, len(first) - start)
path_reader.assign(first)
print(sys.path is first, sys.path[-1])
'''


@pytest.mark.integration
def test_every_module_reads_and_changes_one_sys_path(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / "path_reader.py").write_text(_READER, encoding="utf-8")
    source = tmp_path / "main.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-B", str(source)], capture_output=True, text=True, timeout=60, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    assert expected.stdout.splitlines() == [
        "True True list True",
        "3 ['front', 'second'] back",
        "second 2",
        "['assigned'] ['assigned'] False 2",
        "True back",
    ]
    binary = tmp_path / "main.out"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert (native.returncode, native.stderr) == (0, "")
    assert native.stdout == expected.stdout
