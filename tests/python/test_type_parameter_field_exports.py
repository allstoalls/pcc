"""A type parameter stays a live annotation without naming a class layout.

https://docs.python.org/3.15/library/typing.html#typing.TypeVar
"""

import pytest

from pcc.frontends.python.pipeline_closed_world import _closed_world_shallow_lift_module
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.py_ast import ClassType, DynType, FuncDef
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.py_parse import parse
from pcc.frontends.python.type_infer import infer_module
from pcc.frontends.python.types import PyFrontendError
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


PROVIDER = """import typing as T
Symbol = T.TypeVar("Symbol", int, str, bool)

class Node(T.Generic[Symbol]):
    value: Symbol
    def __init__(self, value: Symbol):
        self.value = value

class Text(Node[str]):
    pass

class Number(Node[int]):
    pass
"""

MAIN = """from nodes import Node, Text, Number, Symbol
import typing as T

def read(node: Text) -> str:
    return node.value

def choose(node) -> str:
    if isinstance(node, Text):
        return node.value
    return "other"

def main():
    text = Text("ok")
    number = Number(42)
    print(Node.__annotations__["value"] is Symbol, T.get_args(Text.__orig_bases__[0]) == (str,))
    print(read(text), choose(text), choose(number), number.value, type(number.value).__name__)

main()
"""


def _signature(source, shallow):
    if shallow:
        module = _closed_world_shallow_lift_module(parse(source, "item.py"), "item.py", "item")
    else:
        module = parse_and_lift(source, "item.py", "item")
    return next(stmt for stmt in module.body if isinstance(stmt, FuncDef) and stmt.name == "identity")


@pytest.mark.parametrize("shallow", [False, True])
@pytest.mark.parametrize("prefix,factory", [
    ("from typing import TypeVar", "TypeVar"),
    ("from typing import ParamSpec as make", "make"),
    ("import typing as T", "T.TypeVarTuple"),
    ("import typing_extensions as te", "te.TypeVar"),
    ("from typing_extensions import TypeVar as Var", "Var"),
])
def test_only_imported_factories_declare_parameters(prefix, factory, shallow):
    source = f'{prefix}\nSymbol = {factory}("Symbol")\ndef identity(x: Symbol) -> "Symbol": return x\n'
    fn = _signature(source, shallow)
    assert isinstance(fn.args[0].annotation, DynType)
    assert isinstance(fn.return_ty, DynType)


@pytest.mark.parametrize("prefix", [
    "from custom import TypeVar\nSymbol = TypeVar('Symbol')",
    "from typing import List as TypeVar\nSymbol = TypeVar()",
    "Symbol = T.TypeVar('Symbol')\nimport typing as T",
    "import typing as T\nT = other\nSymbol = T.TypeVar('Symbol')",
    "import typing as T\nT.TypeVar = custom\nSymbol = T.TypeVar('Symbol')",
    "from typing import TypeVar\nfrom custom import *\nSymbol = TypeVar('Symbol')",
    "from typing import TypeVar\nSymbol = TypeVar('Symbol')\nfrom custom import *",
    "from typing import TypeVar\nSymbol = TypeVar('Symbol')\nclass Symbol: pass",
])
def test_user_bindings_do_not_acquire_parameter_semantics(prefix):
    for shallow in (False, True):
        fn = _signature(prefix + '\ndef identity(x: Symbol) -> "Symbol": return x\n', shallow)
        assert isinstance(fn.args[0].annotation, ClassType)
        assert isinstance(fn.return_ty, ClassType)
        assert fn.return_ty.name == "Symbol"


@pytest.mark.parametrize("shallow", [False, True])
@pytest.mark.parametrize("nominal", [False, True])
def test_importer_sees_the_actual_inherited_field_contract(tmp_path, shallow, nominal):
    provider = PROVIDER
    if nominal:
        provider = """class Symbol: pass
class Node:
    value: Symbol
    def __init__(self, value: Symbol):
        self.value = value
class Text(Node): pass
class Number(Node): pass
"""
    paths = [tmp_path / "nodes.py", tmp_path / "main.py"]
    paths[0].write_text(provider)
    paths[1].write_text(MAIN)
    modules, exports, derived = build_closed_world_context(
        [str(path) for path in paths], ["nodes", "main"], lift_indices=[1] if shallow else None,
    )
    for name in ("Node", "Text", "Number"):
        value = dict(exports["nodes"][name]["field_types"])["value"]
        if nominal:
            assert value[:2] == ("class", "Symbol")
        else:
            assert value == ("dyn",)

    def infer_reader():
        infer_module(modules[1], external_exports={"nodes": exports["nodes"]},
                     derived_class_map=derived, own_exports=exports["main"])

    if nominal:
        with pytest.raises(PyFrontendError, match="return type mismatch: expected 'str', got 'Symbol'"):
            infer_reader()
    else:
        infer_reader()


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_generic_field_and_runtime_annotation_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "nodes.py").write_text(PROVIDER)
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        MAIN, "True True\nok ok other 42 int\n", tmp_path, python_program_compiler, mode,
        explicit_owned_runtime, capfd, provenance_probe="2",
    )
