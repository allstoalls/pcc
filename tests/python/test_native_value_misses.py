"""A getattr with a default of a value that is no instance: the first one asks the type, and the others know that it lacks the name."""

from __future__ import annotations

import subprocess
import sys

from pcc.frontends.python.pipeline import compile_python

PROGRAM = '''
class Text(str):
    tag = "of the class"


class Number(int):
    def __init__(self, value):
        self.unit = "own"


def ask(value, name, default):
    return getattr(value, name, default)


values = [5, 1 << 90, True, None, 1.5, "text", (1,), [1], {1: 2}, {1}, frozenset([1]), b"b", Text("text"), Number(5), ask, Text]
for turn in range(3):
    for value in values:
        print(type(value).__name__, ask(value, "tag", turn), ask(value, "unit", None), ask(value, "add", 0) == 0)

# A name that a program makes, in memory that a name before it had.
for turn in range(3):
    for start in ("bit_", "tit", "up", "x"):
        name = start + "le" * (start == "tit") + "per" * (start == "up") + "length" * (start == "bit_")
        print(name, getattr(7, name, None) is None, getattr("seven", name, None) is None)
long = "a_name_of_more_than_the_bytes_that_a_record_has_for_it"
print([getattr("text", long + end, end) for end in ("1", "2", "1")])


class Later:
    pass


for turn in range(2):
    print(getattr("text", "late", "none"), getattr(Later(), "late", "none"), getattr(3, "real", "none"), getattr("a", "real", "none"))
    Later.late = "now"
'''


def test_the_defaults_are_those_of_cpython(tmp_path):
    source = tmp_path / "program.py"
    source.write_text(PROGRAM, "utf-8")
    compile_python(str(source), str(tmp_path / "program"), backend="self")
    ours = subprocess.run([str(tmp_path / "program")], capture_output=True, text=True, timeout=60)
    theirs = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert (ours.returncode, ours.stdout, ours.stderr) == (0, theirs.stdout, "")
