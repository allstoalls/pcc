"""`typing.TYPE_CHECKING` is a value that is false: as a whole condition, inside one, and anywhere else."""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

PACKAGE = """
from typing import TYPE_CHECKING

from ._choice import USE

if TYPE_CHECKING or not USE:
    from ._plain import kind
else:
    from ._other import kind
"""

MAIN = """
import typing as t
from typing import TYPE_CHECKING
from typing import TYPE_CHECKING as CHECKING

import package

if TYPE_CHECKING:
    import missing
if TYPE_CHECKING or package:
    print("one of them")
if not t.TYPE_CHECKING and package.kind() == "other":
    print(package.kind())


def f(a=TYPE_CHECKING):
    b = [TYPE_CHECKING, CHECKING, t.TYPE_CHECKING]
    while TYPE_CHECKING or len(b) < 4:
        b.append(not CHECKING)
    return a, b, TYPE_CHECKING or 5, 1 if CHECKING or a else 2, TYPE_CHECKING is False, type(CHECKING)


class C:
    x = TYPE_CHECKING or 7
    if TYPE_CHECKING or x == 7:
        y = 1


kept = TYPE_CHECKING and 3
print(f(), C.x, C.y, kept, f"{TYPE_CHECKING}", TYPE_CHECKING == 0, TYPE_CHECKING + 1, not TYPE_CHECKING)
assert not TYPE_CHECKING
print([1 for _ in range(2) if TYPE_CHECKING or _], (lambda: TYPE_CHECKING)())
"""


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_the_constant_in_expressions(tmp_path, python_program_compiler, pcc_runtime_archive):
    assert_same_as_cpython(tmp_path, {
        "main.py": MAIN, "package/__init__.py": PACKAGE, "package/_choice.py": "USE = True\n",
        "package/_plain.py": "def kind():\n    return 'plain'\n", "package/_other.py": "def kind():\n    return 'other'\n",
    }, python_program_compiler, pcc_runtime_archive)
