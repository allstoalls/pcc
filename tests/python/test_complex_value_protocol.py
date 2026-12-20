"""The same numeric equality applies to typed expressions and boxed values."""

import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_shared_call_binding import _emit, _function


@pytest.mark.parametrize("comparison", [
    "2j == complex(0, 2)",
    "complex(9007199254740992, 0) != 9007199254740993",
    "9007199254740993 == complex(9007199254740992, 0)",
])
def test_complex_comparison_uses_owned_object_protocol(comparison):
    body = _function(_emit("def probe():\n    return " + comparison + "\n"))
    assert "@py_obj_eq_value(" in body or "@py_obj_ne_value(" in body or "@py_obj_richcompare(" in body
    assert "@py_complex_real(" not in body
    assert "@py_complex_imag(" not in body


PROGRAM = '''import gc

def compare(a, b):
    print(a == b, a != b, b == a, b != a)

def lookup(first, second):
    table = {first: 1}
    table[second] = 2
    gc.collect()
    print(hash(first), hash(second), len(table), table[first], table[second])

def unordered(value):
    compare(value, value)
    print(value in [value], (value,) == (value,), {value: 7}[value])

class Other:
    def __eq__(self, other):
        gc.collect()
        return other == 2j

print(+2j == 2j, 2j != complex(0, 2))
print(complex(9007199254740992, 0) != 9007199254740993)
print(9007199254740993 == complex(9007199254740992, 0))
compare(+2j, 2j)
compare(1j, 1)
compare(complex(9007199254740992, 0), 9007199254740993)
compare(complex(9007199254740992, 0), 9007199254740992)
compare(complex(1, 0), True)
compare(complex(0, -0.0), False)
compare(complex(2, 0), 2.0)
compare(complex(1, 2), "1+2j")
compare(2j, Other())
compare(complex(float("inf"), 0), float("inf"))
unordered(complex(float("nan"), 1.0))
unordered(complex(0.0, float("nan")))
lookup(1, complex(1, 0))
lookup(complex(0, -0.0), False)
lookup(complex(1.5, 0), 1.5)
lookup(complex(-1.0, 0.0), -1)
lookup(complex(-1000004.0, 1.0), complex(-1000004.0, 1.0))
lookup(2j, complex(0, 2))
lookup(complex(1.5, 0.2), complex(1.5, 0.2))
lookup(complex(1.5, float("inf")), complex(1.5, float("inf")))
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_native_complex_value_protocol(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    reference = subprocess.run([sys.executable, "-I", "-c", PROGRAM], check=True,
                               timeout=15, text=True, capture_output=True)
    assert reference.stderr == ""
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, reference.stdout, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe="2")
