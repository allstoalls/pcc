"""Annotations in the three formats of annotationlib, and the code for them.

An annotation function gives source texts and forward references too. For
those it reads each name on its own, as the name may have no value. A module
has one function for that per name, not a copy in every annotated function.
"""

from tests.python.program_comparison import assert_same_as_cpython
from tests.python.test_lambda_constructor_roots import emit

_PROGRAM = '''\
import annotationlib
import re
import typing
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING, Annotated, ClassVar, Optional

if TYPE_CHECKING:
    from nowhere import Ghost
F = annotationlib.Format
limit = 3
count: int = 0
other: "str | None" = None
maybe: Missing = 1


def show(what):
    print(re.sub(" at 0x[0-9a-f]+|__annotate__.<locals>.", "", str(annotationlib.get_annotations(what, format=F.STRING))))
    given = annotationlib.get_annotations(what, format=F.FORWARDREF)
    print({key: plain(value) for key, value in given.items()})
    try:
        print({key: plain(value) for key, value in annotationlib.get_annotations(what, format=F.VALUE).items()})
    except (NameError, AttributeError) as error:
        print(type(error).__name__, error, error.name)


def plain(value):
    if isinstance(value, annotationlib.ForwardRef):
        return "ForwardRef(" + value.__forward_arg__ + ")"
    if callable(value) and value.__name__ == "<lambda>":
        return "lambda"
    return value.__name__ if isinstance(value, type) and not typing.get_args(value) else re.sub(" at 0x[0-9a-f]+", "", str(value))


class Box:
    Inner = int
    size: Inner
    ghost: Ghost
    kept: ClassVar[list[int]] = []
    __private: limit
    int = str
    shadowed: int
    __own = bytes
    hidden: __own
    lost: __nowhere

    def p(self, __first: __own, *, __last: limit.__up = 1) -> [__own for _ in (1, 2)]:
        return self

    @property
    def q(self) -> __own:
        return self

    def m(self, a: Inner, b: Ghost, c: limit, d: __hidden = 1) -> "Box":
        return self

    @staticmethod
    def s(a: Optional[Later], *rest: Annotated[str, limit], **more: dict[str, Later]) -> None:
        return None

    class Deep:
        value: Box | Later
        inner: Inner


@dataclass
class Point:
    x: int
    y: Later = 2
    label: str | None = None


def f(a: int, b: Ghost | None = None, c: Later = 1, d: limit = 2) -> Box:
    return a


def outer(here):
    class Local:
        part: here
        far: Later

    def g(a: here, b: Local, c: gone, d: limit, int: int = 0) -> Box:
        return a

    if here == 9:
        gone = 1
    return g, Local


def gen[T](a: T, b: list[T], c: Later) -> dict[str, T]:
    return a


def lazily(a: limit > 2 and int or Never, b: [Later for _ in range(2)], c: (lambda: Never)) -> None:
    return None


for what in (f, Box, Box.p, Box.q.fget, Box.m, Box.s, Box.Deep, Point, Point.__init__, *outer(5), *outer(9), gen, lazily):
    print("--", getattr(what, "__qualname__", what))
    show(what)
Later = float
Ghost = bytes
print("== later")
for what in (f, Box, Box.p, Box.q.fget, Box.m, Box.s, Box.Deep, Point, *outer(5), gen, lazily):
    print("--", getattr(what, "__qualname__", what))
    show(what)
del limit
print("== without limit")
for what in (f, Box.m):
    show(what)
int = complex
print("== int replaced")
show(f)
show(Point)
import __main__
show(__main__)
print([field.name for field in fields(Point)])
print([name for name in globals() if "annotation_name" in name])
try:
    f.__annotate__(3)
except NotImplementedError as error:
    print("refused", error)
'''


def test_annotations_give_the_same_in_every_format(tmp_path, python_program_compiler, pcc_runtime_archive):
    assert_same_as_cpython(tmp_path, {"main.py": _PROGRAM}, python_program_compiler, pcc_runtime_archive)


def _handlers(functions: int) -> int:
    """The exception handlers in a module with that many annotated functions."""
    lines = ["import typing", "hints = typing.get_type_hints"]
    for index in range(functions):
        lines.append(f"def f{index}(a: int, b: Later = None) -> list[int]:\n    return [a]")
        lines.append(f"class C{index}:\n    a: int\n    b: Later\n    def m(self, a: int) -> list[Later]:\n        return []")
    return emit("\n".join(lines) + "\n").count("@py_handled_context_push(")


def test_functions_of_a_module_share_its_name_readers():
    few = _handlers(2)
    assert few > 0
    assert _handlers(8) == few


def test_a_nested_function_reads_its_own_names():
    # Each of them may read a variable of the function around it.
    source = "import typing\ndef outer(here):\n    def g(a: here, b: int):\n        return a\n    return typing.get_type_hints(g)\n"
    assert "__pcc_annotation_name_" not in emit(source)
