"""input() reads one line of standard input, as in CPython."""
import os
import subprocess
import sys

import pytest

PROGRAM = r'''
import builtins
import sys


def attempt(function, *args, **kwargs):
    try:
        print(repr(function(*args, **kwargs)))
    except Exception as error:
        print(type(error).__name__, error)


print(input("first? ") + "|")
attempt(input)
attempt(input, 5)
read = input
attempt(read, None)
attempt(builtins.input, "last? ")
attempt(input, "end? ")
attempt(input, 1, 2)
attempt(input, prompt="x")
print([line for line in sys.stdin])


def shadow(input):
    return input + 1


print(shadow(1))
'''

INPUT = "one\n\ntab\tand space \n\u4e09 trailing\r\nno newline"


@pytest.mark.integration
def test_input_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "read_lines.py"
    source.write_text(PROGRAM, encoding="utf-8")
    environment = dict(os.environ, PYTHONIOENCODING="utf-8", LC_ALL="en_US.UTF-8")
    binary = tmp_path / "read_lines"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    for text in (INPUT, ""):
        results = []
        for command in ([sys.executable, str(source)], [str(binary)]):
            results.append(subprocess.run(
                command, input=text.encode(), capture_output=True, timeout=60, env=environment))
        expected, ran = results
        if text:
            assert expected.returncode == 0, expected.stderr
            assert ran.stderr == b""
        else:
            assert b"EOFError: EOF when reading a line" in expected.stderr
            assert b"EOFError: EOF when reading a line" in ran.stderr
        assert (ran.returncode, ran.stdout) == (expected.returncode, expected.stdout)
