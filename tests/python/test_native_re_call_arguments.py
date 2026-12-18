"""Arguments of ``re`` calls evaluate in source order and are released.

Language Reference 6.3.4: arguments are evaluated left to right, keywords
included, before the call; when one raises, the earlier ones are dropped and
the function does not run. Subjects and results that the program no longer
refers to are freed.
"""

from __future__ import annotations

import os
import subprocess
import sys

_CALLS = r'''
import re
from re import fullmatch

events = []
def part(label, value):
    events.append(label)
    return value
def boom(label):
    events.append(label)
    raise ValueError(label)
def show(call):
    try:
        result = call()
    except Exception as error:
        result = type(error).__name__ + " " + str(error)
    print(result, events)
    events.clear()

show(lambda: re.fullmatch(part("p", "(a|ab)"), part("s", "ab")))
show(lambda: re.fullmatch(part("p", "a"), boom("s")))
show(lambda: re.fullmatch(flags=part("f", 2), string=part("s", "AB"), pattern=part("p", "ab")))
show(lambda: fullmatch(part("p", "a.b"), string=part("s", "A\nB"), flags=re.I | re.S))
show(lambda: re.compile(part("p", "a"), part("f", 2)))
show(lambda: re.compile(flags=part("f", 2), pattern=part("p", "a")))
show(lambda: re.compile(part("p", "a"), flags=boom("f")))
show(lambda: re.findall(part("p", "[a-z]+"), part("s", "alpha beta"), part("f", 0)))
show(lambda: re.sub(part("p", "b"), part("r", "_"), part("s", "abcb"), part("n", 1)))
show(lambda: re.fullmatch(part("p", "a")))
show(lambda: re.fullmatch(part("p", "a"), part("s", 5)))

class Text(str):
    live = 0
    def __new__(cls, value):
        Text.live += 1
        return str.__new__(cls, value)
    def __del__(self):
        Text.live -= 1
def subjects():
    kept = re.search("b", Text("abc"))
    for _ in range(3):
        re.search("b", Text("abc")); re.findall("b", Text("abc")); re.sub("b", "c", Text("abc")); re.split("b", Text("abc"))
        re.compile("b").match(Text("abc")); list(re.finditer("b", Text("abc")))
    return kept.group(), Text.live
print(subjects(), Text.live)
'''


def _native_output(tmp_path, name, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_re_call_arguments_match_cpython(tmp_path):
    expected, native = _native_output(tmp_path, "re_calls", _CALLS)
    assert native == expected
