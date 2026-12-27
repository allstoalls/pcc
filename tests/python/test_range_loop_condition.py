"""A loop over a range with a constant step asks one question a round; one with another step asks in which direction it goes."""

from __future__ import annotations

import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python
from tests.python.test_owned_import_binding_roots import body, emit

LOOPS = '''
def up(n):
    for i in range(n):
        print(i)


def between(a, b):
    return [i for i in range(a, b, 3)]


def down(a, b):
    for i in range(a, b, -2):
        print(i)


def either(a, b, c):
    for i in range(a, b, c):
        print(i)
'''


@pytest.mark.parametrize(("name", "tests"), [("up", ["slt"]), ("between", ["slt"]), ("down", ["sgt"]), ("either", ["sgt", "slt", "sgt"])])
def test_the_step_decides_the_question(tmp_path, monkeypatch, name, tests):
    text = body(emit(tmp_path, monkeypatch, LOOPS), "user_consumer_" + name)
    found = [line for line in text.splitlines() if "icmp" in line and any(word in line for word in ("range.goes.on", "step_pos", "fwd_cmp", "bwd_cmp"))]
    assert [line.split("icmp ", 1)[1].split(" ", 1)[0] for line in found] == tests


PROGRAM = LOOPS + '''
for n in (-1, 0, 1, 3):
    up(n)
print(between(0, 0), between(5, 4), between(-4, 6), between(0, 1))
for i in range(3, -1, -1):
    print(i)
for a, b in ((0, 0), (5, -2), (4, -2), (-2, 4)):
    down(a, b)
for c in (1, 2, -1, -3):
    either(-4, 4, c)
    either(4, -4, c)
try:
    either(0, 1, 0)
except ValueError as error:
    print(error)
'''


def test_the_loops_go_as_in_cpython(tmp_path):
    source = tmp_path / "program.py"
    source.write_text(PROGRAM, "utf-8")
    compile_python(str(source), str(tmp_path / "program"), backend="self")
    ours = subprocess.run([str(tmp_path / "program")], capture_output=True, text=True, timeout=60)
    theirs = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert (ours.returncode, ours.stdout, ours.stderr) == (0, theirs.stdout, "")
