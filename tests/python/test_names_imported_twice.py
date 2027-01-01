"""Names that an import and another statement or function both bind."""
import pytest

from pcc.frontends.python.private_names import mangle_private_name
from tests.python.program_comparison import assert_same_as_cpython

MODULE_VARIABLES = """
FLAG = False
COUNT = 3
SIZE = 1.5
try:
    from values import FLAG, COUNT, SIZE
    if FLAG and COUNT:
        LATER = FLAG
except ImportError:
    pass


def g():
    return FLAG, COUNT, SIZE


def set_flag(x):
    global FLAG
    FLAG = x
"""

# The module's function has the name that it imports.
SAME_NAME = """
def pformat(obj: object) -> str:
    from pprint import pformat

    return pformat(obj)


def outer(obj) -> str:
    from pprint import pformat as outer

    return outer(obj)


def loads(x):
    from json import loads

    return loads(x)


def again(x):
    return loads(x), pformat(x)
"""

PACKAGE = """
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from package.one import helper


def __getattr__(name: str) -> Any:
    if name == "helper":
        from package.one import helper

        return helper
    elif name in ("Err", "Other"):
        from package import one

        return getattr(one, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
"""

ONE = """
import functools


class Err(Exception):
    pass


def traced(f):
    @functools.wraps(f)
    def inner(*args):
        return f(*args)
    return inner


@traced
def helper(a):
    return a + 1
"""


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_imported_variables_replace_numbers(tmp_path, python_program_compiler, pcc_runtime_archive):
    files = {
        "holder.py": MODULE_VARIABLES,
        "values.py": "import os\nFLAG = hasattr(os, 'getcwd')\nCOUNT = 'many'.upper()\nSIZE = [1, 2]\n",
        "main.py": """
import holder
from holder import COUNT, g
print(holder.FLAG, holder.COUNT, holder.SIZE, holder.LATER, COUNT, g())
holder.set_flag(5)
print(holder.FLAG, holder.g(), holder.FLAG + 1)
holder.COUNT = 9
print(holder.g())
""",
    }
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_functions_import_their_own_name(tmp_path, python_program_compiler, pcc_runtime_archive):
    files = {
        "same.py": SAME_NAME, "package/__init__.py": PACKAGE, "package/one.py": ONE,
        "main.py": """
import package
import same
print(same.pformat({"a": [1, 2]}), same.outer([1]), same.loads("[1, 2]"), same.again("3"))
print(package.helper(3), package.Err.__name__)
from package import helper
print(helper(1))
try:
    package.nope
except AttributeError as error:
    print(error)
""",
    }
    (tmp_path / "package").mkdir()
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)


@pytest.mark.parametrize("name, expected", (
    ("__mine", "_Owner__mine"), ("__mine__", "__mine__"), ("__pcc_annotate_f", "__pcc_annotate_f")))
def test_names_of_the_compiler_are_not_private(name, expected):
    assert mangle_private_name("_Owner", name) == expected
