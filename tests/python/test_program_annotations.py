"""The reader of a function's annotations can be in another module of the program."""

import os
import subprocess
import sys

import pytest

from pcc.frontends.python import program_annotations
from pcc.frontends.python.py_lift import parse_and_lift

pytestmark = pytest.mark.integration

_READER = '''\
import inspect


def show(function):
    return str(inspect.signature(function)) + " " + repr(function.__annotations__)
'''
_PROGRAM = '''\
from typing import Optional

import reader


def add(first: int, second: str = "x", *rest, flag: Optional[bool] = None) -> float:
    return 1.0


class Point:
    def __init__(self, across: int, down: "int" = 0):
        self.across = across

    @staticmethod
    def of(text: str | None) -> list[int]:
        return []


print(reader.show(add))
print(reader.show(Point.__init__))
print(reader.show(Point.of))
'''


def test_which_modules_belong_to_the_application():
    named = program_annotations.is_application_module
    assert named("app", "/x/app.py") and named("package.part", "/x/package/part.py")
    assert not named("pcc.frontends.python.py_parse", "/x/pcc/frontends/python/py_parse.py")
    assert not named("inspect", "/x/pcc/stdlib/inspect.py")


def test_only_a_program_with_a_reader_and_a_silent_module_changes(tmp_path):
    silent, reads = tmp_path / "silent.py", tmp_path / "reads.py"
    silent.write_text("def f(x: int): pass\n", encoding="utf-8")
    reads.write_text(_READER, encoding="utf-8")
    decide = program_annotations.a_module_reads_another
    assert decide([str(silent), str(reads)], ["silent", "reads"])
    assert decide([str(silent), "/x/pcc/stdlib/pydoc.py"], ["silent", "pydoc"])
    assert not decide([str(silent)], ["silent"])
    assert not decide([str(reads)], ["reads"])


def test_a_module_of_such_a_program_keeps_its_annotations(monkeypatch):
    def stores(name, path):
        body = parse_and_lift("def f(x: int): pass\n", path, name).body
        return len(body) > 1

    assert not stores("app", "/x/app.py")
    outer = program_annotations.set_program_reads_annotations(True)
    try:
        assert stores("app", "/x/app.py")
        assert not stores("bisect", "/x/pcc/stdlib/bisect.py")
    finally:
        program_annotations.set_program_reads_annotations(outer)
    assert not stores("app", "/x/app.py")


def test_annotations_reach_a_reader_in_another_module(tmp_path, pcc_runtime_archive, python_program_compiler):
    (tmp_path / "reader.py").write_text(_READER, encoding="utf-8")
    source = tmp_path / "program.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, timeout=60, cwd=tmp_path, check=True)
    binary = tmp_path / "program"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    assert "PCC_PROGRAM_READS_ANNOTATIONS" not in os.environ
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")
