"""A factory can return a subclass that imports the factory's own module.

https://docs.python.org/3.15/reference/compound_stmts.html#class-definitions
"""

import pytest

from pcc.frontends.python.pipeline_closed_world import _closed_world_module_dependencies
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.pipeline_exports import (
    _read_native_exports_wire_for_module,
    _write_native_exports_wire,
)
from pcc.frontends.python.type_infer import build_unique_external_class_preload, infer_module
from pcc.frontends.python.types import PyFrontendError
from tests.python import owned_regression_support
from tests.python.return_hint_support import hinted_functions

explicit_owned_runtime = owned_regression_support.explicit_owned_runtime


CORE = """from typing import Optional

def make() -> Optional['Parent']:
    from . import child
    return child.Child()

class Parent:
    def name(self):
        return "parent"
"""

MAIN = """from pkg import core, other

def run():
    obj = core.make()
    print(obj.name(), isinstance(obj, core.Parent), isinstance(obj, other.Parent))
    print(type(obj).__bases__[0] is core.Parent)

run()
"""


def _write(tmp_path, base):
    package = tmp_path / "pkg"
    package.mkdir()
    sources = {
        "pkg": "",
        "pkg.core": CORE,
        "pkg.other": "class Parent: pass\n",
        "pkg.child": f"from . import {base} as provider\nclass Child(provider.Parent): pass\n",
    }
    paths = []
    for name, source in sources.items():
        path = package / (name.partition(".")[2] or "__init__")
        path = path.with_suffix(".py")
        path.write_text(source)
        paths.append(str(path))
    return paths, list(sources)


def _infer(tmp_path, mode, base):
    paths, names = _write(tmp_path, base)
    parsed, exports, derived = build_closed_world_context(paths, names)
    preload = None
    if mode == "indexed":
        wire = str(tmp_path / "exports.indexed")
        _write_native_exports_wire(
            wire, exports, derived,
            module_dependencies=dict(_closed_world_module_dependencies(parsed, names, paths, names)),
        )
        exports, derived, preload, indexed = _read_native_exports_wire_for_module(wire, "pkg.core")
        assert indexed
    own = exports["pkg.core"]
    external = {key: value for key, value in exports.items() if key != "pkg.core"}
    assert external["pkg.child"]["Child"]["base_names"] == (f"pkg.{base}.Parent",)
    if mode == "preload":
        preload = build_unique_external_class_preload(external)
    return infer_module(
        parsed[1], external_exports=external, derived_class_map=derived,
        unique_external_class_preload=preload, own_exports=own,
    )


@pytest.mark.parametrize("mode", ["memory", "preload", "indexed"])
def test_the_excluded_module_still_owns_the_base(tmp_path, mode):
    module = _infer(tmp_path, mode, "core")
    make = next(s for s in module.body if getattr(s, "name", "") == "make")
    returned = make.body[-1].value.ty
    assert (returned.module, returned.name) == ("pkg.child", "Child")
    assert [(b.module, b.name) for b in returned.bases] == [("pkg.core", "Parent")]


@pytest.mark.parametrize("mode", ["memory", "preload", "indexed"])
def test_the_same_leaf_in_a_different_module_cannot_satisfy_the_hint(tmp_path, mode):
    assert hinted_functions(_infer(tmp_path, mode, "other"))


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_factory_identity_and_inherited_method_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    _write(tmp_path, "core")
    mode = request.node.callspec.params["python_program_compiler"]
    owned_regression_support.assert_owned_program(
        MAIN, "parent True False\nTrue\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )


MUTABLE = """class Parent:
    def label(self):
        return "first"

class Other:
    def label(self):
        return "second"

class Child(Parent):
    pass
"""

FACTORIES = """def make() -> Parent:
    return Child()

def assigned():
    item: Parent = Child()
    return item
"""

CHANGE = """def change():
    Child.__bases__ = (Other,)
"""


def _infer_mutable(tmp_path, same_module, source):
    inputs = {"model": MUTABLE}
    if same_module:
        inputs["model"] += source + CHANGE
    else:
        inputs["use"] = "from model import Child, Parent, Other\n" + source + CHANGE
    paths = []
    for name, text in inputs.items():
        path = tmp_path / (name + ".py")
        path.write_text(text)
        paths.append(str(path))
    parsed, exports, derived = build_closed_world_context(paths, list(inputs))
    assert exports["model"]["Child"]["runtime_layout"]
    assert not exports["model"]["Child"]["base_names"]
    assert not exports["model"]["Other"]["runtime_layout"]
    own = exports.pop(parsed[-1].name)
    return infer_module(parsed[-1], external_exports=exports, own_exports=own, derived_class_map=derived)


@pytest.mark.parametrize("same_module", [True, False])
def test_runtime_bases_leave_the_instance_in_its_own_layout(tmp_path, same_module):
    module = _infer_mutable(tmp_path, same_module, FACTORIES)
    assigned = next(s for s in module.body if getattr(s, "name", "") == "assigned")
    item = assigned.body[0].targets[0].ty
    assert (item.module, item.name) == ("model", "Child")
    assert not item.bases


@pytest.mark.parametrize("source, message", [
    ("__pcc_runtime_port__ = True\ndef f() -> Parent:\n    return Child()\n", "return type mismatch"),
    ("import pcc\n@pcc.valueclass\nclass Point:\n    x: int\ndef f() -> Point:\n    return Child()\n",
     "return type mismatch"),
])
def test_only_the_value_can_have_unknown_ancestry(tmp_path, source, message):
    with pytest.raises(PyFrontendError, match=message):
        _infer_mutable(tmp_path, False, source)


@pytest.mark.parametrize("annotation, value", (("Parent", "Other()"), ("Child", "Other()"), ("int", "Child()")))
def test_the_annotation_of_a_result_is_a_hint(tmp_path, annotation, value):
    module = _infer_mutable(tmp_path, False, f"def f() -> {annotation}:\n    return {value}\n")
    assert hinted_functions(module) == ["f"]


@pytest.mark.parametrize("annotation, value", (("Parent", "Other()"), ("float", "Child()")))
def test_the_annotation_of_a_variable_is_a_hint(tmp_path, annotation, value):
    _infer_mutable(tmp_path, False, f"def f():\n    item: {annotation} = {value}\n")


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_factory_calls_follow_reassigned_bases(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "model.py").write_text(MUTABLE)
    program = "from model import Child, Parent, Other\n" + FACTORIES + CHANGE + """
obj = make()
print(obj.label(), isinstance(obj, Parent), assigned().label())
change()
print(obj.label(), isinstance(obj, Parent), assigned().label())
print(type(obj) is Child, make().label(), isinstance(obj, Other))
"""
    mode = request.node.callspec.params["python_program_compiler"]
    owned_regression_support.assert_owned_program(
        program, "first True first\nsecond False second\nTrue second True\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )


CONTAINERS = """from typing import List as Items, NamedTuple

class Text(str):
    def identity(self) -> str:
        return self

class Names(Items[str]):
    pass

class Version(NamedTuple):
    major: int
    minor: int = 0

class Column:
    pass

class Heading(Column):
    pass
"""

CONSUMER = """from models import Column, Heading, Names, Text, Version

def replace(cls, bases):
    cls.__bases__ = bases

def text() -> str:
    return Text("ok")

def items() -> list[str]:
    return Names(["hi"])

def version() -> tuple[int, int]:
    return Version(2)

def columns() -> tuple[Column, ...]:
    result: tuple[Column, ...] = (Heading(),)
    return result
"""


@pytest.mark.parametrize("mode", ["memory", "indexed"])
def test_runtime_base_hints_survive_the_export_without_a_layout(tmp_path, mode):
    names = ["models", "consumer"]
    paths = [str(tmp_path / (name + ".py")) for name in names]
    (tmp_path / "models.py").write_text(CONTAINERS)
    (tmp_path / "consumer.py").write_text(CONSUMER)
    modules, exports, derived = build_closed_world_context(paths, names)
    assert exports["models"]["Text"]["runtime_layout"]
    assert not exports["models"]["Text"]["base_names"]
    infer_module(modules[0], own_exports=exports["models"])
    if mode == "indexed":
        wire = str(tmp_path / "types.indexed")
        _write_native_exports_wire(
            wire, exports, derived,
            module_dependencies=dict(_closed_world_module_dependencies(modules, names, paths, names)),
        )
        exports, derived, _, indexed = _read_native_exports_wire_for_module(wire, "consumer")
        assert indexed
    own = exports.pop("consumer")
    typed = infer_module(modules[1], external_exports=exports, own_exports=own, derived_class_map=derived)
    text = next(s for s in typed.body if getattr(s, "name", "") == "text")
    assert text.body[-1].value.ty.name == "Text"
    assert not text.body[-1].value.ty.bases


@pytest.mark.parametrize("definition", [
    "class Text: pass",
    "class str: pass\nclass Text(str): pass",
    "class Text(bytes): pass",
    "from unrelated import str\nclass Text(str): pass",
])
def test_unknown_bases_alone_cannot_satisfy_a_builtin_hint(tmp_path, definition):
    path = tmp_path / "models.py"
    source = definition + """
def change(cls, bases):
    cls.__bases__ = bases
def value() -> str:
    return Text()
"""
    path.write_text(source)
    modules, exports, _ = build_closed_world_context([str(path)], ["models"])
    assert hinted_functions(infer_module(modules[0], own_exports=exports["models"]))


def test_a_subscripted_local_base_keeps_its_resolved_origin(tmp_path):
    source = """from typing import Generic, TypeVar
T = TypeVar("T")
class Base(Generic[T]): pass
class Leaf(Base[int]): pass
def make() -> Base:
    return Leaf()
"""
    path = tmp_path / "generic.py"
    path.write_text(source)
    modules, exports, _ = build_closed_world_context([str(path)], ["generic"])
    assert exports["generic"]["Leaf"]["base_names"] == ("Base",)
    typed = infer_module(modules[0], own_exports=exports["generic"])
    assert typed.body[-1].body[-1].value.ty.bases[0].name == "Base"


def test_custom_subscription_cannot_restore_a_replaced_base(tmp_path):
    path = tmp_path / "factory.py"
    path.write_text("""class Actual: pass
class Template:
    def __class_getitem__(cls, key):
        return Actual
class Object(Template[int]): pass
def create():
    return Object()
""")
    modules, exports, _ = build_closed_world_context([str(path)], ["factory"])
    typed = infer_module(modules[0], own_exports=exports["factory"])
    assert not typed.body[-1].body[-1].value.ty.bases


def test_standalone_annotation_bases_do_not_require_a_worker_table():
    from pcc.frontends.python.py_lift import parse_and_lift

    source = CONTAINERS + """
def names() -> list[str]:
    return Names(["hello"])
def version() -> tuple[int, int]:
    return Version(2)
"""
    module = infer_module(parse_and_lift(source, "models.py", "models"))
    assert module.body[-2].body[-1].value.ty.name == "Names"
    assert module.body[-1].body[-1].value.ty.name == "Version"


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_runtime_builtin_bases_and_nested_results_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "models.py").write_text(CONTAINERS)
    program = CONSUMER + """
value = text()
print(value, type(value) is Text, value.identity() is value)
print(items()[0], type(items()) is Names)
print(version().major, version()[1], type(version()) is Version)
print(isinstance(columns()[0], Column))
"""
    mode = request.node.callspec.params["python_program_compiler"]
    owned_regression_support.assert_owned_program(
        program, "ok True True\nhi True\n2 0 True\nTrue\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )


GUARDED_MODEL = """class Element:
    pass

class Text(str, Element):
    pass
"""

GUARDED_READ = """def reroute(cls, bases):
    cls.__bases__ = bases

def content(nodes: list[Element]) -> str:
    item = nodes[0]
    if isinstance(item, Text):
        return item
    return None
"""


def _infer_guard(tmp_path, model, reader, separate):
    sources = {"shapes": model}
    if separate:
        sources["reader"] = "from shapes import Element, Text\n" + reader
    else:
        sources["shapes"] += reader
    paths = []
    for name, text in sources.items():
        path = tmp_path / (name + ".py")
        path.write_text(text)
        paths.append(str(path))
    modules, exports, derived = build_closed_world_context(paths, list(sources))
    own = exports.pop(modules[-1].name)
    return infer_module(modules[-1], external_exports=exports, own_exports=own, derived_class_map=derived)


@pytest.mark.parametrize("separate", [False, True])
def test_successful_guard_keeps_an_instance_with_open_bases(tmp_path, separate):
    typed = _infer_guard(tmp_path, GUARDED_MODEL, GUARDED_READ, separate)
    read = next(s for s in typed.body if getattr(s, "name", "") == "content")
    value = read.body[1].body[0].value.ty
    assert (value.module, value.name, value.bases) == ("shapes", "Text", ())
    assert read.body[0].targets[0].ty.name == "Element"


@pytest.mark.parametrize("reader", [
    GUARDED_READ.replace("-> str", "-> bytes"),
    GUARDED_READ.replace("return None", "return item"),
    GUARDED_READ.replace("def content(", "def content(isinstance, "),
])
def test_open_bases_do_not_replace_a_negative_or_shadowed_guard(tmp_path, reader):
    assert hinted_functions(_infer_guard(tmp_path, GUARDED_MODEL, reader, False))


def test_check_against_an_open_parent_keeps_a_known_subclass(tmp_path):
    model = GUARDED_MODEL + "class Special(Text): pass\n"
    read = GUARDED_READ.replace("list[Element]", "list[Special]").replace("-> str", "-> Special")
    typed = _infer_guard(tmp_path, model, read.replace("cls.__bases__", "Text.__bases__"), False)
    assert typed.body[-1].body[1].body[0].value.ty.name == "Special"


def test_a_metaclass_can_accept_an_unrelated_object(tmp_path):
    model = "class Meta(type): pass\n" + GUARDED_MODEL.replace("str, Element", "str, Element, metaclass=Meta")
    assert hinted_functions(_infer_guard(tmp_path, model, GUARDED_READ, False)) == ["content"]


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_runtime_guard_preserves_the_original_object(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    (tmp_path / "shapes.py").write_text(GUARDED_MODEL)
    program = "from shapes import Element, Text\n" + GUARDED_READ + """
item = Text("word")
print(content([item]) is item, content([Element()]) is None)
print(isinstance(item, Element), type(content([item])) is Text)
"""
    owned_regression_support.assert_owned_program(
        program, "True True\nTrue True\n", tmp_path, python_program_compiler,
        request.node.callspec.params["python_program_compiler"], explicit_owned_runtime, capfd,
        provenance_probe="2",
    )
