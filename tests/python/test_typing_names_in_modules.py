"""The names that a module imports from typing, seen from outside its code.

https://docs.python.org/3/reference/simple_stmts.html#the-import-statement
https://docs.python.org/3/library/typing.html#typing.get_type_hints
An import binds its names in the namespace of the module. A reader of
postponed annotations evaluates their source there, and a star import, an
import of the name from the module and ``getattr`` find them.
"""
import pytest

from pcc.frontends.python.pipeline_import_scan import typing_namespace_modules
from tests.python.program_comparison import assert_same_as_cpython

CORE = '''\
from __future__ import annotations
import typing
import typing as t
from typing import Optional as Opt, Union, TypeVar, Generic, Callable, Protocol
from collections.abc import Sequence

T = TypeVar("T")


class Node(Generic[T]):
    size: typing.List[int]
    left: Opt["Node[int]"] = None
    both: t.Dict[str, Union[int, str]]
    call: Callable[[int], str]
    seq: Sequence[T]

    def add(self, other: typing.Optional[Node]) -> t.Tuple[int, ...]:
        return (1,)
'''
HELPERS = '''\
import typing
from core import *
from core import Union as U, Opt
Arg = Union[Node, str, tuple[Union[Node, int], U[int, str]]]
Maybe = typing.Optional[Arg]
print(Arg, Maybe, Opt[int])
'''
SEVERAL = '''\
import core
import helpers
import sys
import inspect
from typing import get_type_hints, Any, List
if sys.version_info >= (3, 9):
    from typing import Annotated as A
else:
    from typing_extensions import Annotated as A
try:
    from typing import NoSuchName
except ImportError:
    from typing import Literal

for key, value in get_type_hints(core.Node).items():
    print(key, value)
print(get_type_hints(core.Node.add))
print(inspect.signature(core.Node.add, eval_str=True))
print(core.Opt[int], core.t is core.typing, getattr(core, "Union")[int, str], "Callable" in vars(core))
print([n for n in ("Any", "List", "A", "Literal", "typing") if n in globals()], A[int, 3], Literal["a"])


def f(x: List[int], y: "Any") -> "A[int, 1]": ...


print(f.__annotations__, get_type_hints(f, include_extras=True))
print(sorted(n for n in vars(helpers) if not n.startswith("_") and n != "annotations"))
'''
ONE = '''\
from __future__ import annotations
from typing import Optional, Any, Literal
import collections.abc
import sys
class C:
    size: Optional[int]
    kind: Literal["a"] = "a"
    def get(self, *args: Any) -> Optional[str]: ...
def hints(c):
    out = {}
    for k in c.__mro__:
        for n, v in k.__dict__.get("__annotations__", {}).items():
            out[n] = eval(v, sys.modules[k.__module__].__dict__)
    return out
import typing_helper
print(typing_helper.hints(C), typing_helper.hints(C.get))
print(hints(C))
print("Optional" in globals(), hasattr(sys.modules[__name__], "Literal"))
'''
READER = '''\
import typing
def hints(c): return typing.get_type_hints(c)
'''
OLD_NAMES = '''\
import types
import typing
import warnings
from typing import Any, GenericAlias, List, Optional, Union, _UnionGenericAlias

warnings.simplefilter("ignore")
print(GenericAlias is types.GenericAlias, isinstance(list[int], GenericAlias))
for value in (Union[int, str], int | None, Optional[int], List[int], int):
    print(isinstance(value, _UnionGenericAlias), isinstance(value, typing._UnionGenericAlias))
print(_UnionGenericAlias == Union, _UnionGenericAlias == int, hash(_UnionGenericAlias) == hash(Union), _UnionGenericAlias)
print(typing._UnionGenericAlias(Union, (int, str)))
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    isinstance(3, _UnionGenericAlias)
    print(caught[0].category, caught[0].message)

def f(x: List[int]) -> "Any": ...


print(typing.get_type_hints(f))
'''


@pytest.mark.parametrize("files", (
    {"main.py": SEVERAL, "core.py": CORE, "helpers.py": HELPERS},
    {"main.py": ONE, "typing_helper.py": READER},
    {"main.py": OLD_NAMES},
), ids=("several", "one", "old-names"))
def test_typing_names_are_in_the_namespace(tmp_path, python_program_compiler, pcc_runtime_archive, files):
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)


@pytest.mark.parametrize("source,modules", (
    ("from __future__ import annotations\nimport typing\nprint(f.__annotations__)\n", ["_pcc_typing_names"]),
    ("from __future__ import annotations\nfrom typing import (\n    Any,\n)\nprint(f.__annotations__)\n", ["_pcc_typing_names"]),
    ("from __future__ import annotations\nfrom typing import Any\ndef f(x: Any): ...\n", []),
    ("from typing import Any\nprint(f.__annotations__)\n", []),
    ("from __future__ import annotations\nprint(f.__annotations__, 'typing')\n", []),
))
def test_only_a_reader_of_postponed_annotations_needs_the_library(source, modules):
    assert typing_namespace_modules(source) == modules
