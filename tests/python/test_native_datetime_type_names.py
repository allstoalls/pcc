"""datetime's errors name a type as CPython's C module does.

``timedelta(numpy.int8(1))`` said "int8" where CPython says "numpy.int8".
"""
import importlib.util
import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime

PROGRAM = '''import collections, datetime, decimal, re


class Text(str):
    pass


for value in ("x", Text("x"), collections.deque(), decimal.Decimal(1), re.compile("x"), None):
    for call in (lambda: datetime.timedelta(value), lambda: datetime.timedelta(weeks=value),
                 lambda: datetime.time(1, tzinfo=value), lambda: datetime.datetime(2020, 1, 1, tzinfo=value)):
        try:
            print(call())
        except TypeError as error:
            print(error)
'''
if importlib.util.find_spec("_decimal") is None:
    # This CPython falls back to the Python class, which has a bare name.
    PROGRAM = PROGRAM.replace("decimal.Decimal(1), ", "")


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_errors_name_the_type_as_cpython(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    reference = subprocess.run([sys.executable, "-I", "-c", PROGRAM], capture_output=True,
                               text=True, check=True, timeout=10)
    assert "component: collections.deque" in reference.stdout
    assert_owned_program(PROGRAM, reference.stdout, tmp_path, python_program_compiler,
                         request.node.callspec.params["python_program_compiler"], explicit_owned_runtime, capfd)
