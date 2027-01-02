"""Every source language says where a syntax error is, and that it is one."""

from __future__ import annotations

import re

import pytest

from pcc.driver.cli_core import cli_main

#: A file with a syntax error, the line of the error, and its column where the language counts one of its own.
PROGRAMS = {
    "a.c": ("#include <stdio.h>\n#include <string.h>\nint main(void) {\n  int x = 1 +;\n  return x;\n}\n", 4, 14),
    "a.cpp": ("int main() {\n  int x = 1 +;\n  return x;\n}\n", 2, 14),
    "a.py": ("def f(:\n    return 1\n", 1, 7),
    "a.go": ("package main\nfunc main() {\n\tx := (1 + )\n}\n", 3, 12),
    "a.rs": ("fn main() {\n    let x = 1 +;\n}\n", 2, 16),
    "A.java": ("class A {\n  public static void main(String[] a) {\n    int x = 1 +;\n  }\n}\n", 3, 16),
    "a.scala": ("object A {\n  def main(a: Array[String]): Unit = { val x = 1 + }\n}\n", 2, 52),
    "a.ts": ("let x: number = 1 +;\n", 1, 20),
    "a.scm": ("(define (f x)\n  (+ x 1)\n", 1, 1),
    "a.ml": ("let x = 1 + ;;\n", 1, 13),
    "a.pl": ("main :- write(1 + ), nl.\n", 1, 19),
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_a_syntax_error_has_its_file_line_and_column(tmp_path, capsys, name):
    text, line, column = PROGRAMS[name]
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    assert cli_main([str(source), "-o", str(tmp_path / "program")]) == 1
    error = capsys.readouterr().err
    place = rf"(?:{re.escape(str(tmp_path))}/)?{re.escape(name)}:{line}:{column}: "
    assert re.search(r"(?m)^Error: " + place, error), error
    assert len(re.findall(place, error)) == 1, error
    assert "is not implemented" not in error and "unsupported" not in error.replace("cpp.unsupported.syntax", ""), error


@pytest.mark.parametrize("name", PROGRAMS)
def test_a_missing_file_is_named_the_same_way(tmp_path, capsys, name):
    missing = str(tmp_path / name)
    assert cli_main([missing, "-o", str(tmp_path / "program")]) == 1
    assert capsys.readouterr().err.strip() == "Error: input file not found: " + missing
