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

HOOKS = r'''
import sys

events = []


class Source:
    def fileno(self):
        events.append("fileno")
        if problem == "bad-fd":
            return "not an fd"
        if problem == "silent":
            raise KeyboardInterrupt
        raise OSError("not a terminal")

    def readline(self):
        events.append("read")
        return line


class Destination:
    @property
    def write(self):
        events.append("lookup")
        return self.record

    def record(self, value):
        events.append(("write", value))
        if problem == "write":
            raise ValueError("write failed")

    def flush(self):
        events.append("flush")
        raise RuntimeError("ignored")


class ErrorStream:
    def flush(self):
        events.append("stderr")
        sys.stdin = sys.stdout = None
        raise OSError("ignored")


class Prompt:
    def __str__(self):
        events.append("str")
        if problem == "prompt":
            raise KeyError("no prompt")
        return "ready?"


class Text(str):
    def __len__(self):
        raise AssertionError("custom length")

    def __getitem__(self, index):
        raise AssertionError("custom item")


def check(reader):
    original = sys.stdin, sys.stdout, sys.stderr
    events.clear()
    sys.stdin = Source()
    sys.stdout = Destination()
    sys.stderr = None if problem == "missing" else ErrorStream()
    try:
        result = reader() if problem == "silent" else reader(Prompt())
        return result, result is line, list(events)
    except Exception as exc:
        return type(exc).__name__, str(exc), list(events)
    finally:
        sys.stdin, sys.stdout, sys.stderr = original


responses = []
for line, problem in [("a\r\n", ""), ("b\n", "silent"), (Text("plain"), ""), (Text("str\n"), ""), (b"b\n", ""),
                      (b"", ""), (12, ""), ("", "missing"), ("", "write"), ("", "prompt"), ("", "bad-fd")]:
    responses.append(check(input))
'''


def test_input_wrapper_stream_hooks():
    from pcc.frontends.python import builtin_function_values as values

    expected = {}
    exec(HOOKS, expected)
    helpers, wrapper = values._SOURCES["input"]
    actual = {}
    for name in helpers:
        exec(values._HELPERS[name], actual)
    exec(wrapper, actual)
    actual["input"] = actual[values.BUILTIN_VALUE_PREFIX + "input"]
    exec(HOOKS, actual)
    assert actual["responses"] == expected["responses"]


MEMORY_STREAMS = r'''
import io
import sys


class Reader(io.StringIO):
    def fileno(self):
        print("override")
        raise KeyboardInterrupt


class Observe:
    @property
    def fileno(self):
        print("lookup")
        return self.fd

    def fd(self):
        print("called")
        return -1

    def readline(self):
        return "observed\n"


def shadow():
    print("shadow")
    return "bad"


def read(stream):
    previous = sys.stdin
    sys.stdin = stream
    try:
        print(input("prompt>"))
    except Exception as exc:
        print(type(exc).__name__, exc)
    finally:
        sys.stdin = previous


stream = io.StringIO("one\ntwo\n")
read(stream)
stream.fileno = shadow
read(stream)
del stream.fileno
read(stream)
read(stream)
try:
    stream.fileno()
except io.UnsupportedOperation as error:
    print(type(error).__name__, error)
read(Reader("child"))
read(Observe())
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_input_selects_live_fileno(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, binary = tmp_path / "terminal.py", tmp_path / "terminal"
    source.write_text(MEMORY_STREAMS, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], check=True, capture_output=True, timeout=20)
    assert expected.stdout.count(b"shadow") == 1 and expected.stdout.count(b"lookup") == 1
    assert b"UnsupportedOperation fileno" in expected.stdout
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, timeout=30)
    assert (actual.returncode, actual.stderr) == (0, b"")
    assert actual.stdout.splitlines() == expected.stdout.splitlines()


@pytest.mark.integration
def test_input_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "read_lines.py"
    source.write_text(PROGRAM + HOOKS + "\nprint(responses)\n", encoding="utf-8")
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
