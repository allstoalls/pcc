"""decimal: a program with fixed cases, threads and random operations."""

import os
import subprocess
from pathlib import Path

import pytest

from scripts.ci_decimal_oracle import oracle_python
from tests.python.program_comparison import assert_same_as_cpython

PROGRAM = Path(__file__).with_name("decimal_module_program.py")


@pytest.mark.integration
def test_decimal_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    main = tmp_path / "program.py"
    main.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([oracle_python(), "-I", "-B", str(main)], cwd=tmp_path,
                              capture_output=True, text=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, "")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    python_program_compiler(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout.splitlines() == expected.stdout.splitlines()


LIMITS = '''
from decimal import *
import decimal


def show(f, *a, **k):
    try:
        print(a, repr(f(*a, **k)))
    except Exception as x:
        print(a, type(x).__name__, x)


M, E = decimal.MAX_EMAX, decimal.MIN_ETINY
texts = ["1e%d" % M, "1e%d" % (M + 1), "10e%d" % M, "0.1e%d" % (M + 1), "1e%d" % E, "1e%d" % (E - 1), "10e%d" % (E - 1),
         "0e%d" % M, "0e%d" % (M + 1), "0e%d" % E, "0e%d" % (E - 1), "1e99999999999999999999999", "-1e-99999999999999999999999",
         "0e99999999999999999999999", "nan123", "-sNaN", "inf", " 1_0.5 ", "1e", "", "1__0"]
c = Context(prec=5, traps=[])
for t in texts:
    show(Decimal, t)
    show(c.create_decimal, t)
    print([f.__name__ for f in c.flags if c.flags[f]])
    c.clear_flags()
parts = [(0, (1,), M), (0, (1,), M + 1), (1, (1, 0), M), (0, (0,), M + 1), (0, (), E - 1), (0, (0, 0, 5), E), (0, (5,), E - 1),
         (0, (1,), 2**63), (0, (1,), -2**63), (0, (1,), -2**63 - 1), (0, 1, 2**63), (0, 1, 'x'), (0, 1, 1.5), (0, 1, 'F'), (0, ('1',), 'F'),
         (1, (0, 1, 2), 'n'), (1, (0,), 'N'), (0, (1, 10), 0), (2, (1,), 0), (1.0, (1,), 0), (True, (True, 0), True), [0, [1, 2], -1], (0, (1,)),
         ('0', (1,), 0), (0, (1.0,), 0), (0, (1,), None), (0, (-1,), 0)]
for t in parts:
    show(Decimal, t)
    show(c.create_decimal, t)
    print([f.__name__ for f in c.flags if c.flags[f]])
    c.clear_flags()
with localcontext() as q:
    q.traps[InvalidOperation] = False
    show(Decimal, "1e%d" % (M + 1))
    show(Decimal, (0, (1,), M + 1))
    print(q.flags[InvalidOperation])
for exponent in (10**30, -(10**30), 2**63, 2**63 - 1, -2**63, "x", 1.5, "F", "n", True):
    show(Decimal, (0, (1,), exponent))
'''


def test_exponents_beyond_the_limits(tmp_path, pcc_runtime_archive, python_program_compiler):
    """https://docs.python.org/3/library/decimal.html#decimal.MAX_EMAX"""
    assert_same_as_cpython(tmp_path, {"main.py": LIMITS}, python_program_compiler, pcc_runtime_archive)
