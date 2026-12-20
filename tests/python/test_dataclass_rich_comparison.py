"""Lib/dataclasses.py in CPython 3.15 generates short-circuit equality.

Only ordering compares tuples. Equality returns the last evaluated result
object, including a false-valued intermediate result. The class check can
defer to the reflected operand (Language Reference 3.3.1).
"""

import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_shared_call_binding import _emit, _function


def test_equality_avoids_eager_field_tuples_but_order_keeps_them():
    text = _emit("""
from dataclasses import dataclass

@dataclass(order=True)
class Pair:
    left: object
    right: object
""")
    equality = _function(text, "user_binding_Pair___eq__")
    order = _function(text, "user_binding_Pair___lt__")
    assert "@py_tuple_" not in equality
    assert "@py_tuple_" in order
    for body in (equality, order):
        assert "@py_NotImplemented" in body


PROGRAM = '''
from dataclasses import dataclass

events = []

class Verdict:
    def __init__(self, ok):
        self.ok = ok

    def __bool__(self):
        events.append("truth")
        return self.ok

yes = Verdict(True)
no = Verdict(False)

class Field:
    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        events.append(self.value)
        if self.value == 99:
            raise LookupError("field")
        if self.value == other.value:
            return yes
        return no

@dataclass(frozen=True, order=True)
class Pair:
    left: object
    right: object

@dataclass(order=True)
class Empty:
    pass

class Reflected:
    def __eq__(self, other):
        events.append("reflected")
        return yes

    def __gt__(self, other):
        events.append("greater")
        return no

def check(x, y, z, other):
    print(x == x, events)
    print((x == y) is no, events)
    events.clear()
    print((x == z) is yes, events)
    events.clear()
    print(x.__eq__(other) is NotImplemented, x.__lt__(other) is NotImplemented)
    print((x == other) is yes, (x < other) is no, events)
    events.clear()
    trap = Field(99)
    a = Pair(trap, 0)
    print(a == a, events)
    try:
        print(a == Pair(trap, 0))
    except LookupError as exc:
        print(exc.args[0], events)
    print(Empty() == Empty(), Empty() <= Empty(), Empty() == a)
    print(Pair(1, 2) < Pair(1, 3), Pair(1, 2) >= Pair(1, 2))
    print(len({Pair(1, 2), Pair(1, 2), Pair(1, 3)}))

check(Pair(Field(1), Field(2)), Pair(Field(9), Field(99)),
      Pair(Field(1), Field(2)), Reflected())
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_dataclass_comparison_native(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    reference = subprocess.run([sys.executable, "-I", "-c", PROGRAM], capture_output=True,
                               text=True, check=True, timeout=10)
    assert not reference.stderr
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, reference.stdout, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe="2")
