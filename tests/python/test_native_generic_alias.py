"""Generic aliases and unions of types in native programs.

Library Reference, "Generic Alias Type" and "Union Type": subscripting
list, tuple, dict, set or type builds a ``types.GenericAlias`` with
``__origin__`` and ``__args__``; ``X | Y`` over types and None builds a
``types.UnionType`` (``typing.Union`` in 3.15), equal regardless of order,
collapsing duplicates, usable in isinstance and issubclass. A module-level
alias such as ``Path = tuple[Field | Index, ...]`` (pcc.analysis.ownership)
evaluates both. pcc/stdlib/types.py implements the two types; the runtime
builds them for builtin type subscripts and ``|`` between types, importing
the compiled ``types`` module on first use, and the dependency scan puts
that module in every program that subscripts a builtin generic type.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

PROGRAM = r'''from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    name: str


@dataclass(frozen=True)
class Index:
    value: int


Path = tuple[Field | Index, ...]
State = dict[str, set[Path]]
print(Path, State, Field | Index, int | None, None | int, (int | str) | float, int | int)
print(type(Path).__name__, Path.__origin__ is tuple, Path.__args__[1] is Ellipsis,
      list[int] == list[int], list[int] == list[str], hash(list[int]) == hash(list[int]))
print((int | str) == (str | int), type(int | str).__name__, isinstance(3, int | str),
      isinstance(3.0, int | str), issubclass(bool, int | None), list[int](["a"]))
print(repr(tuple[()]), repr(type[int]), list[int] | None)
try:
    int | 3
except TypeError as error:
    print("TypeError", error)
'''


USER_CLASS_UNION = '''class First:
    pass


class Second:
    pass


print(First | None, None | First, First | Second, type(First | None))
print(isinstance(First(), First | None), isinstance(3, First | Second), 1 | 2, {1} | {2})
'''


@pytest.mark.parametrize("program", (PROGRAM, USER_CLASS_UNION), ids=("aliases", "user_class_union"))
def test_generic_alias_program_matches_cpython(tmp_path, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "generic_alias.py"
    source.write_text(program, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    executable = tmp_path / "generic_alias"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == reference.stdout.splitlines()


def test_builtin_generic_subscript_brings_in_the_types_module():
    from pcc.frontends.python.pipeline_import_scan import _iter_source_import_specs

    assert "types" in _iter_source_import_specs("Path = tuple[int, ...]\n", top_level_only=True)
    assert "types" not in _iter_source_import_specs("value = items[0]\nx = mylist[1]\n",
                                                    top_level_only=True)


@pytest.mark.parametrize("line, needed", [
    ("x = First | None", True), ("print(int | Second)", True), ("def f(a: int | None): pass", False),
    ("def f(a: int = 1, b: int | None = None): pass", False), ("def f(a) -> int | None: pass", False),
    ("def f(a=int | None): pass", True), ("forms = {'a': int | None}", True), ("x: Alias = int | None", True),
    ("flags = O_RDWR | O_CREAT", False), ("total = left | right", False),
])
def test_a_union_of_types_brings_in_the_types_module(line, needed):
    from pcc.frontends.python.pipeline_import_scan import _iter_source_import_specs

    assert ("types" in _iter_source_import_specs(line + "\n", top_level_only=True)) is needed
