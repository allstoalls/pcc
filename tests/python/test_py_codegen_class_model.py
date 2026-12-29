from types import SimpleNamespace

import pytest

from pcc.frontends.python.codegen.class_alias_lowering import ClassAliasLoweringMixin
from pcc.frontends.python.codegen.class_model_lowering import ClassModelLoweringMixin
from pcc.frontends.python.py_ast import ClassType, Name


class _ReceiverProbe(ClassModelLoweringMixin):
    def __init__(self):
        self.env = {}
        self.current_class = None
        self.registered_types = []

    def _ensure_class_type_registered(self, ty):
        self.registered_types.append((ty.module, ty.name))
        return ty.name


class _ClassLoweringProbe:
    def __init__(self):
        self.classes = {}
        self.declared = []

    def declare_extern_class(
        self,
        *,
        owning_module,
        class_name,
        field_names,
        methods,
        local_name,
        field_types=(),
    ):
        self.declared.append((owning_module, class_name, local_name))
        info = SimpleNamespace(
            name=local_name,
            owning_module=owning_module,
            field_names=list(field_names),
            field_types=tuple(field_types),
            bases_ast=(),
            methods={m["name"]: object() for m in methods},
            method_kinds={m["name"]: m.get("kind", "instance") for m in methods},
            binds_attribute=lambda name: False,
            dynamic_layout=False,
        )
        self.classes[local_name] = info
        return info


class _ClassExportProbe(ClassModelLoweringMixin):
    def __init__(self):
        self.ast_module = SimpleNamespace(name="pkg.probe")
        self.class_lowering = _ClassLoweringProbe()
        self._class_type_export_cache = {}
        self._native_module_exports = {
            "pkg.base": {
                "Base": {
                    "kind": "class",
                    "owning_module": "pkg.base",
                    "class_name": "Base",
                    "field_names": (),
                    "methods": {},
                    "base_names": (),
                }
            },
            "pkg.child": {
                "Child": {
                    "kind": "class",
                    "owning_module": "pkg.child",
                    "class_name": "Child",
                    "field_names": ("value",),
                    "methods": (
                        {
                            "name": "build",
                            "kind": "static",
                            "param_types": (),
                            "return_ty": ("dyn",),
                        },
                    ),
                    "base_names": ("Base",),
                }
            },
        }


class _ClassHintProbe(_ClassExportProbe, ClassAliasLoweringMixin):
    def __init__(self):
        super().__init__()
        self.current_class = None
        self.env = {}
        self.env_class_hint = {}
        self._class_aliases = {}
        self.ast_module = SimpleNamespace(name="pcc.frontends.python.py_lift")


@pytest.mark.parametrize("name,fields", [
    ("_Call", ("func", "args", "line")),
    ("_ClassDef", ("name", "bases", "body", "decorators", "line")),
])
@pytest.mark.parametrize("owner", ["pcc.frontends.python.py_parse", "other.parser"])
def test_underscore_class_hint_keeps_its_declared_module(name, fields, owner):
    probe = _ClassHintProbe()
    probe.class_lowering.classes[name[1:]] = SimpleNamespace(
        name=name[1:], owning_module="pcc.frontends.python.py_ast",
    )
    probe._native_module_exports[owner] = {
        name: {"kind": "class", "owning_module": owner,
               "class_name": name, "field_names": fields,
               "methods": (), "base_names": ()},
    }
    expr = Name(span=None, ty=ClassType(name, owner, (), ()), ident="node")

    hint = probe._class_hint_for_expr(expr)

    assert hint == name
    info = probe.class_lowering.classes[hint]
    assert info.owning_module == owner
    assert tuple(info.field_names) == fields


def test_class_hint_keeps_a_real_bound_alias():
    probe = _ClassHintProbe()
    probe._class_aliases["AstAlias"] = "AstCall"
    probe.class_lowering.classes["AstCall"] = SimpleNamespace(
        name="AstCall", owning_module="pcc.frontends.python.py_ast",
    )
    expr = Name(span=None, ty=ClassType("AstAlias", "", (), ()), ident="node")

    assert probe._class_hint_for_expr(expr) == "AstCall"


def test_self_receiver_class_name_prefers_inferred_receiver_over_lexical_class():
    probe = _ReceiverProbe()
    probe.current_class = SimpleNamespace(name="ClassModelLoweringMixin")
    probe.env["self"] = (
        object(),
        object(),
        ClassType(
            name="L1CodeGen",
            module="pcc.frontends.python.codegen.layer1",
            fields=(),
            bases=(),
        ),
    )

    assert probe._self_receiver_class_name() == "L1CodeGen"
    assert probe.registered_types == [
        ("pcc.frontends.python.codegen.layer1", "L1CodeGen")
    ]


def test_self_receiver_class_name_uses_current_class_only_as_fallback():
    probe = _ReceiverProbe()
    probe.current_class = SimpleNamespace(name="ClassModelLoweringMixin")

    assert probe._self_receiver_class_name() == "ClassModelLoweringMixin"
    assert probe.registered_types == []


def test_ensure_class_type_registered_uses_cached_native_export_lookup():
    probe = _ClassExportProbe()

    assert (
        probe._ensure_class_type_registered(
            ClassType(
                name="Child",
                module="pkg.child",
                fields=(),
                bases=(),
            )
        )
        == "Child"
    )
    assert (
        probe._ensure_class_type_registered(
            ClassType(
                name="Child",
                module="pkg.child",
                fields=(),
                bases=(),
            )
        )
        == "Child"
    )

    assert probe.class_lowering.declared == [
        ("pkg.base", "Base", "Base"),
        ("pkg.child", "Child", "Child"),
    ]


def test_resolve_method_mro_caches_positive_string_key_results_only():
    probe = _ClassExportProbe()

    first = probe._resolve_method_mro("Child", "build")
    second = probe._resolve_method_mro("Child", "build")

    assert first is second
    assert getattr(probe, "_method_mro_cache") == {("Child", "build"): first}
    assert probe.class_lowering.declared == [("pkg.child", "Child", "Child")]


def test_resolve_method_mro_does_not_cache_misses():
    probe = _ClassExportProbe()

    assert probe._resolve_method_mro("Child", "missing") is None

    assert not getattr(probe, "_method_mro_cache", {})


def test_inherited_method_uses_imported_export_even_when_provider_defines_the_alias():
    from pcc.frontends.python.py_ast import DynType, ImportFrom

    probe = _ClassExportProbe()
    probe.ast_module.body = (ImportFrom(None, "pkg.child", (("Child", "Alias"),)),)
    exports = probe._native_module_exports["pkg.child"]
    exports["Alias"] = dict(exports["Child"], class_name="Alias")
    probe.class_lowering.classes["Derived"] = SimpleNamespace(
        methods={}, field_names=[], binds_attribute=lambda name: False, dynamic_layout=False,
        bases_ast=(Name(span=None, ty=DynType("dyn"), ident="Alias"),),
    )

    owner = probe._resolve_method_mro("Derived", "build")
    assert owner.name == "pkg.child.Child"
    assert probe.class_lowering.declared == [("pkg.child", "Child", "pkg.child.Child")]


def test_cached_dispatch_sees_completed_extern_bases_and_new_methods():
    from pcc.frontends.python.codegen.class_gen import ClassInfo, ClassLowering

    parent = _ClassExportProbe()
    parent._owned_frozen_scope_input = True
    parent.ast_module = SimpleNamespace(name="consumer", body=())
    parent._own_class_descendant_facts = {}
    parent._native_module_exports = {
        "pkg": {"Child": {"kind": "class", "base_names": ("Base",)}},
    }
    lowering = ClassLowering(parent)
    parent.class_lowering = lowering
    base = ClassInfo("Base", SimpleNamespace(name=".class.consumer.Base"), ())
    child = ClassInfo("Child", SimpleNamespace(name=".class.pkg.Child"), ())
    lowering.classes.update(Base=base, Child=child)
    assert not lowering.method_overridden_by_subclass(base, "f")

    # An already registered extern can acquire its bases on a later declaration.
    assert lowering.declare_extern_class("pkg", "Child", (), ()) is child
    assert not lowering.method_overridden_by_subclass(base, "f")
    child.methods["f"] = object()
    assert lowering.method_overridden_by_subclass(base, "f")


def test_frozen_mro_misses_share_export_index_but_see_new_local_classes():
    class CountScans(dict):
        scans = 0

        def items(self):
            self.scans += 1
            return super().items()

    probe = _ClassExportProbe()
    probe._owned_frozen_scope_input = True
    exports = CountScans(probe._native_module_exports)
    probe._native_module_exports = exports
    for _ in range(3):
        assert probe._resolve_method_mro("Unknown", "hook") is None
    assert exports.scans == 1

    local = SimpleNamespace(methods={"hook": object()}, field_names=[], binds_attribute=lambda name: False)
    probe.class_lowering.classes["Unknown"] = local
    assert probe._resolve_method_mro("Unknown", "hook") is local
    assert exports.scans == 1


@pytest.mark.parametrize("frozen", [False, True])
def test_mro_first_class_export_wins_even_if_later_class_has_method(frozen):
    probe = _ClassExportProbe()
    probe._owned_frozen_scope_input = frozen
    first = {"kind": "class", "field_names": (), "methods": (), "base_names": ()}
    second = dict(first, methods=({"name": "hook"},))
    probe._native_module_exports = {"alpha": {"C": first}, "beta": {"C": second}}
    assert probe._resolve_method_mro("C", "hook") is None
    assert probe._resolve_method_mro("beta.C", "hook").owning_module == "beta"


def test_leaf_mro_miss_does_not_allocate_walk_set_and_stays_live(monkeypatch):
    from pcc.frontends.python.codegen import class_model_lowering as lowering
    from pcc.frontends.python.py_ast import DynType, Name
    probe = _ClassExportProbe()
    leaf = SimpleNamespace(methods={}, field_names=[], dynamic_layout=False,
                           binds_attribute=lambda name: False, bases_ast=(
        Name(span=None, ty=DynType('dyn'), ident='object'),
    ))
    probe.class_lowering.classes['Leaf'] = leaf
    def forbidden_set():
        pytest.fail('leaf miss allocated graph walk set')
    monkeypatch.setattr(lowering, 'set', forbidden_set, raising=False)
    assert probe._resolve_method_mro('Leaf', 'hook') is None
    assert not getattr(probe, '_method_mro_cache', {})
    # Registration is mutable; a prior miss must not suppress a later method.
    leaf.methods['hook'] = object()
    assert probe._resolve_method_mro('Leaf', 'hook') is leaf


def test_lazy_mro_walk_keeps_breadth_first_order_and_cycles():
    from pcc.frontends.python.py_ast import DynType, Name
    probe = _ClassExportProbe()
    probe.ast_module = SimpleNamespace(body=())
    def info(*bases, method=False):
        return SimpleNamespace(methods={'hook': object()} if method else {}, field_names=[], dynamic_layout=False,
                               binds_attribute=lambda name: False,
            bases_ast=tuple(Name(span=None, ty=DynType('dyn'), ident=base) for base in bases))
    first = info('Grand')
    second = info(method=True)
    grand = info('Child', method=True)
    child = info('First', 'Second')
    probe.class_lowering.classes.update({'Child': child, 'First': first, 'Second': second, 'Grand': grand})
    assert probe._resolve_method_mro('Child', 'hook') is second
    assert probe._resolve_method_mro('Child', 'never') is None
    assert ('Child', 'never') not in getattr(probe, '_method_mro_cache', {})


def test_remote_positive_publication_rereads_cache_after_declaration():
    probe = _ClassExportProbe()
    original = probe.class_lowering.declare_extern_class
    marker = object()
    def declare(**kwargs):
        # External class declaration can recursively resolve another method.
        probe._method_mro_cache = {('Other', 'hook'): marker}
        return original(**kwargs)
    probe.class_lowering.declare_extern_class = declare
    result = probe._resolve_method_mro('Child', 'build')
    assert result is not None
    assert probe._method_mro_cache == {('Other', 'hook'): marker, ('Child', 'build'): result}
