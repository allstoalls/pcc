"""Decorators of a module that a program imports under pytest's name.

pcc compiles pytest's own decorators as no-ops for its static test runner. It
recognized them by name alone, so ``import marks as pytest`` lost them: a module
function with only ``@pytest.mark.parametrize`` was not even a global.
"""
import os
import subprocess
import sys

import pytest

from pcc.frontends.python.codegen.decorator_lowering import lowered_at_declaration, names_another_module
from pcc.frontends.python.py_lift import parse_and_lift

MARKS = '''
applied = []


class Mark:
    def __init__(self, name, args=()):
        self.name, self.args = name, args

    def __call__(self, *args, **kwargs):
        if self.args and len(args) == 1 and callable(args[0]):
            applied.append((args[0].__name__, self.name, self.args))
            return args[0]
        return Mark(self.name, args + tuple(kwargs.values()))


class Marks:
    def __getattr__(self, name):
        return Mark(name)


mark = Marks()


def fixture(function):
    applied.append((function.__name__, "fixture", ()))
    return lambda: ("made", function())


def parametrize(*values):
    return lambda function: lambda: [function(value) for value in values]
'''
MAIN = '''
import marks as pytest
from marks import fixture, parametrize


@pytest.mark.parametrize("n", [1, 2])
def only():
    return "only"


@pytest.mark.slow("why")
@pytest.mark.parametrize("n", [3])
def both(n):
    return n


@pytest.fixture
def made():
    return 5


@fixture
def other():
    return 6


@parametrize(7, 8)
def values(value):
    return value * 2


def nested():
    @pytest.mark.skip("later")
    def inner():
        return "inner"

    @fixture
    def held():
        return "held"
    return inner(), held()


class Group:
    @pytest.mark.parametrize("v", [4])
    def method(self, v):
        return v


print(pytest.applied)
print(only(), both(3), made(), other(), values(), Group().method(4))
print(nested(), pytest.applied[-2:])
print(sorted(name for name in globals() if not name.startswith("_")))
'''


@pytest.mark.parametrize("imports, name, other", (
    ("import pytest", "pytest.mark.parametrize", False),
    ("import marks as pytest", "pytest.mark.parametrize", True),
    ("from tools import pytest", "pytest.fixture", True),
    ("from pytest import fixture", "fixture", False),
    ("from pcc.test_runner import parametrize", "parametrize", False),
    ("from marks import fixture", "fixture", True),
    ("import pcc.test_runner", "pcc.test_runner.fixture", False),
    ("try:\n    import pytest\nexcept ImportError:\n    pytest = None", "pytest.fixture", False),
    ("from compat import dataclass", "dataclass", False),
))
def test_a_no_op_name_must_come_from_its_module(imports, name, other):
    body = parse_and_lift(imports + "\n", "unit.py", "unit").body
    assert names_another_module(name, body) is other
    assert lowered_at_declaration(name, body) is not other


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    (tmp_path / "marks.py").write_text(MARKS, encoding="utf-8")
    main = tmp_path / "program.py"
    main.write_text(MAIN, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    python_program_compiler(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout.splitlines() == expected.stdout.splitlines()
