"""The names of typing are run-time objects.

An annotation is resolved at compile time, but a program can also evaluate
``Optional[int]``, keep ``Callable[..., Any]`` in a variable or ask
``get_args(Mode)``. The owned ``_typing_*`` modules hold those objects
(pcc.frontends.python.typing_values).
"""
import os
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_import_scan import _iter_source_import_specs, _source_reads_typing_module
from pcc.frontends.python.py_ast import Assign, DynType, FuncDef
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module

FORMS = """
import typing
import typing as t
from typing import (
    Annotated, Any, Callable, ClassVar, Concatenate, ContextManager, DefaultDict, Dict, Final, Generic, List,
    Literal, Mapping, NamedTuple, NewType, Optional, ParamSpec, Pattern, Sequence, SupportsAbs, SupportsInt, Tuple,
    TypeVar, TypeVarTuple, TypedDict, Union, cast, get_args, get_origin, get_type_hints, is_typeddict,
)

Mode = Literal["r", "w"]
Handler = Callable[[int], Any]
Alias = typing.Union[int, str]
Json = Dict[str, "Json"]
UserId = NewType("UserId", int)
P = ParamSpec("P")
Ts = TypeVarTuple("Ts")
F = TypeVar("F", bound=Callable[..., Any])


class Config(TypedDict, total=False):
    name: str
    size: Optional[int]


class Point(NamedTuple):
    a: int
    b: Optional[str] = None


class Node:
    count: Alias = 3
    kind: ClassVar[int] = 5
    left: Optional["Node"] = None

    def mode(self, value: Mode) -> bool:
        return value in get_args(Mode)


class Holder(Generic[F]):
    def __init__(self, call: F):
        self.call = call


Pair = NamedTuple("Pair", [("a", int), ("b", Optional[str])])


def local():
    from typing import List as L, Set
    return Set[L[int]]


limit: Final = 3
print(Any, Optional[int], Union[int, str], ClassVar[int], Final[int], Annotated[int, "doc", 3])
print(List[int], Dict[str, int], Tuple[int, ...], Tuple[()], DefaultDict[str, int], t.List)
print(Mapping[str, int], Sequence, Pattern[str], ContextManager[int], SupportsAbs[int], SupportsInt)
print(Mode, get_args(Mode), Node().mode("r"), Node().mode("x"))
print(Handler, Handler.__args__, Handler.__origin__, t.Callable[["Node"], None])
print(Alias, isinstance(3, Alias), Alias == int | str, Node().count, Json, hash(Optional[int]) == hash(int | None))
print(UserId(3), UserId, UserId.__supertype__, P, P.args, Ts, Callable[Concatenate[int, P], int])
print(F.__bound__, Holder[int], Holder(len).call("abc"), Holder.__parameters__)
print(Config(name="x"), sorted(Config.__optional_keys__), is_typeddict(Config), is_typeddict(dict))
print(Point(1), Point.__annotations__, Pair(1, None), Pair._fields, Pair.__annotations__, Pair.__module__)
print(get_type_hints(Node), get_origin(Optional[int]), get_origin(Dict[str, int]), get_origin(int))
print(cast(int, "a"), cast("list[int]", [1]), typing.TYPE_CHECKING, getattr(typing, "Optional")[str])
print(local(), limit)
"""

STAR = """
from typing import *

Maybe = Optional[int]
T = TypeVar("T")


class Box(Generic[T]):
    def __init__(self, value: T):
        self.value = value


def first(values: Optional[Dict[str, int]] = None) -> Any:
    return values


print(Maybe, List[Maybe], Callable[..., Maybe], Box[int], Box(3).value, first())
"""


@pytest.mark.parametrize("statement", [
    "x: Final = 1", "x: typing.Final = 1", "class C:\n    x: ClassVar = 1\n    y: Final = 'a'",
    "def f():\n    x: Final = [1]\n    return x",
])
def test_a_bare_qualifier_takes_any_value(statement):
    source = "import typing\nfrom typing import ClassVar, Final\n" + statement + "\n"
    infer_module(parse_and_lift(source, "values.py", "values"))


@pytest.mark.integration
@pytest.mark.parametrize("program", [FORMS, STAR], ids=["forms", "star"])
def test_programs_match_cpython(tmp_path, program):
    source = tmp_path / "values.py"
    source.write_text(program)
    output = tmp_path / "values"
    compile_python(str(source), str(output))
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=60,
                            env=dict(os.environ, PCC_PY_NO_CPYTHON="1"))
    assert expected.returncode == 0, expected.stderr
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, "")


@pytest.mark.parametrize("source, modules", [
    ("from typing import Optional\nx: Optional[int] = None\n", set()),
    ("from typing import Optional\ndef f(x: Optional[int]) -> Optional[int]: return x\n", set()),
    ("from typing import Optional\nX = Optional[int]\n", {"_typing_forms"}),
    ("import typing\nX = typing.Callable[..., int]\n", {"_typing_aliases"}),
    ("import typing\nX = getattr(typing, 'TypedDict')\n", {"_typing_dicts"}),
    ("from typing import *\nX = Match[str]\n", {"_typing_patterns"}),
    ("from typing import NamedTuple\nclass P(NamedTuple):\n    a: int\n", set()),
    ("from typing import NamedTuple\nP = NamedTuple('P', [('a', int)])\n", {"_typing_tuples"}),
    ("import typing\nx = typing.get_overloads\n", {"_typing_forms"}),
    ("def f[T, U: (int, str)](x: T) -> U: pass\n", set()),
    ("def f[T: int, *Ts](x: T, *y: *Ts): pass\n", {"_typing_params"}),
    ("type A[\n    T, **P] = int\n", {"_typing_params"}),
])
def test_a_program_includes_the_modules_it_evaluates(source, modules):
    found = _iter_source_import_specs(source, top_level_only=False)
    assert {name for name in found if name.startswith("_typing_")} == modules


@pytest.mark.parametrize("source, reads", [
    ("getattr(typing, name)", True),
    ("getattr(t, 'Any', None)", True),
    ("names = [typing, 1]", True),
    ("typing.__all__", True),
    ("x: typing.Any = typing.cast(int, 1)", False),
    ("getattr(typing, 'Any')", False),
    ("f(typing=1); x.typing; 'typing'  # typing", False),
    ("del typing", False),
])
def test_the_module_itself_as_a_value(source, reads):
    """It is read from a global that holds the module, and every module that
    defines a name of it is linked."""
    source = "import typing\nimport typing as t\n" + source + "\n"
    assert _source_reads_typing_module(source) is reads
    module = parse_and_lift(source, "p.py", "p")
    assert ("_pcc_typing_module" in repr(module)) is reads


OVERLOADS = """
from typing import overload
@overload
def f(x: int) -> int: ...
@overload
def f(x: str) -> str: ...
def f(x):
    return x
"""


def test_overloads_are_kept_for_a_module_that_reads_them():
    def definitions(source):
        return [node.name for node in parse_and_lift(source, "values.py", "values").body if isinstance(node, FuncDef)]

    assert definitions(OVERLOADS) == ["f"]
    assert definitions(OVERLOADS + "from typing import get_overloads\n").count("f") == 3


@pytest.mark.parametrize("annotation", ["Node | None", "ClassVar[int]", "list[Node]"])
def test_a_quoted_expression_is_no_class_name(annotation):
    source = "class Node:\n    value: \"" + annotation + "\" = 0\n"
    lifted = parse_and_lift(source, "values.py", "values")
    statement = [node for node in lifted.body[0].body if isinstance(node, Assign)][0]
    assert isinstance(statement.annotation, DynType)
