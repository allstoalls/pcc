"""Closed-world contextual exports and fallback diagnostics.

This module owns the semantic context shared by multi-file compilation and
standalone per-module fallback probes.  The pipeline module re-exports the
public facade names so existing callers keep a stable API.
"""

from __future__ import annotations

import os
import sys
from typing import Optional

from pcc.frontends.python.symbol_names import set_program_modules
from pcc.frontends.python.codegen.default_cells import functions_with_cells, is_factory
from pcc.frontends.python.codegen.class_override_index import (
    CLASS_ATTRIBUTE_NAMES,
    PLAIN_CONSTRUCTOR,
    annotate_descendant_class_facts,
    class_attribute_names,
    class_statement_makes_plain_instances,
    own_class_descendant_facts,
)
from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_ATTRS
from pcc.frontends.python.codegen.namespace_class_lowering import body_observes_namespace
from pcc.frontends.python.codegen.native_dataclasses import dataclass_parameter_type
from pcc.frontends.python.codegen.typed_int_bounded_proof import compute_bounded_int_abi_function_names
from pcc.frontends.python.codegen.layer1_support import _default_native_module_exports
from pcc.frontends.python.codegen.vthread_effect_analysis import annotate_closed_world_vthread_effect_summaries, annotate_closed_world_vthread_effects, build_closed_world_vthread_effect_summary, closed_world_vthread_effect_export_surface, read_closed_world_vthread_effect_summary, write_closed_world_vthread_effect_summary
from pcc.frontends.python.export_meta import encode_type
from pcc.frontends.python.extern_declarations import register_extern_assignment
from pcc.frontends.python.inner_subclasses import publish_inner_subclasses
from pcc.frontends.python.library_imports import bind_program_modules, is_settled, library_imports
from pcc.frontends.python.method_decorators import implicit_classmethod
from pcc.frontends.python.private_names import mangle_private_name
from pcc.frontends.python.raw_pointer_types import raw_pointer_annotation_names, verified_c_abi_export_symbol
from pcc.frontends.python.pipeline_freestanding import (
    source_declares_freestanding_module,
    source_declares_runtime_port_module,
)
from pcc.frontends.python.pipeline_ast_wire import _PY_AST_BASE_NAME_OVERRIDES, _PY_AST_FIELD_NAME_OVERRIDES, _py_ast_field_type_override
from pcc.frontends.python.pipeline_closed_world import _closed_world_dyn_module_global_export, _closed_world_assignable_globals, _closed_world_publish_assigned_globals, _closed_world_publish_assigned_methods, _closed_world_raw_module_attribute_writes, _closed_world_function_object_exports, _closed_world_is_identity_decorator, _flatten_closed_world_class_export_fields, _closed_world_module_block_assign_targets, _closed_world_module_def_counts, _closed_world_shallow_lift_module, _mark_closed_world_function_object_exports, _merge_closed_world_reexports, _repair_closed_world_default_global_owners, subscripted_class_base_origin
from pcc.frontends.python.pipeline_exports import instance_field_assignment_statements, _class_is_dataclass, _class_is_valueclass, _closed_world_is_node, _export_annotation_or_none, export_default_factory_name as _export_default_factory_name, _export_call_sig, _export_module_defines_str_default_cells, _expand_local_valueclass_export_refs, _export_func_uses_unboxed_typed_int_abi, _export_literal_value_or_none, _export_method_symbol, _export_param_types, _export_return_ty_or_none, _export_return_type, _export_returns_none, _export_static_all_names, _export_static_literal_type, _normalise_export_annotation_text
from pcc.frontends.python.pipeline_exports import (
    abc_class_role,
    builtin_annotation_base,
    class_declares_interface,
    has_semantic_native_decorator,
    export_dataclass_factory_default, dataclass_field_flags, dataclass_kw_only, dataclass_marker, dataclass_spec_text,
    module_import_origins,
    module_function_names,
    module_value_binding_names,
    structural_class_names,
    runtime_base_flags,
    class_is_joined_at_run_time,
    joins_classes_at_run_time,
    scope_binding_counts,
)
from pcc.frontends.python.named_attribute_writes import publish_live_globals
from pcc.frontends.python.pipeline_dependency_closure import _native_stdlib_root_for_path
from pcc.frontends.python.pipeline_exports import export_default_cell, _export_func_has_python_int_signature, _export_void_managed_parameter_abi
from pcc.frontends.python.pipeline_import_policy import dataclasses_field_binding_names
from pcc.frontends.python.pipeline_closed_world import (
    imported_class_base_name,
    qualified_class_base_name,
    resolve_class_base_export,
    _closed_world_boxed_int_functions,
    _closed_world_object_globals,
)
from pcc.frontends.python.pipeline_exports import annotation_module_bindings, _qualify_export_annotation_refs
from pcc.frontends.python.pipeline_libpython import ast_field_value as _py_ast_field_value
from pcc.frontends.python.pipeline_profile import profile_begin as _profile_begin, profile_counter as _profile_counter, profile_end as _profile_end


def _module_field_stores(module, collected: list):
    """The module's attribute stores, collected at the first field that asks."""
    if not collected:
        from pcc.frontends.python.field_stores import FieldStores

        collected.append(FieldStores(module))
    return collected[0]


def build_closed_world_context(
    src_paths,
    module_names,
    profile: Optional[dict] = None,
    lift_indices=None,
    merge_exports: bool = True,
    allow_local_int_abi_proofs: bool | None = None,
    global_writes_out: Optional[dict] = None,
    program_sources: Optional[dict] = None,
    replaced_names: Optional[dict] = None,
):
    """Build the class/export context for closed-world Python compiles.

    Contextual per-module probes need the same semantic model as the
    multi-file self-host path: a mixin method's ``self`` is the final
    host class (currently ``L1CodeGen``), not the standalone mixin class.
    This helper returns the parsed modules, native export table, and
    inverse base-to-derived map required to run that inference model
    outside ``compile_python_multi``.

    ``global_writes_out``, when given, receives ``writes`` and
    ``assignable`` (see ``_closed_world_publish_assigned_globals``)
    and ``definitions`` (see ``replaced_definitions``) for a caller that
    joins them with other modules' exports, and as ``star_sources`` the
    modules whose sources the star imports read. Such a caller also passes the
    source path of every module of the program as ``program_sources`` and
    the definitions that other modules assign as ``replaced_names``.
    """
    _profile_counter(profile, "build_closed_world_context_entered", len(src_paths))
    import_t = _profile_begin(profile)
    from pcc.frontends.python.py_ast import Assign as _Assign
    from pcc.frontends.python.py_ast import (
        assignment_storage_annotation, class_default_may_be_descriptor, is_python_scalar_annotation,
    )
    from pcc.frontends.python.py_ast import Attr as _Attr
    from pcc.frontends.python.py_ast import BinOp as _BinOp
    from pcc.frontends.python.py_ast import BoolLit as _BoolLit
    from pcc.frontends.python.py_ast import BoolType as _BoolType
    from pcc.frontends.python.py_ast import Call as _Call
    from pcc.frontends.python.py_ast import ClassDef as _ClassDef
    from pcc.frontends.python.py_ast import ClassType as _ClassType
    from pcc.frontends.python.py_ast import Compare as _Compare
    from pcc.frontends.python.py_ast import DictExpr as _DictExpr
    from pcc.frontends.python.py_ast import DynType as _DynType
    from pcc.frontends.python.py_ast import ExprStmt as _ExprStmt
    from pcc.frontends.python.py_ast import FuncDef as _FuncDef
    from pcc.frontends.python.py_ast import FloatLit as _FloatLit
    from pcc.frontends.python.py_ast import FloatType as _FloatType
    from pcc.frontends.python.py_ast import Import as _Import
    from pcc.frontends.python.py_ast import ImportFrom as _ImportFrom
    from pcc.frontends.python.py_ast import IntLit as _IntLit
    from pcc.frontends.python.py_ast import IntType as _IntType
    from pcc.frontends.python.py_ast import ListExpr as _ListExpr
    from pcc.frontends.python.py_ast import Name as _Name
    from pcc.frontends.python.py_ast import NoneLit as _NoneLit
    from pcc.frontends.python.py_ast import StrLit as _StrLit
    from pcc.frontends.python.py_ast import StrType as _StrType
    from pcc.frontends.python.py_ast import Subscript as _Subscript
    from pcc.frontends.python.py_ast import TupleExpr as _TupleExpr
    from pcc.frontends.python.py_ast import UnaryOp as _UnaryOp
    from pcc.frontends.python.pipeline_exports import _export_signed_int_literal_or_none

    def known_module_scalar_expr(expr, known_names) -> str:
        """Scalar storage inferred through prior module-top bindings."""
        if _closed_world_is_node(expr, _BoolLit):
            return "bool"
        if _closed_world_is_node(expr, _IntLit):
            return "int"
        if _closed_world_is_node(expr, _FloatLit):
            return "float"
        if _closed_world_is_node(expr, _Name):
            return known_names.get(_py_ast_field_value(expr, "ident", ""), "")
        op = _py_ast_field_value(expr, "op", "")
        if _closed_world_is_node(expr, _UnaryOp):
            if op == "not":
                return "bool"
            operand = known_module_scalar_expr(_py_ast_field_value(expr, "operand", None), known_names)
            if op in ("+", "-") and operand:
                return "float" if operand == "float" else "int"
            if op == "~" and operand in ("int", "bool"):
                return "int"
            return ""
        if _closed_world_is_node(expr, _Compare):
            if op in ("is", "is not", "in", "not in"):
                return "bool"
            left = known_module_scalar_expr(_py_ast_field_value(expr, "lhs", None), known_names)
            right = known_module_scalar_expr(_py_ast_field_value(expr, "rhs", None), known_names)
            return "bool" if left and right else ""
        if not _closed_world_is_node(expr, _BinOp):
            return ""
        left = known_module_scalar_expr(_py_ast_field_value(expr, "lhs", None), known_names)
        right = known_module_scalar_expr(_py_ast_field_value(expr, "rhs", None), known_names)
        if not left or not right:
            return ""
        if op == "/":
            return "float"
        if op in ("+", "-", "*", "//", "%"):
            return "float" if "float" in (left, right) else "int"
        if "float" not in (left, right) and op in ("&", "|", "^", "<<", ">>"):
            if left == right == "bool" and op in ("&", "|", "^"):
                return "bool"
            return "int"
        return ""

    _profile_end(profile, "build_closed_world_context_import_py_ast", import_t)
    import_t = _profile_begin(profile)
    from pcc.frontends.python.assigned_bases import BASES
    from pcc.frontends.python.dataclass_bases import ClassStatements, complete_at_run_time, may_have_open_dataclass
    from pcc.frontends.python.py_lift import finish_lifted_module as _finish_lifted_module
    from pcc.frontends.python.py_lift import lift_module as _lift_module
    from pcc.frontends.python.program_annotations import keeps_program_annotations
    from pcc.frontends.python.py_parse import parse as _parse_python_module
    from pcc.frontends.python.rebound_definitions import REBOUND_NAME_PREFIX, defined_names, replaced_definitions
    from pcc.frontends.python.replaced_builtins import add_readers, rename_replaced
    from pcc.frontends.python.star_import_names import StarImportNames, converts_constants

    _profile_end(profile, "build_closed_world_context_import_py_lift", import_t)
    source_paths = {}
    if program_sources is not None:
        source_paths = program_sources
    else:
        for source_path, source_module in zip(src_paths, module_names):
            source_paths[source_module] = source_path
    outside_names = {} if replaced_names is None else replaced_names

    def read_star_source(name):
        path = source_paths.get(name)
        if path is None:
            return None
        with open(path, "r", encoding="utf-8") as stream:
            text = stream.read()
        try:
            parsed = _parse_python_module(
                text, filename=path, keeps_annotations=keeps_program_annotations(name, path))
        except Exception:
            return None  # reported when the loop below reaches the module
        return parsed, os.path.basename(path) == "__init__.py"

    def leaves_star_source_out(importer, name):
        return is_settled(library_imports(importer, source_paths.get(importer, "")), name)

    star_imports = StarImportNames(read_star_source, leaves_star_source_out)
    class_statements = None

    lift_index_set = None
    if lift_indices is not None:
        lift_index_set = {}
        for lift_index in lift_indices:
            lift_index_set[int(lift_index)] = True

    parsed_modules = []
    native_exports = {}
    module_attribute_writes = []
    own_sources = []
    subclasses = []
    module_definitions = {}
    annotated_globals = {}
    boxed_int_modules = set()
    raw_pointer_modules = set()
    module_index = 0
    for src, mod_name in zip(src_paths, module_names):
        module_t = _profile_begin(profile)
        parse_t = _profile_begin(profile)
        with open(src, "r", encoding="utf-8") as f:
            source = f.read()
        try:
            raw_mod = _parse_python_module(
                source, filename=src, keeps_annotations=keeps_program_annotations(mod_name, src))
        except Exception as ex:
            from pcc.frontends.python.py_lift import LiftError as _LiftError

            raise _LiftError(
                "parse failed for "
                + mod_name
                + " in "
                + src
                + ": "
                + type(ex).__name__
                + ": "
                + str(ex)
            )
        _profile_end(profile, "build_closed_world_context_parse", parse_t, mod_name)
        raw_writes, needs_bodies, raw_subclasses = _closed_world_raw_module_attribute_writes(
            raw_mod, mod_name, os.path.basename(src) == "__init__.py",
            _native_stdlib_root_for_path(src) is not None, source,
        )
        module_attribute_writes.extend(raw_writes)
        if _native_stdlib_root_for_path(src) is None:
            own_sources.append((mod_name, source))
        subclasses.extend(raw_subclasses)
        # A method outside __init__ may tie two layouts together or store
        # another type in a field. Every worker must export the same fields
        # as the defining module.
        full_lift = lift_index_set is None or module_index in lift_index_set or needs_bodies
        star_names = star_imports.names(raw_mod, mod_name, os.path.basename(src) == "__init__.py")
        outside = outside_names.get(mod_name, ())
        if star_names and converts_constants(raw_mod):
            constants = star_imports.assigned_names(raw_mod, mod_name, os.path.basename(src) == "__init__.py")
            outside = sorted(constants.union(outside))
        rename_replaced(raw_mod, outside)
        if (_native_stdlib_root_for_path(src) is None
                and may_have_open_dataclass(source, any(name.endswith(BASES) for name in outside))):
            if class_statements is None:
                class_statements = ClassStatements(read_star_source)
            complete_at_run_time(
                raw_mod, mod_name, os.path.basename(src) == "__init__.py", class_statements, outside)
        lift_t = _profile_begin(profile)
        if profile is not None or lift_t:
            if full_lift:
                ast_mod = _lift_module(raw_mod, src, mod_name)
            else:
                ast_mod = _closed_world_shallow_lift_module(raw_mod, src, mod_name)
            _profile_end(profile, "build_closed_world_context_lift_raw", lift_t, mod_name)
            ast_mod = _finish_lifted_module(ast_mod, star_names, outside)
        elif full_lift:
            ast_mod = _finish_lifted_module(_lift_module(raw_mod, src, mod_name), star_names, outside)
        else:
            ast_mod = _finish_lifted_module(
                _closed_world_shallow_lift_module(raw_mod, src, mod_name), star_names, outside)
        # The finished lifted module no longer needs the parser tree.
        # Release it before export discovery and the next module's parse.
        raw_mod = None
        _profile_end(profile, "build_closed_world_context_lift", lift_t, mod_name)
        parsed_modules.append(ast_mod)
        module_definitions[mod_name] = defined_names(ast_mod, star_names)
        if _native_stdlib_root_for_path(src) is None and "class " in source:
            module_definitions[mod_name].append(BASES)
        exports = {}
        module_annotated_globals = set()
        known_scalar_names = {}
        class_field_defs = {}
        class_field_names = {}
        top_level_func_names = set()
        top_level_class_names = set()
        top_level_valueclass_names = set()
        ast_body = _py_ast_field_value(ast_mod, "body", ())
        field_stores: list = []
        reassignment_fields = {}
        if needs_bodies:
            from pcc.frontends.python.pipeline_exports import class_reassignment_fields

            reassignment_fields = class_reassignment_fields(ast_body)
        raw_pointer_names = raw_pointer_annotation_names(ast_mod)
        str_default_cells = _export_module_defines_str_default_cells(ast_body)
        # Only such a module has cells for its other defaults too.
        functions = functions_with_cells(ast_body) if str_default_cells else None
        manual_pointer_abi = source_declares_freestanding_module(source) or source_declares_runtime_port_module(source)
        raw_pointer_source = manual_pointer_abi or "pcc.extern" in source or "pcc.unsafe" in source
        if raw_pointer_source:
            raw_pointer_modules.add(mod_name)
        for stmt in ast_body:
            if _closed_world_is_node(stmt, _FuncDef):
                top_level_func_names.add(_py_ast_field_value(stmt, "name", ""))
            elif _closed_world_is_node(stmt, _ClassDef):
                class_name = _py_ast_field_value(stmt, "name", "")
                top_level_class_names.add(class_name)
                if _class_is_valueclass(stmt):
                    top_level_valueclass_names.add(class_name)
        module_def_counts = _closed_world_module_def_counts(ast_body)
        binding_counts = scope_binding_counts(ast_body)
        module_value_names = module_value_binding_names(ast_body)
        import_origins = module_import_origins(ast_body)
        rebound_names = module_value_names | top_level_class_names
        base_value_names = module_value_names | module_function_names(ast_body)
        annotation_modules = annotation_module_bindings(ast_mod)
        module_protocol_names, module_record_names = structural_class_names(ast_mod, annotation_modules)
        rebound_bases = rebound_names | top_level_func_names
        run_time_joins = not raw_pointer_source and joins_classes_at_run_time(source)

        module_uses_raw_int_scaffold = (
            mod_name == "pcc"
            or mod_name.startswith("pcc.")
            or mod_name == "bootstrap"
            or mod_name.startswith("bootstrap.")
        )
        if not module_uses_raw_int_scaffold:
            raw_int_scaffold_modules = (
                "pcc.extern",
                "pcc.ir",
                "pcc.ir.compat",
                "pcc.unsafe",
            )
            for module_stmt in ast_body:
                if _closed_world_is_node(module_stmt, _ImportFrom):
                    imported_module = _py_ast_field_value(module_stmt, "module", "")
                    if imported_module in raw_int_scaffold_modules:
                        module_uses_raw_int_scaffold = True
                        break
                if _closed_world_is_node(module_stmt, _Import):
                    for imported_module, _alias in _py_ast_field_value(
                        module_stmt, "names", ()
                    ):
                        if imported_module in raw_int_scaffold_modules:
                            module_uses_raw_int_scaffold = True
                            break
                    if module_uses_raw_int_scaffold:
                        break
        module_box_int_abi = not module_uses_raw_int_scaffold
        local_int_proofs_closed = (
            len(module_names) == 1
            if allow_local_int_abi_proofs is None
            else allow_local_int_abi_proofs
        )
        bounded_int_functions = (
            compute_bounded_int_abi_function_names(ast_mod)
            if local_int_proofs_closed else []
        )
        freestanding_int_abi = manual_pointer_abi
        extern_bindings = {}
        extern_declarations = {}
        for stmt in ast_body:
            if (_closed_world_is_node(stmt, _ImportFrom)
                    and stmt.module == "pcc.extern" and not stmt.level):
                for attr_name, alias in stmt.names:
                    extern_bindings[alias or attr_name] = attr_name
            if _closed_world_is_node(stmt, _FuncDef):
                function_box_int_abi = module_box_int_abi or _export_func_has_python_int_signature(stmt)
                if (
                    freestanding_int_abi
                    or bool(verified_c_abi_export_symbol(ast_mod, stmt))
                    or _export_func_uses_unboxed_typed_int_abi(
                        stmt, _py_ast_field_value(stmt, "name", "") in bounded_int_functions
                    )
                ):
                    function_box_int_abi = False
                docstring = None
                stmt_body = _py_ast_field_value(stmt, "body", ())
                if (
                    stmt_body
                    and _closed_world_is_node(stmt_body[0], _ExprStmt)
                    and _closed_world_is_node(
                        _py_ast_field_value(stmt_body[0], "expr", None),
                        _StrLit,
                    )
                ):
                    docstring = _export_literal_value_or_none(
                        _py_ast_field_value(stmt_body[0], "expr", None)
                    )
                stmt_name = _py_ast_field_value(stmt, "name", "")
                stmt_args = _py_ast_field_value(stmt, "args", ())
                exports[stmt_name] = {
                    "kind": "function",
                    "owning_module": mod_name,
                    "export_name": stmt_name,
                    "return_ty": _export_return_type(
                        _export_return_ty_or_none(stmt), raw_pointer_names, exact_machine_int=True,
                    ),
                    "returns_none": _export_returns_none(
                        _export_return_ty_or_none(stmt)
                    ),
                    "param_types": _export_param_types(stmt_args, raw_pointer_names, exact_machine_int=True),
                    "call_sig": _export_call_sig(
                        stmt_args,
                        mod_name,
                        top_level_func_names,
                        raw_pointer_names,
                        str_default_cells,
                        exact_machine_int=True,
                        functions=functions,
                        function_name=stmt_name,
                    ),
                    "is_async": bool(_py_ast_field_value(stmt, "is_async", False)),
                    "has_return_annotation": bool(_py_ast_field_value(stmt, "has_return_annotation", False)),
                    "manual_pointer_abi": manual_pointer_abi,
                    "manual_pointer_abi_symbol": verified_c_abi_export_symbol(ast_mod, stmt) if manual_pointer_abi else "",
                    "box_int_abi": function_box_int_abi,
                    "docstring": docstring,
                    # One module-level definition has the one native adapter
                    # ``user_<module>_<name>_native_adapter``.
                    "single_definition": module_def_counts.get(stmt_name, 0) == 1,
                }
                if has_semantic_native_decorator(stmt, ast_body):
                    # The public module binding is the decorator result, not
                    # the undecorated ``user_<module>_<name>`` entry point.
                    # Cross-module callers must load that stable object.
                    exports[stmt_name]["semantic_decorator"] = True
                    exports[stmt_name]["needs_object"] = True
                if _closed_world_is_identity_decorator(stmt):
                    exports[stmt_name]["identity_decorator"] = True
                continue

            if _closed_world_is_node(stmt, _Assign):
                if not _py_ast_field_value(stmt, "has_value", True):
                    continue
                stmt_targets = _py_ast_field_value(stmt, "targets", ())
                # Only the declarations suppressed by lowering lack a .modvar.
                # Re-export their C ABI so consumers can bind calls statically.
                if extern_bindings and register_extern_assignment(
                    stmt, extern_bindings, extern_declarations,
                ):
                    for target in stmt_targets:
                        if not _closed_world_is_node(target, _Name):
                            continue
                        name = target.ident
                        known_scalar_names.pop(name, None)
                        if name in extern_declarations:
                            exports[name] = {
                                "kind": "extern", "owning_module": mod_name,
                                "export_name": name, "declaration": extern_declarations[name],
                            }
                        else:
                            exports[name] = {
                                "kind": "extern_marker", "owning_module": mod_name,
                                "export_name": name, "marker": extern_bindings[name],
                            }
                    continue
                if len(stmt_targets) != 1 or not _closed_world_is_node(
                    stmt_targets[0], _Name
                ):
                    for target_name in _closed_world_module_block_assign_targets(stmt):
                        exports[target_name] = _closed_world_dyn_module_global_export(
                            mod_name,
                            target_name,
                            box_int_abi=module_box_int_abi,
                        )
                    continue
                target_name = _py_ast_field_value(stmt_targets[0], "ident", "")
                value = _py_ast_field_value(stmt, "value", None)
                static_value_ty = _export_static_literal_type(value)
                scalar_kind = known_module_scalar_expr(value, known_scalar_names)
                if static_value_ty is None or _closed_world_is_node(static_value_ty, _DynType):
                    if scalar_kind == "int":
                        static_value_ty = _IntType("int")
                    elif scalar_kind == "bool":
                        static_value_ty = _BoolType("bool")
                    elif scalar_kind == "float":
                        static_value_ty = _FloatType("float")
                known_scalar_names.pop(target_name, None)
                if scalar_kind:
                    known_scalar_names[target_name] = scalar_kind
                annotation = _py_ast_field_value(stmt, "annotation", None)
                if annotation is not None:
                    module_annotated_globals.add(target_name)
                if _closed_world_is_node(value, _StrLit):
                    literal_value = _export_literal_value_or_none(value)
                    if literal_value is None:
                        continue
                    exports[target_name] = {
                        "kind": "constant",
                        "owning_module": mod_name,
                        "export_name": target_name,
                        "value_kind": "str",
                        "value": literal_value,
                    }
                elif _closed_world_is_node(value, _IntLit):
                    literal_value = _export_literal_value_or_none(value)
                    if literal_value is None:
                        continue
                    exports[target_name] = {
                        "kind": "constant",
                        "owning_module": mod_name,
                        "export_name": target_name,
                        "value_kind": "int",
                        "value": int(literal_value),
                    }
                elif _closed_world_is_node(value, _BoolLit):
                    literal_value = _export_literal_value_or_none(value)
                    if literal_value is None:
                        continue
                    exports[target_name] = {
                        "kind": "constant",
                        "owning_module": mod_name,
                        "export_name": target_name,
                        "value_kind": "bool",
                        "value": bool(literal_value),
                    }
                elif _export_signed_int_literal_or_none(value) is not None:
                    # ``FLOOR = -7`` is a UnaryOp over a literal, not an
                    # IntLit; without this it became an untyped module global
                    # whose raw i64 storage the importer read as a tagged
                    # object pointer.
                    exports[target_name] = {
                        "kind": "constant",
                        "owning_module": mod_name,
                        "export_name": target_name,
                        "value_kind": "int",
                        "value": _export_signed_int_literal_or_none(value),
                    }
                elif _closed_world_is_node(value, _NoneLit):
                    exports[target_name] = {
                        "kind": "constant",
                        "owning_module": mod_name,
                        "export_name": target_name,
                        "value_kind": "none",
                        "value": None,
                    }
                else:
                    value_ty = static_value_ty
                    if value_ty is None and _closed_world_is_node(annotation, _StrType):
                        # ``pathsep: str = ";" if ... else ":"`` stores a str
                        # object under either view; the annotation lets an
                        # importer type ``os.pathsep`` as str.
                        value_ty = annotation
                    if value_ty is None and (
                        _closed_world_is_node(annotation, (_FloatType, _BoolType))
                        or (_closed_world_is_node(annotation, _IntType) and not module_box_int_abi)
                    ):
                        # ``inf: float = float("inf")`` keeps an unboxed double:
                        # the annotation fixes the slot, whatever computes it.
                        value_ty = annotation
                    if value_ty is None and value is not None:
                        # Computed module-top binding (e.g. ``V = 5 + 3``,
                        # ``V = f() + 8``).  pcc cannot statically type the RHS,
                        # but the binding is a real module global: the module's
                        # init code computes it and stores into the
                        # ``.modvar.<mod>.<name>`` slot (confirmed in IR).
                        # Register as DynType so cross-package ``mod.V`` resolves
                        # via the extern module-global load instead of falling
                        # back to ``py_obj_getattr`` on the module-name string,
                        # which raised AttributeError.  Mirrors the Name/Attr
                        # DynType treatment in ``_export_static_literal_type``.
                        # See docs/investigations/
                        # python-package-init-computed-module-attr-no-libpython.md
                        from pcc.frontends.python.py_ast import DynType as _DynType

                        value_ty = _DynType("dyn")
                    if value_ty is not None:
                        exports[target_name] = {
                            "kind": "module_global",
                            "owning_module": mod_name,
                            "export_name": target_name,
                            "value_ty": encode_type(value_ty),
                            "box_int_abi": module_box_int_abi,
                        }
                constant_export = exports.get(target_name)
                if constant_export is not None and constant_export.get("kind") == "constant":
                    # Literal exports are still mutable Python module bindings.
                    # Record their provider storage, rather than guessing the
                    # provider's integer ABI from a consuming module's policy.
                    storage_ty = annotation if annotation is not None else static_value_ty
                    if storage_ty is not None:
                        constant_export["value_ty"] = encode_type(storage_ty)
                        boxes_int = module_box_int_abi
                        if _closed_world_is_node(storage_ty, _IntType):
                            literal_int = _export_signed_int_literal_or_none(value)
                            if literal_int is not None and (
                                literal_int < -(1 << 63) or literal_int > (1 << 63) - 1
                            ):
                                boxes_int = True
                        constant_export["box_int_abi"] = boxes_int
                        constant_export["has_module_storage"] = True
                binding_export = exports.get(target_name)
                if binding_export is not None and binding_export.get("kind") in ("constant", "module_global"):
                    # A pointer-shaped ABI is not proof of a PyObject owner:
                    # unsafe malloc/extern results may also be Dyn/ptr. In a
                    # module that can have them, admit only the productions
                    # whose managed ownership is known.
                    managed_storage = not raw_pointer_source or _closed_world_is_node(
                        value, (_StrLit, _NoneLit, _ListExpr, _TupleExpr, _DictExpr)
                    ) or (_closed_world_is_node(value, _Name)
                          and _py_ast_field_value(value, "ident", "").startswith(REBOUND_NAME_PREFIX))
                    if binding_export.get("value_kind") == "int":
                        managed_storage = bool(binding_export.get("box_int_abi", False))
                    binding_export["storage_owner"] = "managed" if managed_storage else "unknown"
                if target_name == "__all__" and target_name in exports:
                    all_names = _export_static_all_names(value)
                    if all_names is not None:
                        exports[target_name]["export_names"] = all_names
                continue

            for target_name in _closed_world_module_block_assign_targets(stmt):
                known_scalar_names.pop(target_name, None)
                if target_name in exports:
                    continue
                exports[target_name] = _closed_world_dyn_module_global_export(
                    mod_name,
                    target_name,
                    box_int_abi=module_box_int_abi,
                )

            if not _closed_world_is_node(stmt, _ClassDef):
                continue

            stmt_name = str(_py_ast_field_value(stmt, "name", ""))
            written_bases = _py_ast_field_value(stmt, "bases", ())
            stmt_bases = tuple(
                subscripted_class_base_origin(base, module_value_names, ast_body, stmt, mod_name, src) or base
                for base in written_bases
            )
            stmt_body = _py_ast_field_value(stmt, "body", ())
            class_is_dataclass = _class_is_dataclass(stmt)
            class_is_valueclass = _class_is_valueclass(stmt)
            class_uses_declared_fields = (
                class_is_dataclass or class_is_valueclass
            )
            # A shared ancestor contributes once, even before export workers
            # merge their shards. Keep the first slot when a field is refined.
            field_names = {}
            field_defs = {}
            init_field_defs = {}
            constructor_field_names = set()
            constructor_none_fields = set()
            constructor_value_fields = set()
            declared_field_annotations = {}
            class_none_defaults = {}
            default_overrides = {}
            for declared_stmt in stmt_body:
                if (
                    _closed_world_is_node(declared_stmt, _FuncDef)
                    and _py_ast_field_value(declared_stmt, "name", "") == "__init__"
                ):
                    constructor_body = _py_ast_field_value(declared_stmt, "body", ())
                    for constructor_stmt in instance_field_assignment_statements(constructor_body):
                        constructor_targets = _py_ast_field_value(constructor_stmt, "targets", ())
                        if not constructor_targets:
                            constructor_target = _py_ast_field_value(constructor_stmt, "target", None)
                            constructor_targets = (constructor_target,) if constructor_target is not None else ()
                        pending_constructor_targets = list(constructor_targets)
                        while pending_constructor_targets:
                            constructor_target = pending_constructor_targets.pop()
                            if _closed_world_is_node(constructor_target, (_TupleExpr, _ListExpr)):
                                pending_constructor_targets.extend(
                                    _py_ast_field_value(constructor_target, "elems", ())
                                )
                                continue
                            constructor_obj = _py_ast_field_value(constructor_target, "obj", None)
                            if (
                                _closed_world_is_node(constructor_target, _Attr)
                                and _closed_world_is_node(constructor_obj, _Name)
                                and _py_ast_field_value(constructor_obj, "ident", "") == "self"
                            ):
                                constructor_field_name = mangle_private_name(
                                    stmt_name,
                                    _py_ast_field_value(constructor_target, "name", ""),
                                )
                                constructor_field_names.add(constructor_field_name)
                                constructor_value = _py_ast_field_value(
                                    constructor_stmt, "value", None
                                )
                                if _closed_world_is_node(constructor_value, _NoneLit):
                                    constructor_none_fields.add(constructor_field_name)
                                else:
                                    constructor_value_fields.add(constructor_field_name)
                    continue
                if not _closed_world_is_node(declared_stmt, _Assign):
                    continue
                declared_ann = _export_annotation_or_none(declared_stmt)
                if declared_ann is None or (class_is_dataclass and dataclass_marker(declared_stmt)):
                    continue
                for declared_target in _py_ast_field_value(declared_stmt, "targets", ()):
                    if _closed_world_is_node(declared_target, _Name):
                        declared_name = mangle_private_name(
                            stmt_name, _py_ast_field_value(declared_target, "ident", ""),
                        )
                        declared_field_annotations[declared_name] = assignment_storage_annotation(
                            declared_ann, declared_stmt.value, declared_stmt.has_value,
                        ) if not class_is_valueclass else declared_ann
                        if (not class_uses_declared_fields and not manual_pointer_abi and declared_stmt.has_value
                                and class_default_may_be_descriptor(declared_ann, declared_stmt.value)):
                            declared_field_annotations[declared_name] = _DynType(name="dyn")
            for base_expr in stmt_bases:
                if not _closed_world_is_node(base_expr, _Name):
                    continue
                base_ident = _py_ast_field_value(base_expr, "ident", "")
                for inherited_name in class_field_names.get(base_ident, ()):
                    field_names[inherited_name] = True
                for inherited in class_field_defs.get(base_ident, ()):
                    field_defs[inherited["name"]] = inherited

            for shared_name in reassignment_fields.get(stmt_name, ()):
                field_names[shared_name] = True
            methods = []
            body_binds_new = False
            fields_kw_only = class_is_dataclass and dataclass_kw_only(stmt)
            class_slot_names = {}
            for body_stmt in stmt_body:
                if _closed_world_is_node(body_stmt, _Assign):
                    body_value = (
                        _py_ast_field_value(body_stmt, "value", None)
                        if _py_ast_field_value(body_stmt, "has_value", True)
                        else None
                    )
                    if class_is_dataclass and body_value is not None:
                        body_value = export_dataclass_factory_default(
                            body_value, dataclasses_field_binding_names(ast_mod),
                        )
                    for target in _py_ast_field_value(body_stmt, "targets", ()):
                        if body_value is not None and _closed_world_is_node(target, _Name):
                            default_name = mangle_private_name(
                                stmt_name, _py_ast_field_value(target, "ident", ""),
                            )
                            if default_name in class_slot_names:
                                # The class has the slot under this name.
                                pass
                            elif _closed_world_is_node(body_value, _NoneLit):
                                class_none_defaults[default_name] = body_value
                            else:
                                class_none_defaults.pop(default_name, None)
                                if stmt_bases:
                                    default_overrides[default_name] = True
                                if default_name == "__new__":
                                    body_binds_new = True
                        if (
                            _closed_world_is_node(target, _Name)
                            and _py_ast_field_value(target, "ident", "") == "__slots__"
                        ):
                            slot_names = []
                            if _closed_world_is_node(body_value, _StrLit):
                                slot_value = _export_literal_value_or_none(body_value)
                                if slot_value is not None:
                                    slot_names.append(slot_value)
                            elif _closed_world_is_node(
                                body_value,
                                (_TupleExpr, _ListExpr),
                            ):
                                for slot_elem in _py_ast_field_value(
                                    body_value,
                                    "elems",
                                    (),
                                ):
                                    if _closed_world_is_node(slot_elem, _StrLit):
                                        slot_value = _export_literal_value_or_none(
                                            slot_elem
                                        )
                                        if slot_value is not None:
                                            slot_names.append(slot_value)
                            for slot_name in slot_names:
                                slot_name = mangle_private_name(stmt_name, slot_name)
                                if class_is_dataclass:
                                    class_slot_names[slot_name] = True
                                if slot_name not in ("__dict__", "__weakref__"):
                                    field_names[slot_name] = True
                        if class_uses_declared_fields and _closed_world_is_node(
                            target, _Name
                        ):
                            target_ident = mangle_private_name(
                                stmt_name, _py_ast_field_value(target, "ident", ""),
                            )
                            body_ann = _export_annotation_or_none(body_stmt)
                            if body_ann is None:
                                # Both dataclasses and valueclasses use declared
                                # fields. Class metadata such as __annotations__
                                # must never extend an imported instance layout.
                                continue
                            marker = dataclass_marker(body_stmt) if class_is_dataclass else ""
                            if marker == "KW_ONLY":
                                fields_kw_only = True
                                continue
                            if marker:
                                # No instance field: a ClassVar hides an
                                # inherited one, and an InitVar is an argument.
                                pseudo_flags = "x"
                                if marker == "InitVar":
                                    pseudo_flags = "v" + dataclass_field_flags(
                                        body_stmt.value if body_stmt.has_value else None,
                                        dataclasses_field_binding_names(ast_mod), fields_kw_only,
                                    )
                                init_field_defs[target_ident] = {
                                    "name": target_ident, "annotation": None,
                                    "default": body_value if marker == "InitVar" else None,
                                    "has_default": marker == "InitVar" and body_value is not None,
                                    "flags": pseudo_flags,
                                }
                                continue
                            if not class_is_valueclass:
                                body_ann = assignment_storage_annotation(
                                    body_ann, body_value if body_value is not None else body_stmt.value,
                                    body_stmt.has_value,
                                )
                            field_names[target_ident] = True
                            declared_field_def = {
                                "name": target_ident,
                                "annotation": body_ann,
                                "default": body_value,
                                "has_default": body_value is not None,
                            }
                            field_defs[target_ident] = declared_field_def
                            if class_is_dataclass:
                                declared_field_def["flags"] = dataclass_field_flags(
                                    body_stmt.value if body_stmt.has_value else None,
                                    dataclasses_field_binding_names(ast_mod), fields_kw_only,
                                    target_ident in class_slot_names,
                                )
                                init_field_defs[target_ident] = declared_field_def
                    continue

                if not _closed_world_is_node(body_stmt, _FuncDef):
                    continue

                body_stmt_name = str(_py_ast_field_value(body_stmt, "name", ""))
                body_stmt_args = _py_ast_field_value(body_stmt, "args", ())
                body_stmt_body = _py_ast_field_value(body_stmt, "body", ())
                body_stmt_decorators = _py_ast_field_value(body_stmt, "decorators", ())

                if body_stmt_args and _py_ast_field_value(body_stmt_args[0], "name", "") == "self":
                    init_param_anns = {}
                    for arg in body_stmt_args:
                        arg_name = _py_ast_field_value(arg, "name", "")
                        if arg_name in ("", "self", "cls"):
                            continue
                        arg_ann = _export_annotation_or_none(arg)
                        if arg_ann is not None:
                            init_param_anns[arg_name] = arg_ann
                    for init_stmt in instance_field_assignment_statements(body_stmt_body):
                        init_value = _py_ast_field_value(init_stmt, "value", None)
                        inferred_ann = _export_annotation_or_none(init_stmt)
                        if (
                            inferred_ann is None
                            and _closed_world_is_node(init_value, _Name)
                            and _py_ast_field_value(init_value, "ident", "")
                            in init_param_anns
                        ):
                            inferred_ann = init_param_anns[
                                _py_ast_field_value(init_value, "ident", "")
                            ]
                        if (
                            inferred_ann is None
                            and _closed_world_is_node(init_value, _Call)
                        ):
                            init_callee = _py_ast_field_value(
                                init_value, "func", None
                            )
                            if _closed_world_is_node(init_callee, _Name):
                                init_class_name = _py_ast_field_value(
                                    init_callee, "ident", ""
                                )
                                # Constructor calls in a later method cannot
                                # establish the class of the initial value.
                                if ((body_stmt_name == "__init__" and init_class_name in top_level_class_names)
                                        or init_class_name in top_level_valueclass_names):
                                    inferred_ann = _ClassType(
                                        init_class_name,
                                        mod_name,
                                        (),
                                        (),
                                    )
                        assignment_targets = _py_ast_field_value(init_stmt, "targets", ())
                        if not assignment_targets:
                            single_target = _py_ast_field_value(init_stmt, "target", None)
                            assignment_targets = (single_target,) if single_target is not None else ()
                        pending_targets = list(reversed(assignment_targets))
                        while pending_targets:
                            target = pending_targets.pop()
                            if _closed_world_is_node(
                                target,
                                (_TupleExpr, _ListExpr),
                            ):
                                pending_targets.extend(
                                    reversed(
                                        _py_ast_field_value(target, "elems", ())
                                    )
                                )
                                continue
                            target_obj = _py_ast_field_value(target, "obj", None)
                            if not (
                                _closed_world_is_node(target, _Attr)
                                and _closed_world_is_node(target_obj, _Name)
                                and _py_ast_field_value(target_obj, "ident", "")
                                == "self"
                            ):
                                continue
                            target_name = mangle_private_name(
                                stmt_name, _py_ast_field_value(target, "name", ""),
                            )
                            if target_name == "__class__":
                                continue
                            field_names[target_name] = True
                            # Constructor ownership is independent of method
                            # source order and of whether exports can infer its
                            # RHS type. Unknown constructor types stay unknown.
                            if (
                                body_stmt_name != "__init__"
                                and target_name in constructor_field_names
                                and target_name not in declared_field_annotations
                            ):
                                continue
                            # An ordinary class annotation supplies a type only
                            # after an instance write discovers the field; it
                            # does not turn every class attribute into a slot.
                            field_ann = declared_field_annotations.get(target_name, inferred_ann)
                            if field_ann is None:
                                continue
                            field_def = {
                                "name": target_name,
                                "annotation": field_ann,
                                "default": None,
                                "has_default": False,
                                # Only a declaration or a store with an
                                # annotation states the field's type.
                                "inferred": (target_name not in declared_field_annotations
                                             and _export_annotation_or_none(init_stmt) is None),
                            }
                            if target_name not in field_defs:
                                field_defs[target_name] = field_def

                kind = "instance"
                for dec in body_stmt_decorators:
                    if _closed_world_is_node(dec, _Name):
                        dec_ident = _py_ast_field_value(dec, "ident", "")
                        if dec_ident == "staticmethod":
                            kind = "static"
                        elif dec_ident == "classmethod":
                            kind = "classmethod"
                        elif dec_ident == "property":
                            kind = "property_getter"
                if kind == "instance" and implicit_classmethod(body_stmt_name):
                    kind = "classmethod"
                # Without a decorator the verified C ABI factory scan is
                # necessarily empty. Reuse its single exact result for both
                # the existing ABI metadata and the new source proof.
                method_c_abi = (
                    verified_c_abi_export_symbol(ast_mod, body_stmt)
                    if body_stmt_decorators else ""
                )
                method_box_int_abi = (
                    module_box_int_abi
                    if class_is_valueclass
                    else (
                        (module_box_int_abi or _export_func_has_python_int_signature(body_stmt))
                        and not freestanding_int_abi
                        and not method_c_abi
                    )
                )
                methods.append(
                    {
                        "name": body_stmt_name,
                        "symbol": _export_method_symbol(
                            mod_name,
                            stmt_name,
                            body_stmt_name,
                            top_level_func_names,
                        ),
                        "kind": kind,
                        "return_ty": _export_return_type(
                            _export_return_ty_or_none(body_stmt), raw_pointer_names,
                            exact_machine_int=True,
                        ),
                        "returns_none": _export_returns_none(
                            _export_return_ty_or_none(body_stmt)
                        ),
                        "param_types": _export_param_types(
                            body_stmt_args, raw_pointer_names, exact_machine_int=True,
                        ),
                        "call_sig": _export_call_sig(
                            body_stmt_args,
                            mod_name,
                            top_level_func_names,
                            raw_pointer_names,
                            str_default_cells,
                            exact_machine_int=True,
                            functions=functions,
                            class_name=stmt_name,
                            function_name=body_stmt_name,
                        ),
                        "is_async": bool(
                            _py_ast_field_value(body_stmt, "is_async", False)
                        ),
                        "has_return_annotation": bool(_py_ast_field_value(body_stmt, "has_return_annotation", False)),
                        "manual_pointer_abi": manual_pointer_abi,
                        "manual_pointer_abi_symbol": method_c_abi if manual_pointer_abi else "",
                        "box_int_abi": method_box_int_abi,
                        "void_managed_pointer_abi": (
                            kind == "instance" and not class_is_valueclass
                            and not freestanding_int_abi and not method_c_abi
                            and _export_void_managed_parameter_abi(body_stmt, method_box_int_abi)
                        ),
                    }
                )

            # Match local field inference before publishing or inheriting the
            # schema. A cleanup None and an installed value share object
            # storage; neither source order nor the first typed write proves
            # a permanent concrete field type. Copy inherited definitions so
            # a subclass's nullable write cannot change its base's schema.
            if not class_is_valueclass:
                for field_name, field_def in field_defs.items():
                    if (
                        field_name in constructor_none_fields
                        and field_name in constructor_value_fields
                    ):
                        nullable_field_def = dict(field_def)
                        nullable_field_def["annotation"] = _DynType(name="dyn")
                        field_defs[field_name] = nullable_field_def
                    elif (field_def.get("inferred", False)
                          and is_python_scalar_annotation(field_def["annotation"])
                          and not _module_field_stores(ast_mod, field_stores).keeps(
                              stmt_name, field_name, field_def["annotation"])):
                        mixed_field_def = dict(field_def)
                        mixed_field_def["annotation"] = _DynType(name="dyn")
                        field_defs[field_name] = mixed_field_def
                    elif field_name in class_none_defaults:
                        # A plain class default affects reads, but it cannot
                        # create a new instance slot or modify a base schema.
                        nullable_field_def = dict(field_def)
                        nullable_field_def["annotation"] = assignment_storage_annotation(
                            field_def["annotation"], class_none_defaults[field_name], True,
                        )
                        field_defs[field_name] = nullable_field_def
            field_defs = tuple(field_defs.values())
            class_field_defs[stmt_name] = field_defs
            class_field_names[stmt_name] = tuple(field_names)
            init_method = None
            for method in methods:
                if method["name"] == "__init__":
                    init_method = method
                    break
            # Only the declaring class owns these defaults. Merge the base
            # signatures after imports and aliases have been resolved.
            if class_is_dataclass:
                init_sig = [
                    {
                        "name": "self",
                        "kind": "pos",
                        "annotation": None,
                        "default": None,
                        "has_default": False,
                    }
                ]
                init_param_types = [("dyn",)]
                dataclass_spec = dataclass_spec_text(
                    [(name, field["flags"]) for name, field in init_field_defs.items()]
                )
                # Keyword-only fields follow the others in the constructor.
                init_fields = [field for field in init_field_defs.values()
                               if "i" not in field["flags"] and "x" not in field["flags"]]
                init_fields = ([field for field in init_fields if "k" not in field["flags"]]
                               + [field for field in init_fields if "k" in field["flags"]])
                for field in init_fields:
                    field_ann = dataclass_parameter_type(field.get("annotation"))
                    init_sig.append(
                        {
                            "name": field["name"],
                            "kind": "kw_only" if "k" in field["flags"] else "pos",
                            "annotation": (
                                encode_type(field_ann)
                                if field_ann is not None
                                else None
                            ),
                            "default": export_dataclass_factory_default(field["default"], dataclasses_field_binding_names(ast_mod)),
                            "has_default": field["has_default"],
                        }
                    )
                    field_default = field["default"]
                    default_function = _py_ast_field_value(field_default, "func", None)
                    is_factory_default = (
                        _py_ast_field_value(default_function, "ident", "") == "__pcc_dataclass_factory_default__"
                        and _py_ast_field_value(_py_ast_field_value(field_default, "span", None), "file", "") == "<pcc-dataclass-factory>"
                    )
                    if field_default is not None and not _closed_world_is_node(
                        field_default, (_IntLit, _FloatLit, _StrLit, _BoolLit, _NoneLit),
                    ) and not is_factory_default:
                        # Imported calls use the published constructor's
                        # captured signature, not a re-evaluated default AST.
                        init_sig[-1]["default_native_global"] = {
                            "owning_module": mod_name, "name": stmt_name,
                            "attrs": (field["name"],),
                        }
                    if functions is not None:
                        default_cell = export_default_cell(
                            functions, mod_name, stmt_name, "__init__", field["name"], init_sig[-1]["default"], field_ann)
                        if default_cell is not None:
                            init_sig[-1]["default_cell"] = default_cell
                            init_sig[-1]["default_cell_is_factory"] = is_factory(init_sig[-1]["default"])
                    init_factory = _export_default_factory_name(field["default"])
                    if init_factory is not None:
                        init_sig[-1]["default_factory"] = init_factory
                        init_sig[-1]["has_default"] = True
                    init_param_types.append(
                        encode_type(field_ann) if field_ann is not None else ("dyn",)
                    )
                if init_method is not None:
                    # A user constructor controls calls to this class only.
                    # Its children still inherit the declared fields.
                    init_method["dataclass_fields"] = {
                        "param_types": tuple(init_param_types),
                        "call_sig": tuple(init_sig),
                        "dataclass_spec": dataclass_spec,
                    }
                else:
                    methods.append(
                        {
                            "name": "__init__",
                            "symbol": _export_method_symbol(
                                mod_name,
                                stmt_name,
                                "__init__",
                                top_level_func_names,
                            ),
                            "kind": "instance",
                            "return_ty": ("none",),
                            "dataclass_init": True,
                            "dataclass_spec": dataclass_spec,
                            "param_types": tuple(init_param_types),
                            "call_sig": tuple(init_sig),
                            "box_int_abi": module_box_int_abi if class_is_valueclass else not freestanding_int_abi,
                        }
                    )

            if (
                mod_name == "pcc.frontends.python.codegen.layer1"
                and stmt_name == "L1CodeGen"
            ):
                for host_attr_name in L1_CODEGEN_HOST_ATTRS:
                    field_names[host_attr_name] = True

            if mod_name == "pcc.frontends.python.py_ast":
                override_names = _PY_AST_FIELD_NAME_OVERRIDES.get(str(stmt_name))
                if override_names is not None and tuple(field_names) != tuple(
                    override_names
                ):
                    field_names = list(override_names)
                    field_defs = []
                    for override_name in override_names:
                        field_defs.append(
                            {
                                "name": override_name,
                                "annotation": None,
                                "default": None,
                                "has_default": False,
                            }
                        )

            field_types_table = []
            for field_def in field_defs:
                ann = field_def.get("annotation")
                if ann is not None:
                    field_types_table.append(
                        (
                            field_def["name"],
                            encode_type(ann),
                        )
                    )
            if mod_name == "pcc.frontends.python.py_ast":
                field_types_table = []
                for field_name in field_names:
                    field_type_text = _py_ast_field_type_override(
                        str(stmt_name),
                        field_name,
                    )
                    if field_type_text is None:
                        continue
                    field_ty = _normalise_export_annotation_text(field_type_text)
                    if field_ty is not None:
                        field_types_table.append(
                            (
                                field_name,
                                encode_type(field_ty),
                            )
                        )
            base_names = []
            base_origins = []
            subscripted_bases = []
            value_base = False
            for base_index, base in enumerate(stmt_bases):
                base_count = len(base_names)
                # A class of the program that the statement subscripts.
                subscripted = base is not written_bases[base_index]
                if _closed_world_is_node(base, _Subscript):
                    # ``class G(B[int])`` has the bases of ``class G(B)``;
                    # typing's own markers subscribe to nothing.
                    base = _py_ast_field_value(base, "obj", None)
                    if (_py_ast_field_value(base, "ident", "") or _py_ast_field_value(base, "name", "")) in (
                            "Generic", "Protocol"):
                        continue
                base_ident = _py_ast_field_value(base, "ident", "")
                if _closed_world_is_node(base, _Name) and base_ident != "object":
                    base_names.append(base_ident)
                    if base_ident not in top_level_class_names:
                        origin = imported_class_base_name(base_ident, ast_body, stmt, mod_name, src)
                        if origin:
                            base_origins.append((base_ident, origin))
                elif _closed_world_is_node(base, _Attr):
                    qualified_base = qualified_class_base_name(base, ast_body, stmt, mod_name, src)
                    if qualified_base:
                        base_names.append(qualified_base)
                elif not _closed_world_is_node(base, _Name):
                    value_base = True
                if subscripted:
                    subscripted_bases.extend(base_names[base_count:])
            if mod_name == "pcc.frontends.python.py_ast":
                override_bases = _PY_AST_BASE_NAME_OVERRIDES.get(str(stmt_name))
                if override_bases is not None and tuple(base_names) != tuple(
                    override_bases
                ):
                    base_names = list(override_bases)
            # ``__new__ = f`` (a decorated one is split into that form), like
            # a metaclass, leaves no proof of what calling the class returns.
            dynamic_field_layout = body_binds_new
            # isinstance() with this class may have to ask its metaclass.
            asks_metaclass = False
            # A consumer cannot see the metaclass expression or its hooks.
            # Record when its subclasses must select a metaclass before
            # running their bodies. ABC and Protocol checks alone do not.
            inherited_metaclass = False
            for key, value in _py_ast_field_value(stmt, "keywords", ()):
                if key in ("metaclass", "**"):
                    asks_metaclass = True
                    # ABCMeta itself changes neither the instance layout nor
                    # what calling the class returns.
                    if key == "**" or abc_class_role(value, import_origins, rebound_names) != "ABCMeta":
                        dynamic_field_layout = True
                        inherited_metaclass = True
                elif key not in ("total", "closed", "extra_items"):
                    dynamic_field_layout = True
            if body_observes_namespace(stmt):
                # type.__new__ makes such a class (namespace_class_lowering.py).
                dynamic_field_layout = True
            for base in stmt_bases:
                if abc_class_role(base, import_origins, rebound_names) == "ABC":
                    asks_metaclass = True
            # A run-time base value, or a base built from one, gives the
            # class an instance layout known only when its statement runs.
            runtime_layout = False
            for runtime_base in runtime_base_flags(written_bases, base_value_names, top_level_class_names):
                if runtime_base:
                    runtime_layout = True
            for base in stmt_bases:
                if not _closed_world_is_node(base, _Name):
                    continue
                base_export = exports.get(_py_ast_field_value(base, "ident", ""))
                if isinstance(base_export, dict) and base_export.get("runtime_layout", False):
                    runtime_layout = True
            joined = run_time_joins and class_is_joined_at_run_time(stmt)
            if runtime_layout or joined:
                runtime_layout = True
                dynamic_field_layout = True
                asks_metaclass = True
            is_protocol = stmt_name in module_protocol_names
            exports[stmt_name] = {
                "kind": "class",
                "owning_module": mod_name,
                "export_name": stmt_name,
                "class_name": stmt_name,
                "qualified_name": f"{mod_name}.{stmt_name}",
                "base_names": tuple(base_names),
                "base_origins": tuple(base_origins),
                "field_names": tuple(field_names),
                "field_types": tuple(field_types_table),
                "dynamic_field_layout": dynamic_field_layout,
                "runtime_layout": runtime_layout,
                "joined_at_run_time": joined,
                "asks_metaclass": asks_metaclass or is_protocol,
                # typing.Protocol's metaclass, which the classes below share.
                "protocol_metaclass": is_protocol,
                "interface": class_declares_interface(stmt),
                # Annotations naming a protocol are structural (PEP 544).
                "protocol": is_protocol,
                "methods": tuple(methods),
                "valueclass": class_is_valueclass,
                "box_int_abi": module_box_int_abi,
            }
            if full_lift and class_statement_makes_plain_instances(stmt, class_is_dataclass, binding_counts, raw_writes):
                exports[stmt_name][PLAIN_CONSTRUCTOR] = True
            if stmt_name in module_record_names:
                exports[stmt_name]["typed_dict"] = True
            builtin_base = builtin_annotation_base(stmt, annotation_modules, rebound_bases)
            if builtin_base:
                exports[stmt_name]["builtin_annotation_base"] = builtin_base
            if inherited_metaclass:
                exports[stmt_name]["inherited_metaclass"] = True
            if subscripted_bases:
                exports[stmt_name]["subscripted_bases"] = tuple(subscripted_bases)
            if value_base:
                # Only running the statement gives one of the bases.
                exports[stmt_name]["value_base"] = True
            attribute_names = class_attribute_names(stmt_name, stmt_body)
            if attribute_names:
                exports[stmt_name][CLASS_ATTRIBUTE_NAMES] = attribute_names
            if not class_is_valueclass:
                # Retain defaults independently of the storage layout until
                # qualified bases and re-exported classes have been resolved.
                if class_none_defaults:
                    exports[stmt_name]["class_none_defaults"] = tuple(class_none_defaults)
                if default_overrides:
                    exports[stmt_name]["default_overrides"] = tuple(default_overrides)
                if stmt_bases:
                    candidates = []
                    for field_def in field_defs:
                        ann = field_def.get("annotation")
                        if is_python_scalar_annotation(ann):
                            candidates.append(field_def["name"])
                    if candidates:
                        exports[stmt_name]["scalar_default_candidates"] = tuple(candidates)
        # Only verified module imports can qualify an annotation prefix.
        # Do this before sharing export dictionaries with re-exporters: their
        # identically spelled aliases belong to a different lexical owner.
        if annotation_modules:
            for exported in exports.values():
                _qualify_export_annotation_refs(exported, annotation_modules)
        _expand_local_valueclass_export_refs(mod_name, exports)
        native_exports[mod_name] = exports
        annotated_globals[mod_name] = module_annotated_globals
        if module_box_int_abi:
            boxed_int_modules.add(mod_name)
        _profile_end(profile, "build_closed_world_context_module", module_t, mod_name)
        module_index += 1

    # Before re-exporters copy a provider's entries: another module's
    # ``Options.flag = value`` needs the provider's global in object storage.
    assignable_globals = _closed_world_assignable_globals(
        native_exports, annotated_globals, boxed_int_modules, raw_pointer_modules,
    )
    if global_writes_out is not None:
        global_writes_out["writes"] = list(module_attribute_writes)
        global_writes_out["assignable"] = assignable_globals
        global_writes_out["definitions"] = module_definitions
        global_writes_out["subclasses"] = subclasses
        read_sources = set(star_imports.bound)
        if class_statements is not None:
            read_sources.update(class_statements.scopes)
        global_writes_out["star_sources"] = sorted(read_sources)
    elif replaced_names is None:
        replaced = add_readers(
            replaced_definitions(module_attribute_writes, module_definitions), own_sources, "gettext" in module_names)
        if replaced:
            # The names are variables of their modules after all, so the
            # exports and every tree that reads them come out differently.
            return build_closed_world_context(
                src_paths, module_names, profile, lift_indices, merge_exports,
                allow_local_int_abi_proofs, None, program_sources, replaced,
            )
    _closed_world_publish_assigned_globals(
        native_exports, module_attribute_writes, assignable_globals,
    )
    publish_live_globals(native_exports, module_attribute_writes, {
        name for src, name in zip(src_paths, module_names) if _native_stdlib_root_for_path(src) is not None})
    _closed_world_publish_assigned_methods(native_exports, module_attribute_writes)
    publish_inner_subclasses(native_exports, subclasses)

    if merge_exports:
        _merge_closed_world_reexports(
            parsed_modules,
            module_names,
            src_paths,
            native_exports,
        )
        # Qualified aliases and re-exports use the same owning-module identity
        # as class lowering, before inherited layouts traverse the graph.
        for owner_module, owner_exports in native_exports.items():
            for class_info in owner_exports.values():
                if not isinstance(class_info, dict) or class_info.get("kind") != "class":
                    continue
                for names_key in ("base_names", "subscripted_bases"):
                    canonical_bases = []
                    for base_name in class_info.get(names_key, ()):
                        resolved_base = resolve_class_base_export(native_exports, owner_module, base_name)
                        if "." in base_name and resolved_base is not None:
                            base_module, base_info = resolved_base
                            base_name = base_info.get("owning_module", base_module) + "." + base_info["class_name"]
                        canonical_bases.append(base_name)
                    if canonical_bases or names_key == "base_names":
                        class_info[names_key] = tuple(canonical_bases)
        _flatten_closed_world_class_export_fields(native_exports)
        _repair_closed_world_default_global_owners(native_exports)
        _merge_l1_mixin_stack_methods(native_exports)
        _merge_l1_codegen_methods(native_exports)
        # Imported annotation shells cannot be expanded until re-export
        # bindings have converged.  The defining module's first pass handles
        # local classes; this second idempotent pass resolves provider methods
        # that annotate returns/arguments with a valueclass imported from a
        # sibling module while preserving that class's real owning module.
        for visible_module_name, visible_exports in native_exports.items():
            _expand_local_valueclass_export_refs(
                visible_module_name,
                visible_exports,
            )

    # Effect discovery must see the final public binding graph.  In
    # particular, ``from package import parked`` resolves only after package
    # ``__init__`` re-exports have converged.  Publishing the fixed point
    # before that merge silently gives the caller a normal ABI while the leaf
    # has a generator ABI.
    annotate_closed_world_vthread_effects(
        parsed_modules,
        module_names,
        native_exports,
    )

    _mark_closed_world_function_object_exports(
        parsed_modules,
        module_names,
        src_paths,
        native_exports,
    )

    derived_class_map = _closed_world_derived_class_map(native_exports)
    if merge_exports:
        annotate_descendant_class_facts(native_exports)
    return parsed_modules, native_exports, derived_class_map


def _closed_world_derived_class_map(native_exports):
    base_to_derived = {}
    for derived_mod, exports in native_exports.items():
        for class_name, info in exports.items():
            if not isinstance(info, dict) or info.get("kind") != "class":
                continue
            for base_name in info.get("base_names", ()):
                derived_list = base_to_derived.setdefault(base_name, [])
                # Two occurrences already make the base ambiguous, including
                # repeated occurrences of the same derived class.
                if len(derived_list) < 2:
                    derived_list.append((derived_mod, class_name))
    derived_class_map = {}
    for base_name, derived_list in base_to_derived.items():
        if len(derived_list) == 1:
            derived_class_map[base_name] = derived_list[0]
    return derived_class_map


def _merge_l1_mixin_stack_methods(native_exports):
    stack_exports = native_exports.get("pcc.frontends.python.codegen.layer1_mixins")
    if not stack_exports:
        return
    stack_info = stack_exports.get("L1CodeGenMixinStack")
    if not isinstance(stack_info, dict) or stack_info.get("kind") != "class":
        return
    methods = []
    seen = {}
    for method in stack_info.get("methods", ()):
        name = method.get("name") if isinstance(method, dict) else None
        if name is not None:
            seen[name] = True
        methods.append(method)
    for base_name in stack_info.get("base_names", ()):
        for _module_name, exports in native_exports.items():
            base_info = exports.get(base_name)
            if not isinstance(base_info, dict) or base_info.get("kind") != "class":
                continue
            for method in base_info.get("methods", ()):
                name = method.get("name") if isinstance(method, dict) else None
                if name is not None and name in seen:
                    continue
                if name is not None:
                    seen[name] = True
                methods.append(method)
            break
    stack_info["methods"] = tuple(methods)


def _merge_l1_codegen_methods(native_exports):
    layer1_exports = native_exports.get("pcc.frontends.python.codegen.layer1")
    if not layer1_exports:
        return
    l1_info = layer1_exports.get("L1CodeGen")
    if not isinstance(l1_info, dict) or l1_info.get("kind") != "class":
        return
    methods = []
    seen = {}
    for method in l1_info.get("methods", ()):
        name = method.get("name") if isinstance(method, dict) else None
        if name is not None:
            seen[name] = True
        methods.append(method)
    for base_name in l1_info.get("base_names", ()):
        for _module_name, exports in native_exports.items():
            base_info = exports.get(base_name)
            if not isinstance(base_info, dict) or base_info.get("kind") != "class":
                continue
            for method in base_info.get("methods", ()):
                name = method.get("name") if isinstance(method, dict) else None
                if name is not None and name in seen:
                    continue
                if name is not None:
                    seen[name] = True
                methods.append(method)
            break
    l1_info["methods"] = tuple(methods)


def _contextual_host_export_surface(native_exports):
    """Return the compact schema needed to compile L1CodeGen mixin methods."""

    host_module = "pcc.frontends.python.codegen.layer1"
    host_name = "L1CodeGen"
    host_exports = native_exports.get(host_module)
    class_exports = native_exports.get("pcc.frontends.python.codegen.class_gen")
    if not isinstance(host_exports, dict) or not isinstance(class_exports, dict):
        raise ValueError("contextual codegen host exports are unavailable")
    host_info = host_exports.get(host_name)
    class_info = class_exports.get("ClassInfo")
    lowering_info = class_exports.get("ClassLowering")
    for info in (host_info, class_info, lowering_info):
        if not isinstance(info, dict) or info.get("kind") != "class":
            raise ValueError("contextual codegen host class export is unavailable")
    host_surface = {}
    host_surface[host_name] = host_info
    class_surface = {}
    class_surface["ClassInfo"] = class_info
    class_surface["ClassLowering"] = lowering_info
    out = {}
    out[host_module] = host_surface
    out["pcc.frontends.python.codegen.class_gen"] = class_surface
    return out


def _contextual_host_params_for_module(ast_mod, module_name: str):
    """Return helper-function host params that should type as L1CodeGen.

    This is deliberately narrow. It only applies inside codegen modules and
    only to top-level helpers whose first parameter is named ``host``. That
    gives future layer1 helper extractions an explicit host-context path
    without changing ordinary user/program inference.
    """
    module_name = str(module_name or "")
    if not module_name.startswith("pcc.frontends.python.codegen."):
        return None
    out = {}
    from pcc.frontends.python.py_ast import FuncDef as _FuncDef

    for stmt in _py_ast_field_value(ast_mod, "body", ()) or ():
        if not _closed_world_is_node(stmt, _FuncDef):
            continue
        args = _py_ast_field_value(stmt, "args", ()) or ()
        if not args:
            continue
        first = args[0]
        if _py_ast_field_value(first, "name", "") == "host":
            out[_py_ast_field_value(stmt, "name", "")] = ("host",)
    if not out:
        return None
    return out


def count_py_cpy_fallback_calls(ir_text: str) -> int:
    """Count what in ``ir_text`` does not run natively: each call of a
    ``py_cpy_*`` symbol, and each function that compiled to its fail-closed
    stub. A function that needs a CPython value becomes the stub rather
    than a ``py_cpy_*`` call, so counting calls alone would read zero."""
    # Preserve the splitlines per-line predicate without a full line list.
    # Marker-bearing lines are sparse in native IR; inspect each at most once.
    count = ir_text.count("\nstrict.nolib.stub")
    size = len(ir_text)
    position = 0
    line_breaks = "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"
    while position < size:
        marker = ir_text.find("@py_cpy_", position)
        if marker < 0:
            break
        line_start = marker
        while line_start > 0 and ir_text[line_start - 1] not in line_breaks:
            line_start -= 1
        line_end = marker + len("@py_cpy_")
        while line_end < size and ir_text[line_end] not in line_breaks:
            line_end += 1
        if ir_text.find("call ", line_start, line_end) >= 0:
            count += 1
        position = line_end + 1
    return count


def _copy_native_module_exports(exports):
    out = {}
    if exports is None:
        return out
    for key in exports:
        out[key] = exports[key]
    return out


def _module_uses_default_native_exports(module_name: str) -> bool:
    return _default_native_module_exports(module_name) is not None


PROBE_POLICY_STANDALONE = "standalone"


def compile_contextual_per_module_fallback_counts(
    src_paths,
    module_names,
    contextual_modules,
    *,
    ir_scaffold_mode: str,
    emit_ir_dir: Optional[str] = None,
    entry_module: Optional[str] = None,
):
    """Return ``py_cpy_*`` call counts for modules under closed-world context.

    This is the diagnostic counterpart to ``compile_python_multi``. It
    compiles selected modules one at a time with the same export table as the
    full closed-world compile. Contextual mixin Modules additionally receive
    their real host self-type; ordinary closed-world Modules receive sibling
    schemas without any host binding. Raw single-file probing lacks both.
    """
    from pcc.frontends.python.pipeline_dependency_closure import _order_module_inits

    # The entry, its sibling module inits and the program's module set are
    # what compile_python_multi gives each unit; lowering of imports and of
    # module values reads them, so a unit compiled without them is not the
    # unit the real build emits.
    if entry_module is None and module_names:
        entry_module = module_names[0]
    sibling_inits = _order_module_inits(src_paths, module_names, entry_module) if module_names else []
    set_program_modules(module_names or ())
    wanted = []
    for mod_name in contextual_modules:
        wanted.append(mod_name)
    parsed_modules, native_exports, derived_class_map = build_closed_world_context(
        src_paths, module_names, profile=None
    )
    return _contextual_counts_from_exports(
        src_paths, module_names, wanted, parsed_modules, module_names,
        native_exports, derived_class_map, entry_module, sibling_inits,
        ir_scaffold_mode, emit_ir_dir,
    )


def _contextual_counts_from_exports(
    src_paths, module_names, wanted, parsed_modules, parsed_names,
    native_exports, derived_class_map, entry_module, sibling_inits,
    ir_scaffold_mode: str, emit_ir_dir: Optional[str],
):
    """Lower selected bodies with the full program's import and export context.

    The serial builder keeps every body. A worker-based diagnostic can read
    only the requested bodies from the same pass that produced the exports.
    In both cases module_names names the entire program, in source order.
    """
    from pcc.frontends.python.type_infer import infer_module as _infer_module
    from pcc.frontends.python.codegen.layer1 import L1CodeGen as _L1CodeGen

    out = {}
    for ast_mod, mod_name in zip(parsed_modules, parsed_names):
        should_compile = False
        for wanted_name in wanted:
            if mod_name == wanted_name:
                should_compile = True
                break
        if not should_compile:
            continue
        try:
            source_path = ""
            for path, source_module_name in zip(src_paths, module_names):
                if source_module_name == mod_name:
                    source_path = os.path.abspath(path)
                    break
            imports = library_imports(mod_name, source_path)
            external_exports = {}
            for k, v in native_exports.items():
                if k != mod_name and not is_settled(imports, k):
                    external_exports[k] = v
            typed_mod = _infer_module(
                ast_mod,
                external_exports=external_exports,
                derived_class_map=derived_class_map,
                contextual_host_params=_contextual_host_params_for_module(
                    ast_mod,
                    mod_name,
                ),
                own_exports=native_exports.get(mod_name),
            )
            codegen = _L1CodeGen(
                typed_mod,
                emit_cpy_main_exitcode=False,
                ir_scaffold_mode=ir_scaffold_mode,
            )
            codegen._prefer_native_callable_values = True
            if source_path:
                codegen._module_source_path = source_path
            codegen._skip_program_main = mod_name != entry_module
            bind_program_modules(codegen, imports, sibling_inits, set(module_names))
            if mod_name == entry_module:
                from pcc.frontends.python.codegen.module_lifecycle_lowering import owned_program_start_calls
                codegen._program_start_calls = owned_program_start_calls(src_paths, module_names)
            from pcc.frontends.python.codegen.library_files import linked_library_files
            codegen._linked_library_files = linked_library_files(
                src_paths, module_names, mod_name, entry_module)
            if _module_uses_default_native_exports(mod_name):
                codegen_exports = _copy_native_module_exports(
                    codegen._native_module_exports
                )
            else:
                codegen_exports = {}
            for k, v in external_exports.items():
                codegen_exports[k] = v
            codegen._native_module_exports = codegen_exports
            codegen._own_class_descendant_facts = own_class_descendant_facts(
                native_exports.get(mod_name)
            )
            codegen._native_function_object_exports = (
                _closed_world_function_object_exports(native_exports, mod_name)
            )
            codegen._own_object_globals = _closed_world_object_globals(native_exports, mod_name)
            codegen._native_boxed_int_functions = _closed_world_boxed_int_functions(
                native_exports, mod_name,
            )
            ir_text = str(codegen.generate(typed_mod))
            # The serialized text is independent of the completed frontend.
            codegen = None
            out[mod_name] = count_py_cpy_fallback_calls(ir_text)
            if emit_ir_dir is not None:
                # ponytail: caller must pre-create emit_ir_dir. os.makedirs has
                # no no-libpython lowering, and this debug-only IR-dump path
                # would otherwise reintroduce a py_cpy_* fallback into
                # pipeline.py's own per-module ratchet (this function is a
                # test/diagnostic helper — no production caller passes
                # emit_ir_dir). Native os.makedirs is tracked separately.
                ir_name = mod_name.replace(".", "_") + ".ll"
                with open(
                    os.path.join(emit_ir_dir, ir_name),
                    "w",
                    encoding="utf-8",
                ) as f:
                    f.write(ir_text)
        except Exception as exc:
            out[mod_name] = -1
            detail = type(exc).__name__ + ": " + (str(exc) or type(exc).__name__)
            sys.stderr.write("pcc contextual failure " + mod_name + ": " + detail + "\n")
            if emit_ir_dir is not None:
                error_name = mod_name.replace(".", "_") + ".error.txt"
                with open(os.path.join(emit_ir_dir, error_name), "w", encoding="utf-8") as stream:
                    stream.write(detail + "\n")
        finally:
            # Do not overlap the next module with obsolete frontend/text owners.
            codegen = None
            typed_mod = None
            ast_mod = None
            ir_text = ""
    return out
