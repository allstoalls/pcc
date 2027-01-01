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
from tests.python import owned_regression_support
from tests.python.return_hint_support import hinted_functions

explicit_owned_runtime = owned_regression_support.explicit_owned_runtime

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


SHARED = """
import json as module
print(module.__name__)
import typing as module
print(module.__name__, hasattr(module, "Optional"))
import os, typing as first, json as second
first = [first]
print(first[0].__name__, second.__name__)


def chosen(flag):
    if flag:
        import json as found
    else:
        import typing as found
    return found.__name__


def rebinds():
    global module
    import typing as module


def hides(typing, json):
    return typing, json


print(chosen(True), chosen(False), hides(1, 2))
import typing
print(typing.cast("int", 3))
module = None
rebinds()
print(module.__name__)
"""


@pytest.mark.integration
def test_an_import_binds_a_name_that_something_else_binds_too(tmp_path):
    test_programs_match_cpython(tmp_path, SHARED)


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


RECORDS = """from typing_extensions import TypedDict as Fields

class Entry(Fields):
    count: int

class Extra(Entry):
    tag: str

def local() -> Extra:
    item: Extra = {"count": 2, "tag": "ok"}
    return item
"""

CONSUMER = """from records import Entry, Extra, local
from typing import Callable as Handler

def callback() -> Handler:
    fn: Handler | None = lambda x, y: x + y
    return fn

def check():
    value: Entry = {"count": 3}
    other: Extra = local()
    print(callback()(value["count"], other["count"]), other["tag"])
    print(type(value) is dict, type(Entry(count=4)) is dict, Entry.origin())

check()
"""


@pytest.mark.parametrize("mutable", [False, True])
@pytest.mark.parametrize("imports, base", [
    ("from typing_extensions import TypedDict as Fields", "Fields"),
    ("import typing_extensions as ext", "ext.TypedDict"),
])
def test_record_hints_accept_dictionaries_across_modules(tmp_path, mutable, imports, base):
    """https://docs.python.org/3.15/library/typing.html#typing.TypedDict"""
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.py_ast import ClassDef

    source = imports + "\n" + RECORDS[RECORDS.index("class Entry"):].replace("(Fields)", f"({base})")
    program = CONSUMER
    if mutable:
        program += "\ndef change(cls, bases):\n    cls.__bases__ = bases\n"
    names = ["records", "main"]
    paths = [tmp_path / (name + ".py") for name in names]
    paths[0].write_text(source)
    paths[1].write_text(program)
    parsed, exports, derived = build_closed_world_context([str(p) for p in paths], names)
    # The external provider still makes the class at run time.
    assert any(isinstance(s, ClassDef) and s.name == "Entry" for s in parsed[0].body)
    for module in parsed:
        typed = infer_module(
            module, own_exports=exports[module.name], derived_class_map=derived,
            external_exports={k: v for k, v in exports.items() if k != module.name},
        )
        if module.name == "records":
            local = next(s for s in typed.body if isinstance(s, FuncDef) and s.name == "local")
            assert isinstance(local.return_ty, DynType)


@pytest.mark.parametrize("imports", [
    "class TypedDict: pass",
    "from elsewhere import TypedDict",
    "from typing_extensions import TypedDict\nclass TypedDict: pass",
])
def test_unrelated_typed_dict_names_do_not_erase_class_checks(imports):
    source = imports + "\nclass Row(TypedDict): pass\ndef f() -> Row:\n    return 3\n"
    assert hinted_functions(infer_module(parse_and_lift(source, "table.py", "table"))) == ["f"]


def test_subclass_of_an_imported_record_keeps_structural_annotations(tmp_path):
    from pcc.frontends.python.pipeline_context import build_closed_world_context

    source = """from provider import Entry
class More(Entry):
    size: int

def build() -> More:
    fields: More = {"count": 2, "size": 4}
    return fields
"""
    names = ["provider", "consumer"]
    paths = [tmp_path / (name + ".py") for name in names]
    paths[0].write_text(RECORDS)
    paths[1].write_text(source)
    modules, exports, derived = build_closed_world_context([str(p) for p in paths], names)
    own = exports.pop("consumer")
    assert own["More"]["typed_dict"] is True
    typed = infer_module(modules[1], external_exports=exports, own_exports=own, derived_class_map=derived)
    assert isinstance(typed.body[-1].return_ty, DynType)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_external_record_constructor_and_callable_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    # A distinct metaclass exposes any substitution of the owned typing implementation.
    (tmp_path / "typing_extensions.py").write_text("""class Maker(type):
    def __call__(cls, **fields):
        return fields
    def origin(cls):
        return "external"

class TypedDict(metaclass=Maker):
    pass
""")
    (tmp_path / "records.py").write_text(RECORDS)
    (tmp_path / "facade.py").write_text("def __getattr__(name):\n    return dict\n")
    program = CONSUMER + """from facade import Options
def default() -> Options:
    opts: Options = {}
    return opts

print(type(default()) is Options)
"""
    mode = request.node.callspec.params["python_program_compiler"]
    owned_regression_support.assert_owned_program(
        program, "5 ok\nTrue True external\nTrue\n", tmp_path, python_program_compiler,
        mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_bare_sequence_preserves_the_concrete_object_and_its_annotation(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "batch.py").write_text("""from collections.abc import Sequence as Batch

def first(values: Batch) -> Batch:
    default: Batch = ("empty",)
    return values if values else default
""")
    program = """from batch import first, Batch
from collections.abc import Sequence
class Sequence: pass
def build(values: Sequence) -> Sequence:
    return values
items = [1, 2]
print(first(items) is items, first("text"), first([]))
print(first.__annotations__["return"] is Batch)
print(build.__annotations__["return"] is Sequence, Sequence is Batch)
"""
    mode = request.node.callspec.params["python_program_compiler"]
    owned_regression_support.assert_owned_program(
        program, "True text ('empty',)\nTrue\nTrue False\n", tmp_path, python_program_compiler,
        mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )
