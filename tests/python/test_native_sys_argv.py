"""sys.argv is one list for every module of a native program.

A program reads its arguments, changes the list in place and assigns another
one; its other modules, argparse among them, read what it left there.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

_READER = '''
import sys


def current():
    return sys.argv
'''

_PROGRAM = '''
import argparse
import gc
import sys

import argv_reader

first = sys.argv
print(first is sys.argv, first is argv_reader.current(), first[1:])
sys.argv.append("last")
del sys.argv[1]
gc.collect()
print(argv_reader.current()[1:])


def parsed():
    parser = argparse.ArgumentParser(prog="p")
    parser.add_argument("names", nargs="*")
    parser.add_argument("--level", type=int, default=0)
    return parser.parse_args()


print(parsed().names)
sys.argv = ["other", "--level", "3", "x"]
gc.collect()
print(argv_reader.current(), first is sys.argv, parsed().names, parsed().level)
old, sys.argv = sys.argv, first
print(sys.argv is first, len(old))
%s
'''

_THROUGH_THE_MODULE = '''
print(getattr(sys, "argv") is first, vars(sys)["argv"] is first, sys.orig_argv[-1])
sys.argv = ["again"]
print(getattr(sys, "argv"), vars(sys)["argv"])
'''


_UNPACKING = '''
import io
import sys

kept = sys.path, sys.stdout
others = ["z"]
old, sys.path = sys.path, others
print(old is kept[0], sys.path is others)
sys.path, other = kept[0], 1
print(sys.path is kept[0])
for sys.argv in (["a"], ["b"]):
    print(sys.argv)
text = io.StringIO()
stream, sys.stdout = sys.stdout, text
print("into the text")
sys.stdout, stream = stream, None
print(repr(text.getvalue()), sys.stdout is kept[1])


def exchange(new):
    before, sys.argv = sys.argv, new
    [sys.stderr, _] = [sys.stderr, None]
    return before


print(exchange(["c"]), sys.argv)
'''


@pytest.mark.integration
def test_unpacking_stores_what_the_runtime_keeps_for_sys(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "main.py"
    source.write_text(_UNPACKING, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr[-2000:]
    binary = tmp_path / "main.out"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")


@pytest.mark.integration
@pytest.mark.parametrize("tail", ["", _THROUGH_THE_MODULE], ids=["names", "module"])
def test_every_module_reads_and_changes_one_sys_argv(tmp_path, tail):
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / "argv_reader.py").write_text(_READER, encoding="utf-8")
    source = tmp_path / "main.py"
    source.write_text(_PROGRAM % tail, encoding="utf-8")
    arguments = ["one", "", "caf\xe9"]
    expected = subprocess.run(
        [sys.executable, "-B", str(source), *arguments], capture_output=True, text=True, timeout=60, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    assert expected.stdout.splitlines()[:3] == [
        "True True ['one', '', 'caf\xe9']", "['', 'caf\xe9', 'last']", "['', 'caf\xe9', 'last']"]
    binary = tmp_path / "main.out"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary), *arguments], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert (native.returncode, native.stderr) == (0, "")
    assert native.stdout == expected.stdout
