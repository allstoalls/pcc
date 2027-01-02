"""A C program is told where it is wrong: in its own file, at its own line."""

from __future__ import annotations

import re

import pytest

from pcc.driver.cli_core import cli_main

HEADER = "#define TWICE(n) ((n) * 2)\nstatic int one(void) { return 1; }\n\n\n"


@pytest.fixture
def error_of(tmp_path, capsys):
    (tmp_path / "counted.h").write_text(HEADER, encoding="utf-8")

    def compile_error(text):
        source = tmp_path / "a.c"
        source.write_text(text, encoding="utf-8")
        assert cli_main([str(source), "-o", str(tmp_path / "program")]) == 1
        return capsys.readouterr().err.strip()

    return compile_error


def test_a_syntax_error_after_an_include_is_at_its_own_line(error_of):
    text = '#include "counted.h"\n#include <stdio.h>\n\nint main(void) {\n  int x = 1 +;\n  return x;\n}\n'
    assert error_of(text) == "Error: a.c:5:14: syntax error before ';'"


def test_a_syntax_error_in_a_header_names_the_header(error_of, tmp_path):
    (tmp_path / "broken.h").write_text("int first;\nint second third;\n", encoding="utf-8")
    message = error_of('#include "broken.h"\nint main(void) { return 0; }\n')
    assert re.fullmatch(r"Error: (.*/)?broken\.h:2:12: syntax error before 'third'", message), message


def test_a_program_that_stops_early_says_so(error_of):
    assert error_of("int main(void) {\n  return 0;\n").endswith(": syntax error at the end of the file")


def test_an_undeclared_name_has_its_place(error_of):
    message = error_of('#include "counted.h"\n\nint main(void) {\n  return TWICE(missing);\n}\n')
    assert re.fullmatch(r"Error: a\.c:4(:\d+)?: use of undeclared identifier 'missing'", message), message


def test_file_is_the_name_of_the_program(tmp_path):
    from pcc.frontends.c.evaluator.c_evaluator import _preprocess_translation_unit_source

    text = "const char *name = __FILE__;\nint line = __LINE__;\n"
    named = _preprocess_translation_unit_source(text, str(tmp_path), False, source_name="a.c")
    assert 'name = "a.c";' in named and "line = 2;" in named
