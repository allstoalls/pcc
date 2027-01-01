"""The reader of a function's annotations can be in another module of the program."""

import os
import subprocess
import sys

import pytest

from pcc.frontends.python import program_annotations
from pcc.frontends.python.pipeline_import_scan import _iter_source_import_specs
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


_ENUM_READER = '''\
def kinds(function):
    return [(name, [base.__name__ for base in kind.__mro__]) for name, kind in function.__annotations__.items()]
'''
_ENUM_PROGRAM = '''\
from enum import Enum

import enum_reader


class Colour(Enum):
    RED = 1
    GREEN = 2


def paint(colour: Colour, times: int) -> int:
    return colour.value * times


print(enum_reader.kinds(paint))
print(paint(Colour.GREEN, 3), Colour(1), sorted(Colour.__members__), Colour.RED.name)
'''


_ENUM_CHECKER = '''
import enum


def kinds(value):
    owner = type(value)
    return (isinstance(value, enum.Enum), issubclass(owner, enum.IntEnum), type(owner) is enum.EnumType,
            [member.name for member in owner], value.value)
'''
_LITERAL_ENUMS = '''
from enum import Enum, IntEnum, auto

import enum_checker


class Colour(Enum):
    RED = 1
    GREEN = 2


class Level(IntEnum):
    LOW = auto()
    HIGH = auto()


class Word(str, Enum):
    YES = "yes"


for value in (Colour.RED, Level.HIGH, Word.YES, 3):
    try:
        print(enum_checker.kinds(value))
    except TypeError as error:
        print(type(error).__name__)
print(Colour(2), Level.HIGH > Level.LOW, Word("yes") is Word.YES)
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
    assert decide([str(reads), "/x/pcc/stdlib/pydoc.py"], ["reads", "pydoc"])


def test_the_enums_of_such_a_program_stay_enums():
    source = "from enum import Enum\nclass Colour(Enum):\n    RED = 1\n"

    assert "enum" not in _iter_source_import_specs(source, top_level_only=True)
    outer = program_annotations.set_program_reads_annotations(True)
    try:
        assert "enum" in _iter_source_import_specs(source, top_level_only=True)
    finally:
        program_annotations.set_program_reads_annotations(outer)
    assert "enum" not in _iter_source_import_specs(source, top_level_only=True)


def test_enums_are_classes_where_the_enum_module_is_there():
    source = "from enum import Enum\nclass Colour(Enum):\n    RED = 1\n"

    def imports_enum(name, path):
        return any(getattr(statement, "module", "") == "enum" for statement in parse_and_lift(source, path, name).body)

    assert not imports_enum("app", "/x/app.py")
    outer = program_annotations.set_program_has_enum(True)
    try:
        assert "enum" in _iter_source_import_specs(source, top_level_only=True)
        assert imports_enum("app", "/x/app.py")
        assert not imports_enum("pcc.ir.colours", "/x/pcc/ir/colours.py")
    finally:
        program_annotations.set_program_has_enum(outer)
    assert "enum" not in _iter_source_import_specs(source, top_level_only=True)
    assert not imports_enum("app", "/x/app.py")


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


@pytest.mark.parametrize("reader, reader_text, program", (
    ("reader.py", _READER, _PROGRAM),
    ("enum_reader.py", _ENUM_READER, _ENUM_PROGRAM),
    ("enum_checker.py", _ENUM_CHECKER, _LITERAL_ENUMS),
), ids=("signatures", "enums", "kinds"))
def test_annotations_reach_a_reader_in_another_module(
        tmp_path, pcc_runtime_archive, python_program_compiler, reader, reader_text, program):
    (tmp_path / reader).write_text(reader_text, encoding="utf-8")
    source = tmp_path / "program.py"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, timeout=60, cwd=tmp_path, check=True)
    binary = tmp_path / "program"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    assert "PCC_PROGRAM_READS_ANNOTATIONS" not in os.environ and "PCC_PROGRAM_HAS_ENUM" not in os.environ
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")
