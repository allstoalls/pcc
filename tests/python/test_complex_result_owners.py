"""The result of an operation on complex numbers is freed when nothing holds it."""

from __future__ import annotations

import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python

PROGRAM = r'''
import resource


def negate(n):
    z = 1 + 2j
    for i in range(n):
        c = -z
    return c


def subtract(n):
    z = 1 + 2j
    for i in range(n):
        c = z - 1
    return c


def multiply(n):
    z = 1 + 2j
    for i in range(n):
        c = z * 2
        d = 2 * z
    return c + d


def divide(n):
    z = 1 + 2j
    for i in range(n):
        c = z / 2
    return c


def power(n):
    z = 1 + 2j
    for i in range(n):
        c = z ** 2
    return c


def chained(n):
    z = 1 + 2j
    w = 0.5 + 0.25j
    x = 0.5
    for i in range(n):
        z = -(z * w - w) / (2 * w) + w * x
    return z


def passed(n):
    z = 1 + 2j
    total = 0.0
    for i in range(n):
        z * 2
        total += abs(z * 2) + (z - 1).real
        row = [z * 2, -z]
        pair = (z / 2, {"a": z ** 2})
    return total, row, pair


def updated(n):
    z = 1 + 2j
    for i in range(n):
        z *= 1j
        z -= 1
        z /= 2
    return z


def refused(n):
    z = 1 + 2j
    seen = 0
    for i in range(n):
        try:
            z / 0
        except ZeroDivisionError:
            seen += 1
    return seen


def memory():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


for work in (negate, subtract, multiply, divide, power, chained, passed, updated, refused):
    print(work.__name__, work(5))
    work(2000)
    before = memory()
    work(120000)
    grown = memory() - before
    # 120000 lost objects are more than 7 MB; the unit is a KB or a byte.
    print(work.__name__, grown < (4000000 if before > 4000000 else 4000))
'''


@pytest.mark.integration
def test_results_of_complex_operations_are_freed(tmp_path, pcc_runtime_archive):
    source = tmp_path / "complex_owners.py"
    source.write_text(PROGRAM)
    binary = tmp_path / "complex_owners"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    got = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert (got.returncode, got.stderr) == (0, "")
    space = {"__name__": "reference"}
    lines = []
    exec(compile(PROGRAM.split("\ndef memory():")[0], str(source), "exec"), space)
    for name in ("negate", "subtract", "multiply", "divide", "power", "chained", "passed", "updated", "refused"):
        lines += [f"{name} {space[name](5)}", f"{name} True"]
    assert got.stdout.splitlines() == lines
