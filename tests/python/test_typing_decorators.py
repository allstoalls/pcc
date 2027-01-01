"""``@overload`` and ``@final`` that stay on a definition are evaluated.

https://docs.python.org/3/library/typing.html#typing.overload
https://docs.python.org/3/library/typing.html#typing.final
A stub that the next definition of the name replaces is left out. Every
other use runs the decorator, which may stand under or over another one.
"""
import pytest

from pcc.frontends.python.pipeline_import_scan import typing_decorator_modules
from tests.python.program_comparison import assert_same_as_cpython

STACKED = '''
import sys
import typing
from typing import Any, Callable, TYPE_CHECKING, dataclass_transform, final, overload
if TYPE_CHECKING:
    from nowhere import missing


def mark(**marks):
    def decorate(f):
        f.marks = marks
        return f
    return decorate


if sys.version_info >= (3, 10):
    @dataclass_transform(eq_default=True)
    @overload
    def make(*, init: bool = True) -> Callable[[Any], int]: ...
    @dataclass_transform(eq_default=True)
    @overload
    def make(cls: int, *, init: bool = True) -> int: ...
else:
    @overload
    def make(*, init: bool = True): ...


@dataclass_transform(eq_default=True)
def make(cls=None, *, init=True):
    return 7


class Shape:
    @mark(a=1)
    @overload
    def size(self, x: int) -> int: ...
    @mark(a=2)
    @typing.overload
    def size(self, x: str) -> str: ...
    def size(self, x):
        return x

    @mark(z=1)
    @final
    def last(self):
        return 9


@mark(b=3)
@final
class Closed:
    pass


print(make(int), make.__dataclass_transform__["eq_default"])
print(Shape().size(4), Shape().last(), Shape.last.marks, hasattr(Shape.size, "marks"))
print(Shape.last.__final__, Closed.marks, Closed.__name__)
'''
LEFT = '''
import sys
from typing import overload


def mark(f):
    return f


if sys.version_info > (3, 1):
    @overload
    def read(a: int) -> int: ...
    @mark
    @overload
    def read(a: str) -> str: ...
try:
    read(1)
except NotImplementedError as error:
    print(error)


def read(a):
    return a


print(read(2))
'''


@pytest.mark.parametrize("source", (STACKED, LEFT), ids=("stacked", "left"))
def test_decorators_run_as_in_cpython(tmp_path, python_program_compiler, pcc_runtime_archive, source):
    assert_same_as_cpython(tmp_path, {"main.py": source}, python_program_compiler, pcc_runtime_archive)


@pytest.mark.parametrize("source, modules", (
    ("@overload\ndef f(a): ...\ndef f(a): return a\n", []),
    ("@overload\ndef f(a): ...\n@mark\ndef f(a): return a\n", []),
    ("@overload\ndef f(a): ...\n", ["_typing_forms"]),
    ("if x:\n    @overload\n    def f(a): ...\ndef f(a): return a\n", ["_typing_forms"]),
    ("@final\ndef f(a): ...\n", []),
    ("@final\ndef f(a): ...\nprint(f.__final__)\n", ["_typing_forms"]),
))
def test_scan_links_what_a_decorator_reads(source, modules):
    assert typing_decorator_modules("from typing import final, overload\n" + source) == modules
