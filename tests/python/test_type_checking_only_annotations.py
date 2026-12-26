"""Static hints must leave values and annotation metadata intact.

https://docs.python.org/3.15/library/typing.html#typing.TYPE_CHECKING
"""

import pytest

from pcc.frontends.python.pipeline_closed_world import _closed_world_shallow_lift_module
from pcc.frontends.python.py_ast import ClassType, DynType, FuncDef, ListType
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.py_parse import parse
from pcc.frontends.python.type_infer import infer_module
from pcc.frontends.python.types import PyFrontendError
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


PROGRAM = """from __future__ import annotations
import typing as T
from typing import TYPE_CHECKING as checking

if T.TYPE_CHECKING:
    from typing_extensions import TypedDict
    class Record(TypedDict):
        count: int

if checking:
    from missing_for_checker import Payload

class Holder:
    def __init__(self, value):
        self.record: Record = {"count": value}

def choose(value: Payload) -> Record:
    result: Record = value
    return result

def options() -> "Record":
    return {"count": 42}

def filename() -> T.List[str]:
    return "a.in".replace(".in", ".out")

def main():
    item = Holder(options()["count"]).record
    result = choose(item)
    print(item is result, result["count"], filename().upper())
    print(choose.__annotations__["return"], filename.__annotations__["return"])
    try:
        print(Record)
    except NameError:
        print("unbound")

main()
"""


def _functions(source, shallow):
    if shallow:
        module = _closed_world_shallow_lift_module(parse(source, "app.py"), "app.py", "app")
    else:
        module = parse_and_lift(source, "app.py", "app")
    return {stmt.name: stmt for stmt in module.body if isinstance(stmt, FuncDef)}


@pytest.mark.parametrize("shallow", [False, True])
def test_type_only_names_carry_no_layout_to_callers(shallow):
    functions = _functions(PROGRAM, shallow)
    assert isinstance(functions["choose"].args[0].annotation, DynType)
    assert isinstance(functions["choose"].return_ty, DynType)
    assert isinstance(functions["options"].return_ty, DynType)
    assert isinstance(functions["filename"].return_ty, DynType)


@pytest.mark.parametrize("hint", ["schema.Record", "'schema.Record'"])
def test_a_type_only_owner_cannot_supply_an_unrelated_layout(hint):
    source = ("import typing\nif typing.TYPE_CHECKING:\n    import schema\n"
              f"def read() -> {hint}: return {{}}\n")
    assert isinstance(_functions(source, False)["read"].return_ty, DynType)
    assert isinstance(_functions(source, True)["read"].return_ty, DynType)


def test_a_type_only_record_accepts_the_actual_dictionary():
    infer_module(parse_and_lift(PROGRAM, "app.py", "app"))


@pytest.mark.parametrize("prefix", [
    "import typing as T\nT = object()\nif T.TYPE_CHECKING:",
    "class T:\n    TYPE_CHECKING = True\nif T.TYPE_CHECKING:",
    "import typing as T\nT.TYPE_CHECKING = True\nif T.TYPE_CHECKING:",
    "import typing as T\nfrom flags import *\nif T.TYPE_CHECKING:",
    "from typing import TYPE_CHECKING as check\ncheck = True\nif check:",
    "from custom import TYPE_CHECKING\nif TYPE_CHECKING:",
    "import typing as T\nif T.TYPE_CHECKING:\n    class Record: pass\nelse:",
])
def test_unrelated_or_replaced_guard_and_live_else_keep_nominal_names(prefix):
    source = prefix + "\n    class Record: pass\ndef read() -> Record: pass\n"
    ty = _functions(source, True)["read"].return_ty
    assert isinstance(ty, ClassType) and ty.name == "Record"


def test_a_guard_cannot_use_a_later_import():
    source = "if t.TYPE_CHECKING:\n    class Record: pass\nimport typing as t\ndef get() -> Record: pass\n"
    assert isinstance(_functions(source, False)["get"].return_ty, ClassType)


def test_a_runtime_declaration_still_rejects_an_unrelated_class():
    source = """import typing as T
if T.TYPE_CHECKING:
    from checker import Record

class Record: pass
class Other: pass
def make() -> Record:
    return Other()
"""
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        infer_module(parse_and_lift(source, "app.py", "app"))


@pytest.mark.parametrize("hint", ["List[str]", "Set[int]", "FrozenSet[int]", "Tuple[int]", "Dict[str, int]"])
def test_qualified_typing_containers_do_not_override_values(hint):
    source = f"import typing as t\ndef get() -> t.{hint}: return 'text'\n"
    assert isinstance(_functions(source, True)["get"].return_ty, DynType)
    infer_module(parse_and_lift(source, "app.py", "app"))


def test_builtin_list_contract_survives():
    source = "def get(value: list[int]) -> list[str]: return 'text'\n"
    function = _functions(source, False)["get"]
    assert function.args[0].annotation_contract
    assert isinstance(function.return_ty, ListType)
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        infer_module(parse_and_lift(source, "app.py", "app"))


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_guarded_declarations_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        PROGRAM, "True 42 A.OUT\nRecord T.List[str]\nunbound\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )
