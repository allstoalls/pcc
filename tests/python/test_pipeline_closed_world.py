"""Focused contracts for closed-world re-export and object-use helpers."""
from __future__ import annotations

from pcc.frontends.python import pipeline
from pcc.frontends.python import pipeline_closed_world
from pcc.frontends.python.py_lift import parse_and_lift


def test_pipeline_closed_world_helper_facade_is_thin():
    for name in (
        "_resolve_ast_import_from_module",
        "_closed_world_star_export_items",
        "_merge_closed_world_reexport_edges",
        "_repair_closed_world_default_global_owners",
        "_mark_closed_world_function_object_exports",
        "_closed_world_module_dependencies",
        "_closed_world_function_object_exports",
        "_write_reexport_edges_wire",
        "_read_reexport_edges_wire",
        "_closed_world_shallow_lift_module",
    ):
        assert getattr(pipeline, name) is getattr(pipeline_closed_world, name)


def test_reexport_edges_converge_transitively_without_copying_metadata():
    function = {
        "kind": "function",
        "owning_module": "pkg.source",
        "symbol": "user_pkg_source_run",
    }
    exports = {
        "pkg.source": {"run": function, "_private": {"kind": "global"}},
        "pkg.middle": {},
        "pkg.api": {},
    }
    edges = (
        ("pkg.middle", "pkg.source", "run", "renamed", False),
        ("pkg.api", "pkg.middle", "renamed", "run", False),
    )
    pipeline_closed_world._merge_closed_world_reexport_edges(
        ("pkg.source", "pkg.middle", "pkg.api"), exports, edges
    )
    assert exports["pkg.middle"]["renamed"] is function
    assert exports["pkg.api"]["run"] is function


def test_function_object_use_marks_only_the_requested_owner_export():
    exports = {
        "pkg.mod": {
            "called": {"kind": "function", "owning_module": "pkg.mod"},
            "direct": {"kind": "function", "owning_module": "pkg.mod"},
            "foreign": {"kind": "function", "owning_module": "pkg.other"},
        }
    }
    pipeline_closed_world._apply_closed_world_function_object_uses(
        exports, (("pkg.mod", "called"), ("pkg.mod", "foreign"))
    )
    assert pipeline_closed_world._closed_world_function_object_exports(
        exports, "pkg.mod"
    ) == {"called": True}


def test_reexport_edge_wire_roundtrip_preserves_order(tmp_path):
    edges = (
        ("pkg.api", "pkg.impl", "run", "run", False),
        ("pkg.api", "pkg.extra", "*", "", True),
    )
    path = tmp_path / "reexports.json"
    dependencies = (("pkg.api", ("pkg.impl", "pkg.extra")),)
    pipeline_closed_world._write_reexport_edges_wire(
        path,
        edges,
        module_dependencies=dependencies,
    )
    assert pipeline_closed_world._read_reexport_edges_wire(path) == edges
    assert pipeline_closed_world._read_reexport_edges_wire(
        path,
        include_module_dependencies=True,
    ) == (edges, dependencies)


def test_ast_dependency_rows_cover_relative_nested_and_ir_provider_imports():
    source = (
        "from . import dep\n"
        "from pcc.ir.compat import ir\n"
        "def load():\n"
        "    import pkg.inner\n"
        "    return dep.VALUE\n"
    )
    module = parse_and_lift(source, "/tmp/pkg/entry.py", "pkg.entry")
    rows = pipeline_closed_world._closed_world_module_dependencies(
        (module,),
        ("pkg.entry",),
        ("/tmp/pkg/entry.py",),
        ("pkg.entry", "pkg.dep", "pkg.inner", "pcc.ir.ir"),
    )
    assert rows == (
        (
            "pkg.entry",
            ("pkg.inner", "pcc.ir.ir", "pkg.dep"),
        ),
    )


def test_class_export_bytes_do_not_depend_on_the_assignment_shard(tmp_path):
    """An assignment may be seen by an export worker or only at the merge."""
    from pcc.frontends.python.codegen.class_override_index import annotate_descendant_class_facts

    def emit(name, same_worker):
        entry = {"kind": "class", "class_name": "Reader", "owning_module": "library",
                 "methods": ({"name": "read", "kind": "instance"}, {"name": "__init__", "kind": "instance"})}
        exports = {"library": {"Reader": entry}}
        writes = [("reader", "read"), ("library.Reader", "__init__")]
        if same_worker:
            pipeline_closed_world._closed_world_publish_assigned_methods(exports, writes)
        annotate_descendant_class_facts(exports)
        pipeline_closed_world._closed_world_publish_assigned_methods(exports, writes)
        target = tmp_path / name
        pipeline._write_native_exports_wire(str(target), exports, {}, module_dependencies={"library": ()})
        assert entry["assigned_methods"] == ("read", "__init__")
        assert entry["reassigned_methods"] == ("__init__", "read")
        assert entry["assigned_constructor"]
        return target.read_bytes()

    assert emit("together", True) == emit("separate", False)
