"""Python Library Reference, enum.IntEnum, aliases and member access."""

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program, assert_reference_program, explicit_owned_runtime,
)


PROGRAM = '''from enum import IntEnum as Base
import enum

class Parameter(Base):
    level = 100
    alias = 100
    strategy = 107
    minimum = -1

    def bounds(self):
        return (int(self), self.value, self.name)

class Option(enum.IntEnum):
    code = 100

def main():
    a = Parameter.alias
    b = Option.code
    print(type(a).__name__, a.bounds(), repr(a), str(a))
    print(a is Parameter.level, Parameter(100) is a, a is b, a == b)
    values = {a: 22, Parameter.strategy: 9}
    print(values[100], values[b], Parameter.minimum.bounds())
    try:
        Parameter(5)
    except ValueError as exc:
        print(str(exc))

main()
'''

EXPECTED = """Parameter (100, 100, 'level') <Parameter.level: 100> 100
True True False True
22 22 (-1, -1, 'minimum')
5 is not a valid Parameter
"""


def test_literal_intenum_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
def test_literal_intenum_native(python_program_compiler, request, explicit_owned_runtime,
                                tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path, python_program_compiler, mode,
                         explicit_owned_runtime, capfd)


@pytest.mark.parametrize("source", [
    "class IntEnum: pass\nclass P(IntEnum): x = 1",
    "from enum import IntEnum\nIntEnum = object\nclass P(IntEnum): x = 1",
    "from enum import IntEnum\nclass P(IntEnum): x = compute()",
    "from enum import IntEnum\nclass P(IntEnum):\n    x = 1\n    def __new__(cls, x): pass",
    "from enum import IntEnum\n@wrap\nclass P(IntEnum): x = 1",
])
def test_unproven_enum_base_or_construction_is_not_expanded(source):
    from pcc.frontends.python.py_ast import ClassDef
    from pcc.frontends.python.py_lift import parse_and_lift

    module = parse_and_lift(source + "\n", "probe.py", "probe")
    cls = module.body[-1]
    # computed_enum_classes takes those that are enums at all.
    assert isinstance(cls, ClassDef) and cls.bases[0].ident in ("IntEnum", "__pcc_enum$IntEnum")
