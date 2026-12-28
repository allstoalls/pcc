"""``~`` of a bool warns (3.12), wherever the compiler learns that it is one."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAM = '''\
import warnings


def same(x):
    return x


def typed(flag: bool):
    return ~flag


def count(limit: int) -> int:
    total = 0
    for number in range(limit):
        total += ~(number > 1)
    return total


for turn in range(3):
    print(~True, ~same(False), ~same(turn), typed(turn > 0), [~same(True)], count(turn))


def shown(function):
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        value = function()
    return value, [(w.category.__name__, str(w.message), w.lineno) for w in seen]


for function in (lambda: ~True, lambda: ~same(True), lambda: ~same(5), lambda: typed(True), lambda: str(~False), lambda: [~same(False)]):
    print(shown(function))
with warnings.catch_warnings():
    warnings.simplefilter("error")
    for function in (lambda: ~True, lambda: ~same(False), lambda: typed(False), lambda: ~same(7)):
        try:
            print(function())
        except DeprecationWarning as error:
            print("raised", error)
'''


def _run(command, source):
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, env={**os.environ, "PATH": "/nonexistent"})
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.splitlines(), done.stderr.splitlines()


def test_the_warning_is_cpythons(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "inverted.py", tmp_path / "inverted.out"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = _run([sys.executable, "-I", str(source)], source)
    assert "Bitwise inversion" in expected[1][0] and "raised" in expected[0][-2]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    assert _run([str(binary)], source) == expected


@pytest.mark.parametrize("text, linked", (
    ("print(~True)\n", True), ("def f(x):\n    return ~ x\n", True), ("print(~(1 > 0))\n", True),
    ("print(~5, ~ 0x10)\n", False), ("print('~x')  # ~x\n", False), ("print(1)\n", False),
))
def test_only_a_program_that_may_invert_a_bool_holds_the_module(text, linked):
    from pcc.frontends.python.pipeline_dependency_closure import _may_invert_a_bool

    assert _may_invert_a_bool(text) == linked
