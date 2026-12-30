"""An ordinary return annotation is metadata, not proof of a void result.

https://docs.python.org/3.15/reference/simple_stmts.html#the-return-statement
https://docs.python.org/3.15/reference/compound_stmts.html#function-definitions
"""

import pytest

from pcc.frontends.python.pipeline_closed_world import _closed_world_shallow_lift_module
from pcc.frontends.python.py_ast import ClassDef, ClassType, DynType, FuncDef, NoneType
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.py_parse import parse
from pcc.frontends.python.type_infer import infer_module
from pcc.frontends.python.types import PyFrontendError
from tests.python import owned_regression_support

explicit_owned_runtime = owned_regression_support.explicit_owned_runtime

PROVIDER = """from __future__ import annotations

class Item:
    def __init__(self, name):
        self.name = name

def wrap(fn):
    def wrapped(self, x):
        return fn(self, x)
    return wrapped

class Batch:
    @wrap
    def decorated(self, x) -> Item:
        items = []
        items.append(x)
        return items

    def many(self, x) -> Item:
        items = []
        items.append(x)
        return items

    def put(self, x) -> None:
        self.item = x
        if x is not None:
            return self.item

    def reset(self) -> None:
        self.item = None
        return None

def pass_on(x) -> None:
    return x

def collect(item) -> Item:
    return [item]
"""

MAIN = """from provider import Batch, Item, pass_on, collect

def main():
    x = Item("ready")
    b = Batch()
    print(b.many(x)[0] is x, b.decorated(x)[0] is x, collect(x)[0] is x)
    print(pass_on(x) is x, b.put(x) is x, b.item is x, b.reset(), b.item)
    print(pass_on.__annotations__["return"], collect.__annotations__["return"])

main()
"""


def _module(source, shallow):
    if shallow:
        return _closed_world_shallow_lift_module(parse(source, "provider.py"), "provider.py", "provider")
    return parse_and_lift(source, "provider.py", "provider")


@pytest.mark.parametrize("shallow", [False, True])
def test_returns_are_seen_in_full_and_signature_only_lifts(shallow):
    module = _module(PROVIDER, shallow)
    batch = next(s for s in module.body if isinstance(s, ClassDef) and s.name == "Batch")
    functions = {s.name: s for s in (*module.body, *batch.body) if isinstance(s, FuncDef)}
    for name in ["pass_on", "collect", "put", "many", "decorated" if shallow else "__pcc_decorated__decorated"]:
        assert functions[name].has_return_annotation
        assert isinstance(functions[name].return_ty, DynType)
    assert isinstance(functions["reset"].return_ty, NoneType)
    if not shallow:
        infer_module(module)


@pytest.mark.parametrize("shallow", [False, True])
def test_importers_use_the_same_value_and_void_conventions(tmp_path, shallow):
    from pcc.frontends.python.pipeline_context import build_closed_world_context

    path = tmp_path / "provider.py"
    path.write_text(PROVIDER)
    _, exports, _ = build_closed_world_context([str(path)], ["provider"], lift_indices=[] if shallow else None)
    functions = exports["provider"]
    methods = {info["name"]: info for info in functions["Batch"]["methods"]}
    for info in [functions["pass_on"], functions["collect"], methods["put"], methods["many"]]:
        assert info["returns_none"] is False
        assert info["return_ty"] == ("dyn",)
    assert methods["reset"]["returns_none"] is True


@pytest.mark.parametrize("display", ["[]", "()", "{}", "{1}"])
def test_container_locals_reach_the_return_through_conditional_suites(display):
    source = f"""class Item: pass
def make(flag) -> Item:
    try:
        if flag:
            value = {display}
            return value
    finally:
        pass
    return Item()
"""
    assert isinstance(_module(source, True).body[-1].return_ty, DynType)


def test_an_inner_return_cannot_change_the_outer_abi():
    source = """def outer() -> None:
    def inner():
        return 1
    class C:
        def get(self):
            return 2
    return
"""
    assert isinstance(_module(source, True).body[-1].return_ty, NoneType)


def test_a_rebound_container_local_does_not_erase_a_nominal_error():
    source = """class Item: pass
class Other: pass
def make() -> Item:
    value = []
    value = Other()
    return value
"""
    module = _module(source, False)
    assert isinstance(module.body[-1].return_ty, ClassType)
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        infer_module(module)


FACTORY = """from __future__ import annotations

class Event:
    pass

class Detail(Event):
    pass

def read(value: Event) -> Event:
    return value

def detail(value: Event) -> Detail:
    return read(value)  # type: ignore
"""


@pytest.mark.parametrize("shallow", [False, True])
@pytest.mark.parametrize("result", [
    "return read(value)  # type: ignore",
    "return read(value)  # type: ignore[return-value]",
    "return (\n        read(value)\n    )  # type: ignore[arg-type, return-value]  # intentional",
    "if value:\n        return read(value)  # type: ignore\n    return read(value)  # type: ignore",
])
def test_ignored_nominal_factory_results_keep_the_runtime_object(tmp_path, result, shallow):
    """https://typing.python.org/en/latest/spec/directives.html#type-ignore-comments"""
    from pcc.frontends.python.pipeline_context import build_closed_world_context

    path = tmp_path / "provider.py"
    path.write_text(FACTORY.replace("return read(value)  # type: ignore", result))
    module = _module(path.read_text(), shallow)
    if not shallow:
        infer_module(module)
    assert isinstance(module.body[-1].return_ty, DynType)
    assert module.body[-1].has_return_annotation
    _, exports, _ = build_closed_world_context([str(path)], ["provider"], lift_indices=[] if shallow else None)
    assert exports["provider"]["detail"]["return_ty"] == ("dyn",)


@pytest.mark.parametrize("result", [
    "return read(value)",
    "return read(value)  # type: ignore[arg-type]",
    "return read(value)  # type: ignored",
    "return read(value)  # not a directive: # type: ignore",
    "return read(value) if '# type: ignore' else read(value)",
    "# type: ignore\n    return read(value)",
    "def inner():\n        return value  # type: ignore\n    return read(value)",
    "if value:\n        return read(value)  # type: ignore\n    return Event()",
])
def test_only_return_directives_on_the_functions_own_value_paths_count(result):
    module = _module(FACTORY.replace("return read(value)  # type: ignore", result), False)
    assert isinstance(module.body[-1].return_ty, ClassType)
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        infer_module(module)


def test_return_directives_cannot_change_a_native_result_contract():
    source = """from pcc.extern import c_rawptr as Handle
def pointer(value) -> Handle:
    return value  # type: ignore
"""
    assert isinstance(_module(source, False).body[-1].return_ty, ClassType)


RESULTS = """from __future__ import annotations

def packet(value) -> float:
    return (value,)

def collect(value) -> int:
    data = [value]
    return data

def maybe(flag) -> bool:
    if not flag:
        return
    return True

def measure(flag) -> float:
    return None

def sentinel() -> bytes:
    return False  # type: ignore[return-value]

def label(flag) -> str:
    if not flag:
        return
    return "ok"

def parse(value: str | None) -> tuple[float, ...] | None:
    if value is None:
        return value
    return (float(value),)

def fallback(value: str | None) -> str:
    if value is None:
        value = "empty"
    return value
"""


@pytest.mark.parametrize("shallow", [False, True])
def test_scalar_hints_cannot_unbox_explicit_containers_or_absent_values(tmp_path, shallow):
    from pcc.frontends.python.pipeline_context import build_closed_world_context

    path = tmp_path / "provider.py"
    path.write_text(RESULTS)
    parsed, exports, _ = build_closed_world_context(
        [str(path)], ["provider"], lift_indices=[] if shallow else None,
    )
    functions = {s.name: s for s in parsed[0].body if isinstance(s, FuncDef)}
    for name in ("packet", "collect", "maybe", "measure", "sentinel"):
        assert isinstance(functions[name].return_ty, DynType)
        assert functions[name].has_return_annotation
        assert exports["provider"][name]["return_ty"] == ("dyn",)
    if not shallow:
        infer_module(parsed[0])


@pytest.mark.parametrize("body", [
    "def f(value) -> float:\n    return value  # type: ignore\n",
    "from pcc import i64\ndef f() -> i64:\n    return (1,)\n",
    "from pcc.extern import c_abi_export\n@c_abi_export('f')\ndef f() -> float:\n    return (1,)\n",
    "__pcc_runtime_port__ = True\ndef f() -> float:\n    return (1,)\n",
    "def f() -> float:\n    def inner():\n        return (1,)\n    return 1.0\n",
])
def test_proven_scalar_and_explicit_abi_results_stay_typed(body):
    for shallow in (False, True):
        assert not isinstance(_module(body, shallow).body[-1].return_ty, DynType)


@pytest.mark.parametrize("source", [
    "def f() -> str:\n    return 3\n",
    "def f(value: str) -> tuple[int]:\n    if value is not None:\n        return value\n",
    "def f(value: str) -> tuple[int]:\n    if value is None:\n        value = 'x'\n        return value\n",
])
def test_only_the_none_arm_can_return_the_guarded_name(source):
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        infer_module(_module(source, False))


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_actual_results_cross_a_typed_module_boundary(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "provider.py").write_text(RESULTS)
    program = """from provider import packet, collect, maybe, measure, sentinel, label, parse, fallback
item = object()
print(packet(item)[0] is item, collect(item)[0] is item)
print(maybe(False) is None, maybe(True) is True, sentinel() is False)
print(label(False) is None, label(True), parse(None) is None, parse("2.5"))
print(packet.__annotations__["return"], maybe.__annotations__["return"])
print(measure(False) is None, fallback(None), fallback("present"))
"""
    mode = request.node.callspec.params["python_program_compiler"]
    owned_regression_support.assert_owned_program(
        program, "True True\nTrue True True\nTrue ok True (2.5,)\nfloat bool\nTrue empty present\n",
        tmp_path, python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_ignored_factory_preserves_identity_and_annotations(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "provider.py").write_text(FACTORY)
    program = """from provider import Event, Detail, detail

def main():
    first = Event()
    second = Detail()
    print(detail(first) is first, detail(second) is second)
    print(type(detail(first)).__name__, detail.__annotations__["return"])

main()
"""
    owned_regression_support.assert_owned_program(
        program, "True True\nEvent Detail\n", tmp_path, python_program_compiler,
        request.node.callspec.params["python_program_compiler"], explicit_owned_runtime, capfd,
        provenance_probe="2",
    )


@pytest.mark.parametrize("shallow", [False, True])
def test_only_explicit_native_declarations_keep_their_native_result(shallow):
    source = """from pcc.extern import c_rawptr as Handle, c_abi_export
@c_abi_export("sink")
def foreign(x) -> None:
    return x

def invalid() -> Handle:
    return []

def ordinary(x) -> None:
    return x
"""
    module = _module(source, shallow)
    functions = {s.name: s.return_ty for s in module.body if isinstance(s, FuncDef)}
    assert isinstance(functions["foreign"], NoneType)
    assert isinstance(functions["invalid"], ClassType)
    assert isinstance(functions["ordinary"], DynType)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_return_values_cross_a_module_boundary(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "provider.py").write_text(PROVIDER)
    mode = request.node.callspec.params["python_program_compiler"]
    owned_regression_support.assert_owned_program(
        MAIN, "True True True\nTrue True True None None\nNone Item\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )
