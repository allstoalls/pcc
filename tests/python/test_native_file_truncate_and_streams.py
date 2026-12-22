"""Truncation, mixed reads and writes, short reads and read errors of files."""
import os
import subprocess
import sys
import time

import pytest

TRUNCATE = r'''
import os
import sys


def attempt(function, *args):
    try:
        print(repr(function(*args)))
    except Exception as error:
        print(isinstance(error, OSError), getattr(error, "errno", None))


os.chdir(sys.argv[1])
with open("data", "w+b") as stream:
    stream.write(b"0123456789")
    print(stream.truncate(6), stream.tell(), stream.seekable())
    print(stream.seek(3), stream.truncate(), stream.truncate(None), stream.tell())
    print(stream.seek(0), stream.read())
    print(stream.truncate(8), stream.read(), stream.tell())
    attempt(stream.truncate, -1)
with open("data", "a") as stream:
    stream.write("\u4e09end")
    print(stream.truncate(), stream.tell())
with open("data", "r+", encoding="utf-8") as stream:
    print(repr(stream.read(4)), stream.truncate(3))
with open("data", "rb") as stream:
    attempt(stream.truncate, 1)
    print(stream.read())
    resize = stream.truncate
attempt(resize)
reader, writer = os.pipe()
with os.fdopen(writer, "wb") as stream:
    print(stream.seekable())
    attempt(stream.truncate)
    attempt(stream.truncate, 0)
stream = os.fdopen(reader, "rb")
print(stream.read(), stream.seekable())
os.close(reader)
attempt(stream.read)
attempt(stream.read, 3)
attempt(stream.readline)
'''

MIXED = r'''
import os
import sys

os.chdir(sys.argv[1])
with open("mixed", "w+b") as stream:
    stream.write(b"0123456789\nsecond line\n" + b"x" * 9000 + b"\nlast")
    stream.seek(0)
    stream.write(b"ab")
    print(stream.read(3), stream.tell())
    stream.write(b"cd")
    print(stream.readline(), stream.tell(), stream.readline(4), stream.readline(0), stream.tell())
    print(stream.readline(100), stream.tell())
    print(len(stream.readline(8000)), stream.tell(), len(stream.readline()), stream.tell())
    print(stream.readline(), stream.readline(), stream.tell())
    stream.seek(11)
    print([len(line) for line in stream.readlines()])
with open("mixed", "a+b") as stream:
    stream.write(b"\nmore\nend")
    print(stream.tell(), stream.read())
    stream.seek(3)
    print(stream.readline(), stream.tell())
    # What a read right after this write returns depends on CPython's buffer.
    stream.write(b"!")
    stream.seek(-5, 2)
    print(stream.readline(), stream.readline())
'''

STREAM = r'''
import sys

mode = sys.argv[1]
if mode == "all":
    print(open(0, "rb", closefd=False).read())
elif mode == "count":
    stream = open(0, "rb", closefd=False)
    print([stream.read(7), stream.read(3), stream.readline(), stream.read(100), stream.read(1)])
elif mode == "text":
    print(repr(sys.stdin.read()))
else:
    print(repr(sys.stdin.readline()), [line for line in sys.stdin])
'''

PIECES = (b"one\r", b"\ntw", b"o\n\xe4\xb8", b"\x89\rthree\r\n", b"end\r")


def _compile(tmp_path, compiler, archive, text):
    source = tmp_path / "program.py"
    source.write_text(text, encoding="utf-8")
    binary = tmp_path / "program"
    compiler(str(source), str(binary), backend="self", runtime_archive=str(archive))
    return [sys.executable, str(source)], [str(binary)]


@pytest.mark.integration
@pytest.mark.parametrize("text", [TRUNCATE, MIXED], ids=["truncate", "mixed"])
def test_file_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler, text):
    results = []
    for index, command in enumerate(_compile(tmp_path, python_program_compiler, pcc_runtime_archive, text)):
        directory = tmp_path / str(index)
        directory.mkdir()
        results.append(subprocess.run([*command, str(directory)], capture_output=True, timeout=60))
    assert results[0].returncode == 0, results[0].stderr
    assert (results[1].returncode, results[1].stdout) == (0, results[0].stdout), results[1].stderr


@pytest.mark.integration
def test_input_that_arrives_in_pieces_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    commands = _compile(tmp_path, python_program_compiler, pcc_runtime_archive, STREAM)
    environment = dict(os.environ, PYTHONIOENCODING="utf-8", LC_ALL="en_US.UTF-8")
    for mode in ("all", "count", "text", "lines"):
        running = [
            subprocess.Popen([*command, mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=environment)
            for command in commands
        ]
        for piece in PIECES:
            for process in running:
                process.stdin.write(piece)
                process.stdin.flush()
            time.sleep(0.1)
        outputs = [process.communicate(timeout=60)[0] for process in running]
        assert [process.returncode for process in running] == [0, 0]
        assert outputs[1] == outputs[0], mode
