"""Augmented assignment can replace a Python scalar with another numeric type."""

import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_shared_call_binding import _emit, _function


@pytest.mark.parametrize("statement", [
    "x = 3\n    x /= 2",
    "x = 3\n    x /= 2.0",
    "x = True\n    x /= 2",
    "x = 3\n    x += 0.5",
    "x = 1.5\n    x += 2j",
])
def test_promotion_replaces_an_owned_binding(statement):
    body = _function(_emit("def probe():\n    " + statement + "\n    return x\n"))
    assert "@py_obj_inplace_op(" in body
    assert "sext double" not in body
    assert "fptosi double" not in body


def test_ordinary_integer_assignment_keeps_its_specialization():
    body = _function(_emit("def probe(x: int):\n    x += 2\n    return x\n"))
    assert "@py_obj_inplace_op(" not in body
    assert "@py_int_add(" in body


@pytest.mark.parametrize("code", [
    "x = 7\n    x /= 2",
    "x = True\n    x /= 2",
    "x = 2\n    x += 0.25",
    "x = 3\n    x /= 2\n    x += 1.25",
])
def test_promoted_scalar_consumers_operate_on_the_physical_value(code):
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.backend.self_backend_verify import verify_parsed_module

    text = _emit("def probe():\n    " + code +
                 "\n    print(x)\n    print(x, type(x).__name__)\n    return x\n")
    verify_parsed_module(parse_self_backend_module(text))
    body = _function(text)
    assert "@py_print(" in body
    assert "print.float.box" not in body


PROGRAM = '''import gc

dividend = 7
dividend /= 2
print(dividend, type(dividend).__name__)
flag = True
flag /= 2
print(flag, type(flag).__name__)

def arithmetic():
    x = 2
    x += 1
    x *= 2
    x **= 2
    x -= 8
    x //= 5
    x %= 3
    x &= 2
    x |= 5
    x ^= 1
    x /= 2
    print(x, type(x).__name__)
    x /= 2
    x += 1.25
    print(x)

def promoted(x: int, change):
    alias = x
    if change:
        x /= 2
    gc.collect()
    print(alias, x, type(x).__name__)

def more():
    a = True
    a /= 2
    print(a)
    b = 3
    b += 0.5
    b *= 2
    print(b)
    c = 3
    c /= 2.0
    print(c)
    d = 1.5
    d += 2j
    print(d)
    seq = [9]
    table = {0: 3}
    seq[0] /= 2
    table[0] /= 2
    print(seq[0], table[0])

def guard(zero):
    a = 13
    try:
        a /= zero
    except ZeroDivisionError:
        gc.collect()
        print("caught", a, type(a).__name__)

class Custom:
    def __itruediv__(self, other):
        gc.collect()
        return other + 1
    def __truediv__(self, other):
        raise AssertionError("missed __itruediv__")

def dispatch(obj):
    obj /= 40
    print(obj)

arithmetic()
promoted(3, False)
promoted(3, True)
more()
guard(0)
dispatch(Custom())
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_native_augmented_promotion(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    ref = subprocess.run([sys.executable, "-I", "-c", PROGRAM], check=True, timeout=15,
                         text=True, capture_output=True)
    assert ref.stderr == ""
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, ref.stdout, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe="2")
