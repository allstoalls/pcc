"""Live property reads, including replacements of annotated getters."""
from __future__ import annotations

import ast
from pathlib import Path
from types import MethodType, SimpleNamespace

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)


ROOT = Path(__file__).resolve().parents[2]
LOWERING = ROOT / "pcc/frontends/python/codegen/attr_load_lowering.py"
CLASS_GEN = ROOT / "pcc/frontends/python/codegen/class_gen.py"
CLASS_MODEL = ROOT / "pcc/frontends/python/codegen/class_model_lowering.py"
SOURCE = ROOT / "tests/fixtures/native/property_lookup_live.py"
TYPED_SOURCE = ROOT / "tests/fixtures/native/property_lookup_typed.py"


class Name:
    def __init__(self, ident):
        self.ident = ident


class DynType:
    pass


class RawPointerType:
    pass


class ValueArrayType:
    pass


def _function(path, name, namespace):
    tree = ast.parse(path.read_text())
    matches = [node for node in ast.walk(tree)
               if isinstance(node, ast.FunctionDef) and node.name == name]
    assert len(matches) == 1
    node = matches[0]
    node.decorator_list = []
    module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    exec(compile(module, str(path), "exec"), namespace)
    return namespace[name]


def _lookup_branch(source, route):
    """Execute complete receiver selection, rather than only its final guard."""
    tree = ast.parse(source)
    mixin = next(node for node in tree.body
                 if isinstance(node, ast.ClassDef)
                 and node.name == "AttrLoadLoweringMixin")
    emit = next(node for node in mixin.body
                if isinstance(node, ast.FunctionDef) and node.name == "_emit_attr")
    owner_name = "info" if route == "hinted" else "info_p"
    matches = []
    for node in emit.body:
        if not isinstance(node, ast.If):
            continue
        selected = [child for child in ast.walk(node)
                    if isinstance(child, ast.Assign)
                    and len(child.targets) == 1
                    and isinstance(child.targets[0], ast.Name)
                    and child.targets[0].id == owner_name
                    and isinstance(child.value, ast.Call)
                    and isinstance(child.value.func, ast.Attribute)
                    and child.value.func.attr == "_resolve_property_mro"]
        if selected:
            matches.append(node)
    assert len(matches) == 1
    function = ast.parse("def probe(self, expr):\n    pass\n").body[0]
    prefix = []
    if route == "self":
        prefix = [node for node in emit.body
                  if isinstance(node, ast.Assign)
                  and ast.unparse(node) == "current_class = self.current_class"]
        assert len(prefix) == 1
    # The name is not private, so it is not mangled.
    prefix = ast.parse("runtime_attr_name = expr.name").body + prefix
    function.body = prefix + matches + ast.parse(
        "raise AssertionError('property route did not return')").body
    module = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))
    namespace = {"Name": Name, "DynType": DynType}
    exec(compile(module, str(LOWERING), "exec"), namespace)
    return namespace["probe"]


def test_property_presence_shares_one_live_walk_without_changing_accessor_order():
    from pcc.frontends.python.codegen.class_model_lowering import ClassModelLoweringMixin
    from pcc.frontends.python.py_ast import Name as BaseName

    reads = []

    class Classes(dict):
        def get(self, key):
            reads.append(key)
            return super().get(key)

    def entry(*bases):
        return SimpleNamespace(
            bases_ast=tuple(BaseName(None, None, name) for name in bases),
            properties={}, property_setters={}, property_deleters={}, class_attrs={},
        )

    classes = Classes(Child=entry("Left", "Right"), Left=entry("Root"),
                      Right=entry("Root"), Root=entry("Child"))
    model = ClassModelLoweringMixin()
    model.class_lowering = SimpleNamespace(classes=classes)
    assert not model._class_has_property("Child", "x")
    assert reads == ["Child", "Left", "Right", "Root"]
    classes["Root"].properties["x"] = object()
    classes["Left"].property_setters["x"] = object()
    classes["Right"].property_deleters["x"] = object()
    assert model._class_has_property("Child", "x")
    assert model._resolve_property_mro("Child", "x") is classes["Root"]
    assert model._resolve_property_setter_mro("Child", "x") is classes["Left"]
    assert model._resolve_property_deleter_mro("Child", "x") is classes["Right"]
    classes["Root"].class_attrs["x"] = object()
    assert model._resolve_class_attr_mro("Child", "x") is classes["Root"]
    classes["Right"].properties["x"] = object()
    assert model._resolve_property_mro("Child", "x") is classes["Right"]
    classes["Child"].bases_ast = ()
    assert not model._class_has_property("Child", "x")


@pytest.mark.parametrize("depth", [2, 8, 32])
def test_repeated_diamonds_visit_each_base_edge_a_bounded_number_of_times(depth):
    from pcc.frontends.python.codegen.class_gen import ClassInfo, ClassLowering
    from pcc.frontends.python.py_ast import Name as BaseName

    class Registry(dict):
        reads = 0

        def get(self, name, default=None):
            self.reads += 1
            # Fail early if the traversal starts expanding all paths again.
            assert self.reads <= 8 * depth
            return super().get(name, default)

    lower = ClassLowering(SimpleNamespace(
        ast_module=SimpleNamespace(name="local"), _native_module_exports={},
    ))
    lower.classes = Registry()

    def entry(name, *parents):
        bases = tuple(BaseName(None, None, base.name) for base in parents)
        info = ClassInfo(name, None, bases)
        lower.classes[name] = info
        return info

    root = current = entry("Root")
    for i in range(depth):
        left = entry("Left" + str(i), current)
        right = entry("Right" + str(i), current)
        current = entry("Pair" + str(i), left, right)
    assert lower.lookup_class_attr(current, "key") is None
    lower.classes.reads = 0
    assert lower.declared_field_index(current, "key") is None
    lower.classes.reads = 0
    assert not lower._derives_from(current, "Missing")
    lower.classes.reads = 0
    root.field_names = ("other", "key")
    right.field_names = ("key",)
    assert lower.declared_field_index(current, "key") == 1
    lower.classes.reads = 0
    root.class_attrs["key"] = (object(), object())
    assert lower.lookup_class_attr(current, "key") is root.class_attrs["key"]


def test_export_fallback_follows_each_local_base_before_its_next_sibling():
    from pcc.frontends.python.codegen.class_gen import ClassInfo, ClassLowering
    from pcc.frontends.python.py_ast import Name as BaseName

    exports = {"Left": {"kind": "class", "field_names": ("a", "b", "field")}}
    lower = ClassLowering(SimpleNamespace(
        ast_module=SimpleNamespace(name="local"), _native_module_exports={"remote": exports},
    ))
    left = ClassInfo("Left", None, ())
    right = ClassInfo("Right", None, ())
    child = ClassInfo("Child", None, (BaseName(None, None, "Left"), BaseName(None, None, "Right")))
    lower.classes.update(Left=left, Right=right, Child=child)
    child.owning_module = "remote"
    right.field_names = ("field",)
    assert lower.declared_field_index(child, "field") == 2
    left.field_names = ("a", "field")
    assert lower.declared_field_index(child, "field") == 1
    left.bases_ast = (BaseName(None, None, "Child"),)
    assert lower.declared_field_index(child, "absent") is None
    assert lower.lookup_class_attr(child, "absent") is None
    assert not lower._derives_from(child, "absent")


@pytest.mark.parametrize("width", [8, 32, 128])
def test_inference_deduplicates_qualified_bases_in_declaration_order(width):
    from pcc.frontends.python.py_ast import ClassType
    from pcc.frontends.python.type_infer import _class_mro_list

    comparisons = []

    class CountedName(str):
        __hash__ = str.__hash__

        def __eq__(self, other):
            comparisons.append(1)
            return super().__eq__(other)

    shared = ClassType("Shared", "a")
    other = ClassType("Shared", "b")
    siblings = tuple(ClassType(CountedName(str(i)), "a", bases=(shared,)) for i in range(width))
    top = ClassType("Top", "a", bases=siblings + (other,))
    order = _class_mro_list(top)
    assert len(comparisons) <= 2 * width
    assert order == [top, *siblings, other, shared]


@pytest.mark.parametrize("size", [8, 32, 128])
def test_attribute_misses_skip_unrelated_container_walks_and_keep_live_bases(size):
    from pcc.frontends.python.codegen.class_gen import ClassInfo, ClassLowering
    from pcc.frontends.python.py_ast import Name as BaseName

    visited = []

    class Lowering(ClassLowering):
        def _class_ancestor_names(self, info):
            visited.append(info.name)
            return super()._class_ancestor_names(info)

    host = SimpleNamespace(_native_module_exports={})
    lower = Lowering(host)
    bases = tuple(BaseName(None, None, "Base" + str(i)) for i in range(size))
    child = ClassInfo("Child", None, bases)
    for base in bases:
        lower.classes[base.ident] = ClassInfo(base.ident, None, ())
    assert lower.lookup_class_attr(child, "field") is None
    assert visited == []
    leaf = lower.classes[bases[0].ident]
    token = (object(), object())
    leaf.class_attrs["field"] = token
    assert lower.lookup_class_attr(child, "field") is token
    assert visited == []
    leaf.owning_module = "external"
    export = {"kind": "class", "base_names": ("list",)}
    host._native_module_exports["external"] = {leaf.name: export}
    assert lower.lookup_class_attr(child, "append")[0] is None
    assert visited == [leaf.name]
    assert lower.lookup_class_attr(child, "discard") is None
    export["base_names"] = ("set",)
    assert lower.lookup_class_attr(child, "discard")[0] is None
    assert lower.lookup_class_attr(child, "append") is None
    export["base_names"] = ("dict",)
    assert lower.lookup_class_attr(child, "keys")[0] is None


def test_metaclass_index_tracks_unresolved_and_inherited_layouts():
    from pcc.frontends.python.codegen.class_gen import _classgen_has_dynamic_field_layout
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    source = """class Plain:
    pass
class Base(metaclass=select_meta()):
    pass
class Child(Base):
    pass
"""
    module = infer_module(parse_and_lift(source, "classes.py", "classes"))
    host = L1CodeGen(module, ir_scaffold_mode="on")
    lower = host.class_lowering
    plain, base, child = [lower.declare_class(cd) for cd in module.body]
    assert base.metaclass_name is None
    assert base.calls_metaclass
    assert lower._metaclass_declarations == {"Base"}
    assert _classgen_has_dynamic_field_layout(lower, base)
    assert _classgen_has_dynamic_field_layout(lower, child)
    assert not _classgen_has_dynamic_field_layout(lower, plain)
    # Export metadata stays live. Only explicit source declarations are indexed.
    host._native_module_exports = {"classes": {"Plain": {"dynamic_field_layout": True}}}
    assert _classgen_has_dynamic_field_layout(lower, plain)
    # A cycle and aliases of the same declaration cannot hide a later base.
    from pcc.frontends.python.py_ast import Name as BaseName

    lower.classes["Alias"] = child
    base.bases_ast = (BaseName(None, None, "Alias"), BaseName(None, None, "Plain"))
    lower._metaclass_declarations.clear()
    base.calls_metaclass = False
    assert _classgen_has_dynamic_field_layout(lower, child)
    host._native_module_exports.clear()
    assert not _classgen_has_dynamic_field_layout(lower, child)


def _exercise_lookup(source, route, receiver_kind, result_kind="dyn"):
    events = []
    # The getter stands in for the declared accessor's function: property
    # calls it with exactly the receiver.
    receiver, selected = object(), object()
    getter = SimpleNamespace(args=(object(),))
    result_ty = DynType() if result_kind == "dyn" else object()
    if result_kind == "raw":
        result_ty = RawPointerType()
    expr = SimpleNamespace(obj=Name("record" if route == "hinted" else "self"),
                           name="value", ty=result_ty)

    def info(name, bases, properties):
        return SimpleNamespace(
            name=name, bases_ast=bases, properties=properties,
            valueclass=False, metaclass_name=None, expanded_cd=None,
            owning_module=None, export_class_name=name,
            enum_members={}, enum_string_members={}, class_attrs={},
            calls_metaclass=False,
        )

    base = info("Base", (), {"value": getter})
    child = info("Child", (Name("Base"),), {})
    parent = SimpleNamespace(
        _receiver_class_is_proven=lambda receiver: True,
        ast_module=SimpleNamespace(name="property_routes", body=()),
        _native_module_exports={}, _runtime_port_module=False,
        _freestanding_module=False,
        _is_valueclass_payload_type=lambda ty: getattr(ty, "valueclass", False),
    )
    if receiver_kind == "metaclass":
        child.metaclass_name = "Meta"
    elif receiver_kind == "dynamic_layout":
        parent._native_module_exports = {
            "property_routes": {"Child": {"dynamic_field_layout": True}}}
    elif receiver_kind == "valueclass":
        child.valueclass = True
    elif receiver_kind == "runtime":
        parent._runtime_port_module = True
    else:
        assert receiver_kind == "ordinary"
    lower = SimpleNamespace(
        parent=parent, classes={"Base": base, "Child": child}, _class_defs=[],
        lookup_class_attr=lambda owner, name: owner.class_attrs.get(name),
    )
    namespace = {
        "Name": Name, "RawPointerType": RawPointerType,
        "ValueArrayType": ValueArrayType, "_is_ast_node": isinstance,
    }
    _function(CLASS_GEN, "_classgen_has_dynamic_field_layout", namespace)
    classify = _function(CLASS_GEN, "uses_live_class_attribute", namespace)
    _function(CLASS_MODEL, "_declared_member_owner", namespace)
    resolve = _function(CLASS_MODEL, "_resolve_property_mro", namespace)
    takes_protocol_args = _function(
        CLASS_MODEL, "_property_accessor_takes_protocol_args", namespace,
    )
    accessor_definition = _function(CLASS_MODEL, "_property_accessor_definition", namespace)

    def actual_classification(actual, name, value_ty):
        events.append(("classify", actual.name))
        return classify(lower, actual, name, value_ty)

    def live_lookup(actual):
        assert actual is expr
        events.append(("live lookup", "Child"))
        return selected

    def direct(function, arguments, name):
        assert function is getter and arguments == [receiver]
        events.append(("direct getter", "Base"))
        return selected

    lower.uses_live_class_attribute = actual_classification
    lower.emit_live_class_attribute = live_lookup
    parent.class_lowering = lower
    parent.env_class_hint = {"record": "Child"}
    parent.current_class = child
    # env entries are (slot, llvm type, declared type); a DynType self is a
    # lambda capture with no proven layout, so the method receiver is typed.
    parent.env = {"self": (object(), object(), object())}
    parent._self_receiver_class_name = lambda: "Child"
    parent._resolve_property_mro = MethodType(resolve, parent)
    parent._property_accessor_takes_protocol_args = MethodType(takes_protocol_args, parent)
    parent._property_accessor_definition = MethodType(accessor_definition, parent)
    # A receiver that can hold another class reads through a live check
    # (test_unproven_receiver_field_access.py); this is the route without it.
    parent._property_follows_receiver = lambda *_: False
    # Both classes are this module's own (test_external_property_reads.py has the others).
    parent._maybe_emit_external_property_read = lambda *_: None
    parent._answers_missing_attributes = lambda name: False
    parent._emit_expr = lambda value: receiver
    parent._fresh = lambda value: value
    parent.builder = SimpleNamespace(call=direct, load=lambda slot, name: receiver)
    # The real resolver selects Base; the emitter must nevertheless classify
    # Child's receiver layout rather than the property declaration's owner.
    assert parent._resolve_property_mro("Child", "value") is base
    assert _lookup_branch(source, route)(parent, expr) is selected
    return events


@pytest.mark.parametrize("route", ("hinted", "self"))
@pytest.mark.parametrize("receiver_kind", (
    "ordinary", "metaclass", "dynamic_layout", "valueclass", "runtime",
))
def test_dynamic_property_route_classifies_the_receiver(route, receiver_kind):
    assert _exercise_lookup(LOWERING.read_text(), route, receiver_kind) == [
        ("classify", "Child"),
        ("live lookup", "Child") if receiver_kind == "ordinary"
        else ("direct getter", "Base"),
    ]


@pytest.mark.parametrize("route", ("hinted", "self"))
@pytest.mark.parametrize("result_kind", ("int", "float", "bool", "str", "raw"))
def test_typed_property_result_does_not_enter_dynamic_result_fix(route, result_kind):
    # Stable typed reads keep the getter ABI. Replacement is decided at inference.
    assert _exercise_lookup(LOWERING.read_text(), route, "ordinary", result_kind) == [
        ("direct getter", "Base")]


@pytest.mark.parametrize("size", [8, 32, 128])
@pytest.mark.parametrize("change", [
    "Base.value = replacement",
    "Child.value, other = replacement, 3",
    "del Base.value",
    "setattr(Child, 'value', replacement)",
])
def test_replaceable_property_results_stay_boxed_with_one_write_scan(monkeypatch, size, change):
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.py_ast import DynType, FloatType
    from pcc.frontends.python.py_lift import parse_and_lift

    scans = []
    scan = type_infer.module_assigned_attribute_names

    def counted(module, instance_stores=None):
        scans.append(module.name)
        return scan(module, instance_stores)

    monkeypatch.setattr(type_infer, "module_assigned_attribute_names", counted)
    source = """class Base:
    @property
    def value(self) -> float:
        return 1.0
    @property
    def stable(self) -> float:
        return 2.0

class Child(Base):
    pass

def read(obj: Child):
    return (obj.stable, """ + "obj.value, " * size + """)

def change(replacement):
    """ + change + "\n"
    typed = type_infer.infer_module(parse_and_lift(source, "fields.py", "fields"))
    items = typed.body[2].body[0].value.elems
    assert len(items) == size + 1
    assert isinstance(items[0].ty, FloatType)
    assert all(isinstance(expr.ty, DynType) for expr in items[1:])
    assert scans == ["fields"]


def test_instance_writes_do_not_widen_unrelated_properties_or_hide_class_writes():
    from pcc.frontends.python.py_ast import DynType, IntType, module_assigned_attribute_names
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    source = """class Fields:
    def __init__(self):
        self.size = 1
    def grow(self):
        self.size += 1
    def replace(self, owner):
        self = owner
        self.value = 'new'

class View:
    @property
    def size(self) -> int:
        return 0
    @property
    def value(self) -> int:
        return 1

def read(obj: View):
    return (obj.size, obj.value)
"""
    module = parse_and_lift(source, "writes.py", "writes")
    assert set(module_assigned_attribute_names(module)) == {"size", "value"}
    size, value = infer_module(module).body[2].body[0].value.elems
    assert isinstance(size.ty, IntType)
    assert isinstance(value.ty, DynType)


@pytest.mark.parametrize("fixture", (SOURCE, TYPED_SOURCE), ids=("dynamic", "typed-replacement"))
def test_property_lookup_fixture_reference(tmp_path, fixture):
    assert_reference_program(fixture.read_text(), "LIVE_PROPERTY_LOOKUP_OK\n", tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_property_lookup_native_five_selectors(
    tmp_path, python_program_compiler, explicit_owned_runtime, request, capfd,
):
    # Selector runs are not evidence that all five collectors collected.
    # The unchanged original time fixture remains the observed-collector gate.
    assert_owned_program(
        SOURCE.read_text(), "LIVE_PROPERTY_LOOKUP_OK\n", tmp_path,
        python_program_compiler,
        request.node.callspec.params["python_program_compiler"],
        explicit_owned_runtime, capfd,
    )


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_typed_property_replacement_native_unresolved(
    tmp_path, python_program_compiler, explicit_owned_runtime, request, capfd,
):
    # Keep the original failing CI node and its full reference assertions.
    assert_owned_program(
        TYPED_SOURCE.read_text(), "LIVE_PROPERTY_LOOKUP_OK\n", tmp_path,
        python_program_compiler,
        request.node.callspec.params["python_program_compiler"],
        explicit_owned_runtime, capfd,
    )
