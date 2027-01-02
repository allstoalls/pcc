"""Closed-world import, re-export, and shallow-lift helpers.

These helpers construct deterministic metadata inputs for the compilation
driver without owning scheduling, backend selection, or artifact publication.
"""
from __future__ import annotations

import json

from pcc.frontends.python import pipeline_ast_wire as _pipeline_ast_wire
from pcc.frontends.python import pipeline_exports as _pipeline_exports
from pcc.driver import paths as _pipeline_paths
from pcc.frontends.python.codegen.class_override_index import (
    ASSIGNED_CONSTRUCTOR, ASSIGNED_METHODS, CONSTRUCTOR_NAMES, PLAIN_CONSTRUCTOR,
)
from pcc.frontends.python.assigned_bases import BASES
from pcc.frontends.python.inner_subclasses import ANY, subclass_rows
from pcc.frontends.python.library_imports import is_settled, library_imports
from pcc.frontends.python.named_attribute_writes import BY_NAME, LIVE_GLOBAL, named_attribute_writes
from pcc.frontends.python.export_meta import encode_type
from pcc.frontends.python.pipeline_modes import PyPipelineError


_package_parts_for_module = _pipeline_paths.package_parts_for_module
_join_dotted_parts = _pipeline_paths.join_dotted_parts
_py_ast_field_names = _pipeline_ast_wire._py_ast_field_names
_py_ast_field_value = _pipeline_ast_wire._py_ast_field_value
_closed_world_is_node = _pipeline_exports._closed_world_is_node
_native_export_to_wire = _pipeline_exports._native_export_to_wire
_native_export_from_wire = _pipeline_exports._native_export_from_wire


def _resolve_ast_import_from_module(src_path: str, mod_name: str, stmt) -> str:
    """Resolve an AST ImportFrom's source module for closed-world exports."""
    level = _py_ast_field_value(stmt, "level", 0) or 0
    module = _py_ast_field_value(stmt, "module", "") or ""
    if level <= 0:
        return module
    cur_pkg = _package_parts_for_module(src_path, mod_name)
    up = level - 1
    if up > len(cur_pkg):
        return module
    base = cur_pkg[: len(cur_pkg) - up]
    if module:
        return _join_dotted_parts(base + module.split("."))
    return _join_dotted_parts(base)


def qualified_class_base_name(base, body, before, mod_name: str, src_path: str) -> str:
    """Resolve an imported Attr base to the module.Class identity spelling."""
    from pcc.frontends.python.py_ast import Attr, Import, ImportFrom, Name

    parts = []
    head = base
    while _closed_world_is_node(head, Attr):
        parts.append(_py_ast_field_value(head, "name", ""))
        head = _py_ast_field_value(head, "obj", None)
    if not parts or not _closed_world_is_node(head, Name):
        return ""
    root = _py_ast_field_value(head, "ident", "")
    owner = ""
    for statement in body:
        if statement is before:
            break
        if _closed_world_is_node(statement, Import):
            for imported, alias in _py_ast_field_value(statement, "names", ()):
                local = alias or imported.split(".", 1)[0]
                if local == root:
                    owner = imported if alias else local
        elif _closed_world_is_node(statement, ImportFrom):
            imported_module = _resolve_ast_import_from_module(src_path, mod_name, statement)
            for imported, alias in _py_ast_field_value(statement, "names", ()):
                if (alias or imported) == root:
                    owner = imported_module + "." + imported
    if not owner:
        return ""
    parts.reverse()
    return owner + "." + ".".join(parts)


def subscripted_class_base_origin(base, value_names, body, before, mod_name: str, src_path: str):
    """The class a subscripted base (``Base[int]``) stands for, or None when
    ``base`` is something else: another expression, a value of the module, or
    one of typing's own forms, which class lowering replaces."""
    from pcc.frontends.python.pipeline_exports import class_base_root
    from pcc.frontends.python.py_ast import Name, Subscript

    root = class_base_root(base)
    if root is None or not _closed_world_is_node(base, Subscript):
        return None
    ident = _py_ast_field_value(root, "ident", "")
    if ident in value_names:
        return None
    origin = _py_ast_field_value(base, "obj", None)
    if _closed_world_is_node(origin, Name):
        qualified = imported_class_base_name(ident, body, before, mod_name, src_path)
    else:
        qualified = qualified_class_base_name(origin, body, before, mod_name, src_path)
    return None if qualified.startswith("typing.") or qualified.startswith("typing_extensions.") else origin


def imported_class_base_name(name: str, body, before, mod_name: str, src_path: str) -> str:
    """The module.name a bare base name denotes when an import of the module
    body binds it ahead of the class statement ``before``, else "".

    Imports guarded by ``if`` or ``try`` count, and a later one replaces an
    earlier one. A name no import spells out may come from a star import; a
    builtin's name keeps its builtin meaning then.
    """
    from pcc.frontends.python.codegen.builtin_exceptions import is_builtin_name
    from pcc.frontends.python.pipeline_import_policy import owned_base_module
    from pcc.frontends.python.py_ast import If, ImportFrom, Try

    named = ""
    starred = ""
    pending = list(reversed(body))
    while pending:
        statement = pending.pop()
        if statement is before:
            break
        if _closed_world_is_node(statement, If):
            pending.extend(reversed(_py_ast_field_value(statement, "else_body", ())))
            pending.extend(reversed(_py_ast_field_value(statement, "body", ())))
        elif _closed_world_is_node(statement, Try):
            pending.extend(reversed(_py_ast_field_value(statement, "finally_body", ())))
            pending.extend(reversed(_py_ast_field_value(statement, "else_body", ())))
            for handler in reversed(_py_ast_field_value(statement, "handlers", ())):
                pending.extend(reversed(_py_ast_field_value(handler, "body", ())))
            pending.extend(reversed(_py_ast_field_value(statement, "body", ())))
        elif _closed_world_is_node(statement, ImportFrom):
            module = _resolve_ast_import_from_module(src_path, mod_name, statement)
            for imported, alias in _py_ast_field_value(statement, "names", ()):
                if imported == "*":
                    if not owned_base_module(module):
                        starred = module + "." + name
                elif (alias or imported) == name:
                    named = module + "." + imported
    if named:
        return named
    if is_builtin_name(name):
        return ""
    return starred


def base_is_run_time_value(native_exports, qualified: str) -> bool:
    """Whether an imported base is a value only running its module gives.

    The module is one of this compile, and either assigns the name or does
    not declare it at all: a star import from a C extension or a write to
    ``globals()`` binds it. Dropping such a base left the class without it.
    An attribute of a class the module declares is such a value too.
    """
    from pcc.frontends.python.pipeline_import_policy import owned_base_module

    module, separator, leaf = qualified.rpartition(".")
    if not separator or owned_base_module(module):
        return False
    exports = native_exports.get(module)
    if exports is None:
        return resolve_class_base_export(native_exports, "", module) is not None
    exported = exports.get(leaf)
    if exported is None:
        return True
    return isinstance(exported, dict) and exported.get("kind") == "module_global"


def resolve_class_base_export(native_exports, owner: str, name: str):
    """Look up a local/re-exported or canonical qualified class identity."""
    exported = native_exports.get(owner, {}).get(name)
    if isinstance(exported, dict) and exported.get("kind") == "class":
        return owner, exported
    module, separator, leaf = name.rpartition(".")
    if separator:
        exported = native_exports.get(module, {}).get(leaf)
        if isinstance(exported, dict) and exported.get("kind") == "class":
            return module, exported
    return None


def _closed_world_star_export_items(src_exports):
    all_info = src_exports.get("__all__")
    all_names = None
    if isinstance(all_info, dict):
        all_names = all_info.get("export_names")
    if all_names is not None:
        items = []
        for export_name in all_names:
            info = src_exports.get(export_name)
            if info is not None:
                items.append((export_name, info))
        return items
    items = []
    for export_name, info in src_exports.items():
        if export_name.startswith("_"):
            continue
        items.append((export_name, info))
    return items


def _closed_world_module_block_assign_targets(stmt):
    from pcc.frontends.python.py_ast import Assign as _Assign
    from pcc.frontends.python.py_ast import ClassDef as _ClassDef
    from pcc.frontends.python.py_ast import For as _For
    from pcc.frontends.python.py_ast import FuncDef as _FuncDef
    from pcc.frontends.python.py_ast import If as _If
    from pcc.frontends.python.py_ast import ListExpr as _ListExpr
    from pcc.frontends.python.py_ast import Name as _Name
    from pcc.frontends.python.py_ast import Try as _Try
    from pcc.frontends.python.py_ast import TupleExpr as _TupleExpr
    from pcc.frontends.python.py_ast import While as _While
    from pcc.frontends.python.py_ast import With as _With

    names = []
    pending = [stmt]
    while pending:
        s = pending.pop()
        if _closed_world_is_node(s, (_FuncDef, _ClassDef)):
            continue
        if _closed_world_is_node(s, _Assign):
            pending_targets = list(_py_ast_field_value(s, "targets", ()))
            while pending_targets:
                target = pending_targets.pop()
                if _closed_world_is_node(target, (_TupleExpr, _ListExpr)):
                    pending_targets.extend(
                        reversed(_py_ast_field_value(target, "elems", ()))
                    )
                    continue
                if _closed_world_is_node(target, _Name):
                    target_name = _py_ast_field_value(target, "ident", "")
                    if target_name:
                        names.append(target_name)
            continue
        if _closed_world_is_node(s, (_If, _While, _For)):
            for child in _py_ast_field_value(s, "else_body", ()):
                pending.append(child)
            for child in _py_ast_field_value(s, "body", ()):
                pending.append(child)
            continue
        if _closed_world_is_node(s, _Try):
            for child in _py_ast_field_value(s, "finally_body", ()):
                pending.append(child)
            for child in _py_ast_field_value(s, "else_body", ()):
                pending.append(child)
            for handler in _py_ast_field_value(s, "handlers", ()):
                for child in _py_ast_field_value(handler, "body", ()):
                    pending.append(child)
            for child in _py_ast_field_value(s, "body", ()):
                pending.append(child)
            continue
        if _closed_world_is_node(s, _With):
            for child in _py_ast_field_value(s, "body", ()):
                pending.append(child)
    return tuple(names)


def _closed_world_module_def_counts(ast_body):
    """Count module-level ``def`` statements per name, in every block branch.

    Codegen gives a name defined more than once body-specific native symbols.
    Counting every branch, including statically dead ones, can only overcount.
    """
    from pcc.frontends.python.py_ast import ClassDef as _ClassDef
    from pcc.frontends.python.py_ast import For as _For
    from pcc.frontends.python.py_ast import FuncDef as _FuncDef
    from pcc.frontends.python.py_ast import If as _If
    from pcc.frontends.python.py_ast import Try as _Try
    from pcc.frontends.python.py_ast import While as _While
    from pcc.frontends.python.py_ast import With as _With

    counts = {}
    pending = list(ast_body)
    while pending:
        s = pending.pop()
        if _closed_world_is_node(s, _FuncDef):
            name = _py_ast_field_value(s, "name", "")
            counts[name] = counts.get(name, 0) + 1
            continue
        if _closed_world_is_node(s, _ClassDef):
            continue
        if _closed_world_is_node(s, (_If, _While, _For)):
            pending.extend(_py_ast_field_value(s, "else_body", ()))
            pending.extend(_py_ast_field_value(s, "body", ()))
            continue
        if _closed_world_is_node(s, _Try):
            pending.extend(_py_ast_field_value(s, "finally_body", ()))
            pending.extend(_py_ast_field_value(s, "else_body", ()))
            for handler in _py_ast_field_value(s, "handlers", ()):
                pending.extend(_py_ast_field_value(handler, "body", ()))
            pending.extend(_py_ast_field_value(s, "body", ()))
            continue
        if _closed_world_is_node(s, _With):
            pending.extend(_py_ast_field_value(s, "body", ()))
    return counts


def _closed_world_dyn_module_global_export(
    mod_name: str,
    target_name: str,
    *,
    box_int_abi: bool | None = None,
) -> dict:
    from pcc.frontends.python.py_ast import DynType as _DynType

    result = {
        "kind": "module_global",
        "owning_module": mod_name,
        "export_name": target_name,
        "value_ty": encode_type(_DynType("dyn")),
    }
    if box_int_abi is not None:
        result["box_int_abi"] = bool(box_int_abi)
    return result


def _merge_dataclass_init(init, bases) -> None:
    """Use the same reverse base order and field overrides as class lowering."""
    from pcc.frontends.python.pipeline_exports import dataclass_spec_fields, dataclass_spec_text

    fields = {}
    for method in list(reversed(bases)) + [init]:
        arguments = {}
        for index, arg in enumerate(method["call_sig"]):
            if index:
                arguments[arg["name"]] = (arg, method["param_types"][index])
        for name, flags in dataclass_spec_fields(method["dataclass_spec"]):
            # A field(init=False) has flags but no constructor argument.
            fields[name] = (flags, arguments.get(name))
    args = [init["call_sig"][0]]
    params = [init["param_types"][0]]
    for keyword_only in (False, True):
        for flags, argument in fields.values():
            if argument is not None and ("k" in flags) == keyword_only:
                # Annotation expansion may rewrite a child argument in place.
                args.append(dict(argument[0]))
                params.append(argument[1])
    init["dataclass_spec"] = dataclass_spec_text([(name, entry[0]) for name, entry in fields.items()])
    init["call_sig"] = tuple(args)
    init["param_types"] = tuple(params)


def _flatten_closed_world_class_export_fields(native_exports) -> None:
    """Resolve each live class export once, including aliases and diamonds."""
    resolved = {}
    visiting = set()

    def resolve(info):
        marker = id(info)
        if marker in resolved:
            return resolved[marker]
        if marker in visiting:
            raise PyPipelineError("cyclic native class base graph: " + info.get("owning_module", "") + "." + info.get("class_name", ""))
        visiting.add(marker)

        names = {}
        types = {}
        none_defaults = {}

        def append_fields(source_info) -> None:
            for field_name in source_info.get("field_names", ()):
                names[field_name] = True
            for field_entry in source_info.get("field_types", ()):
                if isinstance(field_entry, tuple) and len(field_entry) == 2:
                    types[field_entry[0]] = field_entry[1]

        owning_module = info.get("owning_module", "")
        dynamic_field_layout = bool(info.get("dynamic_field_layout", False))
        runtime_layout = bool(info.get("runtime_layout", False))
        asks_metaclass = bool(info.get("asks_metaclass", False))
        protocol_metaclass = bool(info.get("protocol_metaclass", False))
        base_inits = []
        # A class whose own __class_getitem__ answers ``Base[int]`` is no base
        # of that statement: what the hook returns is, known when it runs. A
        # base that is a value may have such a hook.
        custom_subscription = bool(info.pop("value_base", False))
        for method in info.get("methods", ()):
            if method["name"] == "__class_getitem__" and owning_module not in ("typing", "_typing"):
                custom_subscription = True
        subscripted_bases = info.pop("subscripted_bases", ())
        value_bases = []
        base_origins = dict(info.get("base_origins", ()))
        for base_name in info.get("base_names", ()):
            resolved_base = resolve_class_base_export(native_exports, owning_module, base_name)
            if resolved_base is None:
                if base_is_run_time_value(native_exports, base_origins.get(base_name, base_name)):
                    runtime_layout = True
                    # Nobody knows here whether it has a __class_getitem__.
                    custom_subscription = True
                continue
            _base_module, base_info = resolved_base
            base_init = resolve(base_info)
            if base_info.get("custom_subscription", False):
                custom_subscription = True
                if base_name in subscripted_bases:
                    runtime_layout = True
                    value_bases.append(base_name)
                    continue
            if base_init is not None:
                base_inits.append(base_init)
            if base_info.get("dynamic_field_layout", False):
                dynamic_field_layout = True
            if base_info.get("runtime_layout", False):
                runtime_layout = True
            if base_info.get("asks_metaclass", False):
                asks_metaclass = True
            if base_info.get("inherited_metaclass", False):
                info["inherited_metaclass"] = True
            if base_info.get("protocol_metaclass", False):
                protocol_metaclass = True
            if base_info.get("typed_dict", False):
                info["typed_dict"] = True
            if "builtin_annotation_base" in base_info and "builtin_annotation_base" not in info:
                info["builtin_annotation_base"] = base_info["builtin_annotation_base"]
            append_fields(base_info)
            for name in base_info.get("class_none_defaults", ()):
                none_defaults[name] = True
        append_fields(info)
        # Inherited class attributes can be observed before an instance
        # assignment or after deletion. Only join actual Python scalar
        # fields. The encoded width alone cannot distinguish raw C scalars.
        for name in info.pop("default_overrides", ()):
            none_defaults.pop(name, None)
        for name in info.get("class_none_defaults", ()):
            none_defaults[name] = True
        if none_defaults and not info.get("valueclass", False):
            info["class_none_defaults"] = tuple(none_defaults)
        for name in info.pop("scalar_default_candidates", ()):
            if name in none_defaults and name in types:
                types[name] = ("dyn",)

        init = None
        for method in info.get("methods", ()):
            if method.get("dataclass_init", False):
                init = method
            else:
                init = method.get("dataclass_fields")
            if init is not None:
                if base_inits:
                    _merge_dataclass_init(init, base_inits)
                break
        info["field_names"] = tuple(names)
        info["field_types"] = tuple(types.items())
        if custom_subscription:
            info["custom_subscription"] = True
        if value_bases:
            info["base_names"] = tuple(name for name in info["base_names"] if name not in value_bases)
        info["dynamic_field_layout"] = dynamic_field_layout or runtime_layout
        info["runtime_layout"] = runtime_layout
        info["asks_metaclass"] = asks_metaclass or runtime_layout
        info["protocol_metaclass"] = protocol_metaclass
        visiting.remove(marker)
        resolved[marker] = init
        return init

    for module_exports in native_exports.values():
        for info in module_exports.values():
            if isinstance(info, dict) and info.get("kind") == "class":
                resolve(info)


def _record_closed_world_reexport_change(
    changes, exports, name, was_present, previous,
) -> None:
    """Remember a slot's first value without copying metadata or whole tables."""
    marker = id(exports)
    row = changes.get(marker)
    if row is None:
        previous_values = {}
        changes[marker] = (exports, previous_values)
    else:
        previous_values = row[1]
    if name not in previous_values:
        previous_values[name] = (was_present, previous)


def _closed_world_reexport_round_changed(changes) -> bool:
    """Compare complete rounds, not transient writes to the same binding.

    The export tables are internal plain dictionaries with string keys. A
    module can re-export one name repeatedly, or two module names can alias
    the same table. Keep the original writes and order, but compare each
    physical slot only with its first value in this round. Missing and None
    differ because star imports can publish a None-valued binding.

    This detects a stable round boundary, not longer oscillating cycles.
    The sparse log retains overwritten metadata until the round completes.
    """
    for _marker, row in changes.items():
        exports, previous_values = row
        for name, previous in previous_values.items():
            was_present, value = previous
            if not was_present or exports.get(name) is not value:
                return True
    return False


def _closed_world_replaced_imports(src_path, module_name, body) -> dict:
    """The names of a module's top-level from-imports that an import inside a
    block of the module binds to something else: after ``from _slow import f``
    a ``try: from _fast import f`` decides what ``f`` is only when it runs."""
    from pcc.frontends.python.py_ast import For, If, ImportFrom, Try, While, With

    blocks = (For, If, Try, While, With)
    first = {}
    pending = []
    for stmt in body:
        if _closed_world_is_node(stmt, ImportFrom):
            source = _resolve_ast_import_from_module(src_path, module_name, stmt)
            for name, alias in _py_ast_field_value(stmt, "names", ()):
                first[alias or name] = (source, name)
        elif _closed_world_is_node(stmt, blocks):
            pending.append(stmt)
    replaced = {}
    while pending:
        node = pending.pop()
        if _closed_world_is_node(node, ImportFrom):
            source = _resolve_ast_import_from_module(src_path, module_name, node)
            for name, alias in _py_ast_field_value(node, "names", ()):
                local = alias or name
                if local in first and first[local] != (source, name):
                    replaced[local] = True
        elif _closed_world_is_node(node, blocks):
            for field in ("body", "else_body", "finally_body"):
                pending.extend(_py_ast_field_value(node, field, ()) or ())
            for handler in _py_ast_field_value(node, "handlers", ()) or ():
                pending.extend(_py_ast_field_value(handler, "body", ()))
    return replaced
def _platform_star_branches(stmt):
    """The star imports of each branch of ``if sys.platform ...`` and its
    ``elif`` and ``else``, those of the branch that runs on the platform of
    the program, None when that is unknown; ``(None, None)`` for another
    statement."""
    from pcc.frontends.python.py_ast import Attr as _Attr
    from pcc.frontends.python.py_ast import Compare as _Compare
    from pcc.frontends.python.py_ast import If as _If
    from pcc.frontends.python.py_ast import ImportFrom as _ImportFrom
    from pcc.frontends.python.py_ast import StrLit as _StrLit
    from pcc.frontends.python.provider_platform import provider_platform

    branches = []
    running = None
    decided = False
    while True:
        if not isinstance(stmt, _If) or not isinstance(stmt.cond, _Compare):
            return None, None
        tested = stmt.cond.lhs
        if (not isinstance(tested, _Attr) or tested.name != "platform"
                or _py_ast_field_value(tested.obj, "ident", "") not in ("sys", "_sys")):
            return None, None
        named = stmt.cond.rhs.value if isinstance(stmt.cond.rhs, _StrLit) else None
        taken = None
        if named is not None and stmt.cond.op in ("==", "!="):
            taken = (named == provider_platform()) == (stmt.cond.op == "==")
        blocks = [stmt.body]
        following = stmt.else_body
        nested = len(following) == 1 and isinstance(following[0], _If)
        if not nested:
            blocks.append(following)
        for block in blocks:
            branches.append([child for child in block if isinstance(child, _ImportFrom)
                             and any(name == "*" for name, _alias in _py_ast_field_value(child, "names", ()))])
        if not decided:
            if taken:
                running = len(branches) - len(blocks)
            elif taken is False and not nested:
                running = len(branches) - 1
            decided = taken is not False
        if not nested:
            return branches, None if running is None else branches[running]
        stmt = following[0]


def _closed_world_exporting_imports(ast_mod, mod_name, src_path, known_modules):
    """The from-imports of a module body whose names the module exports.

    A module can have one star import for each platform. When it is unknown
    which branch runs and the program has the modules of several, the names
    stay run-time lookups.
    """
    from pcc.frontends.python.py_ast import ImportFrom as _ImportFrom

    found = []
    for stmt in _py_ast_field_value(ast_mod, "body", ()):
        if isinstance(stmt, _ImportFrom):
            found.append(stmt)
            continue
        branches, running = _platform_star_branches(stmt)
        if running is not None:
            found.extend(running)
        if running is not None or not branches or not all(branches):
            continue
        linked = [branch for branch in branches
                  if any(_resolve_ast_import_from_module(src_path, mod_name, child) in known_modules
                         for child in branch)]
        if len(linked) == 1:
            found.extend(linked[0])
    return found


def _merge_closed_world_reexports(
    parsed_modules, module_names, src_paths, native_exports
):
    """Propagate native function/class/constant exports across package re-exports.

    Real packages commonly expose their public API through ``__init__.py`` using
    ``from .mod import name`` and ``from .mod import *``.  Without modelling
    that in the closed-world table, downstream modules see a missing native
    export and fall back to ``py_cpy_import`` even though both sides are compiled
    in the same native invocation.
    """
    module_set = set(module_names)
    module_to_ast = {
        mod_name: ast_mod for mod_name, ast_mod in zip(module_names, parsed_modules)
    }
    module_to_src = {
        mod_name: src_path for mod_name, src_path in zip(module_names, src_paths)
    }

    replaced_names = {}
    changed = True
    while changed:
        round_changes = {}
        for mod_name in module_names:
            ast_mod = module_to_ast.get(mod_name)
            src_path = module_to_src.get(mod_name, "")
            if ast_mod is None:
                continue
            exports = native_exports.setdefault(mod_name, {})
            if mod_name not in replaced_names:
                replaced_names[mod_name] = _closed_world_replaced_imports(
                    src_path, mod_name, _py_ast_field_value(ast_mod, "body", ()))
            for stmt in _closed_world_exporting_imports(ast_mod, mod_name, src_path, module_set):
                src_mod = _resolve_ast_import_from_module(src_path, mod_name, stmt)
                if not src_mod or is_settled(library_imports(mod_name, src_path), src_mod):
                    continue

                # ``from . import submodule`` re-exports a module object, not a
                # function/class binding.  Import lowering already handles that
                # by registering native module aliases, so do not invent an
                # export-table entry for it here.
                for attr_name, as_name in _py_ast_field_value(stmt, "names", ()):
                    if attr_name == "*":
                        src_exports = native_exports.get(src_mod)
                        if not src_exports:
                            continue
                        for export_name, info in _closed_world_star_export_items(
                            src_exports
                        ):
                            if export_name in exports:
                                continue
                            _record_closed_world_reexport_change(
                                round_changes, exports, export_name, False, None,
                            )
                            exports[export_name] = info
                        continue
                    local_name = as_name or attr_name
                    if local_name in replaced_names[mod_name]:
                        continue
                    src_exports = native_exports.get(src_mod)
                    if src_exports and attr_name in src_exports:
                        previous = exports.get(local_name)
                        if previous is not src_exports[attr_name]:
                            _record_closed_world_reexport_change(
                                round_changes, exports, local_name,
                                local_name in exports, previous,
                            )
                            exports[local_name] = src_exports[attr_name]
                        continue
                    full_submodule = f"{src_mod}.{attr_name}"
                    if full_submodule in module_set:
                        continue
        changed = _closed_world_reexport_round_changed(round_changes)


def _closed_world_reexport_edges(
    parsed_modules, module_names, src_paths, all_module_names
):
    module_set = set(all_module_names)
    edges = []
    for mod_name, ast_mod, src_path in zip(module_names, parsed_modules, src_paths):
        if ast_mod is None:
            continue
        imports = library_imports(mod_name, src_path)
        replaced = _closed_world_replaced_imports(src_path, mod_name, _py_ast_field_value(ast_mod, "body", ()))
        for stmt in _closed_world_exporting_imports(ast_mod, mod_name, src_path, module_set):
            src_mod = _resolve_ast_import_from_module(src_path, mod_name, stmt)
            if not src_mod or is_settled(imports, src_mod):
                continue
            for attr_name, as_name in _py_ast_field_value(stmt, "names", ()):
                if attr_name == "*":
                    edges.append((mod_name, src_mod, "*", "", True))
                    continue
                local_name = as_name or attr_name
                full_submodule = f"{src_mod}.{attr_name}"
                if full_submodule in module_set or local_name in replaced:
                    continue
                edges.append((mod_name, src_mod, attr_name, local_name, False))
    return edges


def _closed_world_module_dependencies(
    parsed_modules,
    module_names,
    src_paths,
    all_module_names,
):
    """Publish exact in-bundle import edges from each worker-owned AST."""
    return _closed_world_module_dependencies_with_nodes(
        parsed_modules, module_names, src_paths, all_module_names, None,
    )


def _closed_world_module_dependencies_with_nodes(
    parsed_modules, module_names, src_paths, all_module_names, node_rows,
):
    from pcc.frontends.python.py_ast import Import as _Import
    from pcc.frontends.python.py_ast import ImportFrom as _ImportFrom
    from pcc.frontends.python.py_ast import Type as _Type
    if node_rows is not None:
        from pcc.frontends.python.py_ast import Attr as _Attr

    known_modules = list(all_module_names)
    rows = []
    for ast_mod, module_name, src_path in zip(
        parsed_modules,
        module_names,
        src_paths,
    ):
        dependencies = []
        # What the module's own code looks up is no dependency of it.
        imports = library_imports(module_name, src_path)
        # Only the private owned singleton worker supplies this sink.  Attach
        # it before traversal so the owner can clear it even on an exception.
        marking_nodes = None
        if node_rows is not None:
            marking_nodes = []
            node_rows.append(marking_nodes)

        def add_dependency(candidate: str) -> None:
            resolved = candidate
            if (
                resolved == "pcc.ir.compat"
                and resolved not in known_modules
                and "pcc.ir.ir" in known_modules
            ):
                resolved = "pcc.ir.ir"
            if (
                resolved in known_modules
                and resolved != module_name
                and resolved not in dependencies
                and not is_settled(imports, resolved)
            ):
                dependencies.append(resolved)

        pending = [ast_mod]
        seen = set()
        while pending:
            node = pending.pop()
            if node is None or _closed_world_is_node(node, _Type):
                continue
            if isinstance(node, (tuple, list)):
                pending.extend(node)
                continue
            marker = id(node)
            if marker in seen:
                continue
            seen.add(marker)
            if marking_nodes is not None and isinstance(
                node, (_Import, _ImportFrom, _Attr),
            ):
                marking_nodes.append(node)
            if _closed_world_is_node(node, _Import):
                for imported_name, _as_name in _py_ast_field_value(
                    node, "names", ()
                ):
                    parts = imported_name.split(".")
                    end = len(parts)
                    while end > 0:
                        add_dependency(_join_dotted_parts(parts[:end]))
                        end -= 1
            elif _closed_world_is_node(node, _ImportFrom):
                resolved = _resolve_ast_import_from_module(
                    src_path,
                    module_name,
                    node,
                )
                if resolved == "__future__" and imports is not None:
                    continue  # a directive
                add_dependency(resolved)
                for imported_name, _as_name in _py_ast_field_value(
                    node, "names", ()
                ):
                    if imported_name != "*":
                        add_dependency(
                            _join_dotted_parts([resolved, imported_name])
                        )
            for field_name in _py_ast_field_names(node):
                if field_name in ("annotation", "return_ty", "ty", "span"):
                    continue
                pending.append(_py_ast_field_value(node, field_name, None))
        rows.append((module_name, tuple(dependencies)))
    return tuple(rows)


def _merge_closed_world_reexport_edges(module_names, native_exports, edges):
    edges_by_module: dict[str, list] = {}
    for edge in edges:
        if len(edge) >= 5:
            edges_by_module.setdefault(edge[0], []).append(edge)
    changed = True
    while changed:
        round_changes = {}
        for mod_name in module_names:
            exports = native_exports.setdefault(mod_name, {})
            for edge in edges_by_module.get(mod_name, ()):
                _dst_mod, src_mod, attr_name, local_name, is_star = edge
                src_exports = native_exports.get(src_mod)
                if not src_exports:
                    continue
                if is_star:
                    for export_name, info in _closed_world_star_export_items(
                        src_exports
                    ):
                        if export_name in exports:
                            continue
                        _record_closed_world_reexport_change(
                            round_changes, exports, export_name, False, None,
                        )
                        exports[export_name] = info
                    continue
                if attr_name in src_exports:
                    previous = exports.get(local_name)
                    if previous is not src_exports[attr_name]:
                        _record_closed_world_reexport_change(
                            round_changes, exports, local_name,
                            local_name in exports, previous,
                        )
                        exports[local_name] = src_exports[attr_name]
        changed = _closed_world_reexport_round_changed(round_changes)


def _repair_closed_world_default_global_owners(native_exports) -> None:
    """Point exported function defaults through their original module.

    A module may import ``NAME`` and then use it in a method default. The
    closed-world call signature is built before re-export merging, so its
    initial owner is the importing module even though that module has no
    ``.modvar`` definition for the name. Rebind such references after the
    export graph has converged.
    """
    seen: set[int] = set()

    def visit(value) -> None:
        if isinstance(value, dict):
            marker = id(value)
            if marker in seen:
                return
            seen.add(marker)
            ref = value.get("default_native_global")
            if isinstance(ref, dict):
                owner = str(ref.get("owning_module", ""))
                name = str(ref.get("name", ""))
                source = native_exports.get(owner, {}).get(name)
                if isinstance(source, dict):
                    source_owner = str(source.get("owning_module", owner))
                    source_name = str(source.get("export_name", name))
                    if source_owner != owner or source_name != name:
                        repaired = {
                            "owning_module": source_owner,
                            "name": source_name,
                        }
                        attrs = ref.get("attrs")
                        if attrs:
                            repaired["attrs"] = tuple(attrs)
                        value["default_native_global"] = repaired
                    # The sentinel is reconstructed in the consuming module.
                    # Preserve a scalar global's semantic type so a raw i64,
                    # i1 or double load is not mistaken for a PyObject*.
                    value_ty = source.get("value_ty")
                    if (
                        source.get("kind") == "module_global"
                        and isinstance(value_ty, (tuple, list))
                        and value_ty
                        and value_ty[0] in ("int", "bool", "float")
                    ):
                        value["default_native_global"]["value_ty"] = value_ty
            for child in value.values():
                if isinstance(child, (dict, tuple, list)):
                    visit(child)
            return
        for child in value:
            if isinstance(child, (dict, tuple, list)):
                visit(child)

    visit(native_exports)


def _mark_closed_world_function_object_exports(
    parsed_modules,
    module_names,
    src_paths,
    native_exports,
    known_module_names=None,
):
    """Mark function exports that must exist as runtime objects.

    Direct native calls can use an exported entry point without allocating a
    ``PyFunc``.  Module attribute reads and explicit ``from`` imports cannot:
    they observe a stable Python function object.  Record only those uses so
    metadata-decorated package functions are published when required without
    eagerly wrapping every decorated function in the closed world.
    """
    return _mark_closed_world_function_object_exports_with_nodes(
        parsed_modules, module_names, src_paths, native_exports,
        known_module_names, None,
    )


def _mark_closed_world_function_object_exports_with_nodes(
    parsed_modules, module_names, src_paths, native_exports,
    known_module_names, node_rows,
):
    """Mark function exports that must exist as runtime objects.

    Direct native calls can use an exported entry point without allocating a
    ``PyFunc``.  Module attribute reads and explicit ``from`` imports cannot:
    they observe a stable Python function object.  Record only those uses so
    metadata-decorated package functions are published when required without
    eagerly wrapping every decorated function in the closed world.
    """
    from pcc.frontends.python.py_ast import Attr as _Attr
    from pcc.frontends.python.py_ast import Import as _Import
    from pcc.frontends.python.py_ast import ImportFrom as _ImportFrom
    from pcc.frontends.python.py_ast import Name as _Name
    from pcc.frontends.python.py_ast import Type as _Type

    # This table is small (one entry per closed-world module), and a list is
    # the reliable self-host projection here.  pcc1's set construction can
    # lose string members, causing relative module imports such as
    # ``from . import provider`` to be mistaken for value imports; later
    # ``provider.fn`` reads then never mark ``fn`` as needing a PyFunc object.
    known_modules = list(known_module_names or native_exports.keys())
    uses = []
    use_keys = set()

    def mark(module_name: str, attr_name: str) -> None:
        key = module_name + "\x00" + attr_name
        if key not in use_keys:
            use_keys.add(key)
            uses.append((module_name, attr_name))
        info = native_exports.get(module_name, {}).get(attr_name)
        if isinstance(info, dict) and info.get("kind") == "function":
            info["needs_object"] = True

    def collect_nodes(root):
        pending = [root]
        seen = set()
        out = []
        while pending:
            node = pending.pop()
            if node is None or isinstance(node, _Type):
                continue
            if isinstance(node, (tuple, list)):
                pending.extend(node)
                continue
            marker = id(node)
            if marker in seen:
                continue
            seen.add(marker)
            out.append(node)
            for field_name in _py_ast_field_names(node):
                if field_name in ("annotation", "return_ty", "ty", "span"):
                    continue
                pending.append(_py_ast_field_value(node, field_name, None))
        return out

    def attr_parts(node):
        parts = []
        current = node
        while isinstance(current, _Attr):
            parts.append(_py_ast_field_value(current, "name", ""))
            current = _py_ast_field_value(current, "obj", None)
        if not isinstance(current, _Name):
            return None
        parts.append(_py_ast_field_value(current, "ident", ""))
        parts.reverse()
        return parts

    for position, (ast_mod, mod_name, src_path) in enumerate(zip(
        parsed_modules,
        module_names,
        src_paths,
    )):
        module_aliases = {}
        body = _py_ast_field_value(ast_mod, "body", ())
        nodes = collect_nodes(body) if node_rows is None else node_rows[position]
        for node in nodes:
            if isinstance(node, _Import):
                for imported_name, as_name in _py_ast_field_value(
                    node,
                    "names",
                    (),
                ):
                    local_name = as_name or imported_name.split(".")[0]
                    target_module = (
                        imported_name
                        if as_name is not None
                        else imported_name.split(".")[0]
                    )
                    alias_targets = module_aliases.get(local_name)
                    if alias_targets is None:
                        alias_targets = []
                        module_aliases[local_name] = alias_targets
                    if target_module not in alias_targets:
                        alias_targets.append(target_module)
                continue
            if not isinstance(node, _ImportFrom):
                continue
            resolved = _resolve_ast_import_from_module(src_path, mod_name, node)
            for imported_name, as_name in _py_ast_field_value(
                node,
                "names",
                (),
            ):
                if imported_name == "*":
                    mark(resolved, "*")
                    for export_name, info in native_exports.get(resolved, {}).items():
                        if isinstance(info, dict) and info.get("kind") == "function":
                            mark(resolved, export_name)
                    continue
                local_name = as_name or imported_name
                candidate_module = _join_dotted_parts([resolved, imported_name])
                if candidate_module in known_modules:
                    alias_targets = module_aliases.get(local_name)
                    if alias_targets is None:
                        alias_targets = []
                        module_aliases[local_name] = alias_targets
                    if candidate_module not in alias_targets:
                        alias_targets.append(candidate_module)
                    continue
                mark(resolved, imported_name)

        for node in nodes:
            if not isinstance(node, _Attr):
                continue
            parts = attr_parts(node)
            if not parts or len(parts) < 2:
                continue
            for root_module in module_aliases.get(parts[0], ()):
                owner_module = root_module
                if len(parts) > 2:
                    candidate_module = _join_dotted_parts([root_module] + parts[1:-1])
                    if candidate_module in known_modules:
                        owner_module = candidate_module
                mark(owner_module, parts[-1])
    return tuple(uses)


def _apply_closed_world_function_object_uses(native_exports, uses) -> None:
    for module_name, attr_name in uses:
        exports = native_exports.get(module_name, {})
        if attr_name == "*":
            for info in exports.values():
                if isinstance(info, dict) and info.get("kind") == "function":
                    info["needs_object"] = True
            continue
        info = exports.get(attr_name)
        if isinstance(info, dict) and info.get("kind") == "function":
            info["needs_object"] = True


def _closed_world_function_object_exports(native_exports, module_name: str):
    out = {}
    for export_name, info in native_exports.get(module_name, {}).items():
        if not isinstance(info, dict):
            continue
        if info.get("kind") != "function" or not info.get("needs_object"):
            continue
        if info.get("owning_module", module_name) != module_name:
            continue
        out[export_name] = True
    return out


def _closed_world_boxed_int_functions(native_exports, module_name: str):
    """Carry published object-int ABI decisions back to the defining worker.

    A provider's local literal callers cannot constrain callers in another
    module. This projection is read from the shared export wire, never rebuilt
    by rerunning a module-local range proof in the provider's worker.
    """
    out = {}
    for export_name, info in native_exports.get(module_name, {}).items():
        if not isinstance(info, dict) or info.get("kind") != "function":
            continue
        if info.get("owning_module", module_name) != module_name:
            continue
        if bool(info.get("box_int_abi", False)):
            out[export_name] = True
    return out


def _closed_world_object_globals(native_exports, module_name: str):
    """The globals of a module that its importers read as objects, each with
    whether only the module's namespace has its value (LIVE_GLOBAL).

    The export table is made before type inference and can miss a scalar that
    inference finds (``N = 1 if posix else 2``). The defining module has to
    store what the others load.
    """
    out = {}
    for export_name, info in native_exports.get(module_name, {}).items():
        if isinstance(info, dict) and info.get("kind") == LIVE_GLOBAL:
            out[export_name] = True
        if not isinstance(info, dict) or info.get("kind") != "module_global":
            continue
        value_ty = info.get("value_ty")
        if info.get("owning_module", module_name) == module_name and value_ty and value_ty[0] == "dyn":
            out[export_name] = False
    return out


def _write_reexport_edges_wire(path: str, edges, module_dependencies=(),
                               global_writes=None) -> None:
    payload = {
        "schema": "pcc.frontends.python.reexport_edges.v1",
        "edges": _native_export_to_wire(edges),
        "module_dependencies": _native_export_to_wire(module_dependencies),
    }
    if global_writes:
        # A shard sees only its own modules; the coordinator joins every
        # shard's writes with the providers' globals.
        payload["global_writes"] = {
            "writes": [[path_name, name] for path_name, name in global_writes.get("writes", ())],
            "assignable": dict(global_writes.get("assignable", {})),
            "definitions": dict(global_writes.get("definitions", {})),
            "star_sources": list(global_writes.get("star_sources", ())),
            "subclasses": [list(row) for row in global_writes.get("subclasses", ())],
        }
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(payload))


def _read_reexport_edges_wire(path: str, include_module_dependencies: bool = False):
    with open(path, "r", encoding="utf-8") as f:
        payload = json.loads(f.read())
    if payload.get("schema") != "pcc.frontends.python.reexport_edges.v1":
        raise PyPipelineError("invalid frontend reexport edges file")
    edges = _native_export_from_wire(payload.get("edges", ()))
    if include_module_dependencies:
        dependencies = _native_export_from_wire(
            payload.get("module_dependencies", ())
        )
        return edges, dependencies
    return edges


def _closed_world_raw_import_base(stmt, module_name: str, is_package: bool):
    """The dotted module a raw ``from ... import`` statement imports from."""
    module = stmt.module or ""
    if stmt.level <= 0:
        return module
    parts = module_name.split(".")
    if not is_package:
        parts = parts[:-1]
    drop = stmt.level - 1
    if drop > len(parts):
        return None
    parts = parts[:len(parts) - drop]
    if module:
        parts.append(module)
    return ".".join(parts)


def _closed_world_raw_dotted_path(expr, aliases: dict):
    """The dotted module path an expression names through imports, or None."""
    from pcc.frontends.python.py_parse import _Attr as _PPAttr
    from pcc.frontends.python.py_parse import _Name as _PPName

    names = []
    while type(expr) is _PPAttr:
        names.append(expr.name)
        expr = expr.obj
    if type(expr) is not _PPName:
        return None
    base = aliases.get(expr.ident)
    if base is None:
        return None
    path = base
    index = len(names) - 1
    while index >= 0:
        path = path + "." + names[index]
        index -= 1
    return path


def _closed_world_raw_module_attribute_writes(raw_mod, module_name: str, is_package: bool,
                                              library: bool, source: str) -> tuple:
    """Return module attribute writes, whether the exports need every body, and
    the subclasses the exports do not name (inner_subclasses.subclass_rows).

    They do when a receiver changes its class, and when a constructor has a
    number or bool parameter: whether a field that takes it keeps that type
    depends on all other stores (field_stores.py).

    Cython's Pipeline runs ``Options.cimport_from_pyx = False`` on the module
    that ``from . import Options`` binds, and its CmdLine runs
    ``setattr(Options, name, value)``. Assignments, augmented assignments,
    ``for`` and ``with`` targets and ``setattr`` calls with a literal name
    count, in function and class bodies too. An import anywhere in the module
    binds its alias; a parameter or local of the same name may make a path
    that names no module write, which only keeps a global in object storage.
    The path is the module an import binds; the caller keeps the ones it
    compiles. An assignment to any object but ``self`` has the empty path.
    ``C.__bases__ = value`` has the path of a class C of the module, and
    ``type.__setattr__(C, "__bases__", value)`` counts too (assigned_bases.py).
    """
    from pcc.frontends.python.py_parse import _Assign as _PPAssign
    from pcc.frontends.python.py_parse import _Attr as _PPAttr
    from pcc.frontends.python.py_parse import _AugAssign as _PPAugAssign
    from pcc.frontends.python.py_parse import _Call as _PPCall
    from pcc.frontends.python.py_parse import _ClassDef as _PPClassDef
    from pcc.frontends.python.py_parse import _Expr as _PPExpr
    from pcc.frontends.python.py_parse import _For as _PPFor
    from pcc.frontends.python.py_parse import _FuncDef as _PPFuncDef
    from pcc.frontends.python.py_parse import _If as _PPIf
    from pcc.frontends.python.py_parse import _Import as _PPImport
    from pcc.frontends.python.py_parse import _ImportFrom as _PPImportFrom
    from pcc.frontends.python.py_parse import _List as _PPList
    from pcc.frontends.python.py_parse import _Name as _PPName
    from pcc.frontends.python.py_parse import _Starred as _PPStarred
    from pcc.frontends.python.py_parse import _Str as _PPStr
    from pcc.frontends.python.py_parse import _Try as _PPTry
    from pcc.frontends.python.py_parse import _Tuple as _PPTuple
    from pcc.frontends.python.py_parse import _While as _PPWhile
    from pcc.frontends.python.py_parse import _With as _PPWith

    aliases: dict = {}
    targets: list = []
    setattr_writes: list = []
    needs_bodies = False
    pending = list(raw_mod.body)
    while pending:
        stmt = pending.pop()
        stmt_type = type(stmt)
        if stmt_type is _PPImport:
            for imported, as_name in stmt.names:
                if as_name:
                    aliases[as_name] = imported
                else:
                    root = imported.split(".")[0]
                    aliases[root] = root
        elif stmt_type is _PPImportFrom:
            base = _closed_world_raw_import_base(stmt, module_name, is_package)
            if base is None:
                continue
            for imported, as_name in stmt.names:
                if imported == "*":
                    continue
                aliases[as_name or imported] = base + "." + imported if base else imported
        elif stmt_type is _PPAssign:
            if stmt.has_value:
                targets.append(stmt.target)
        elif stmt_type is _PPAugAssign:
            targets.append(stmt.target)
        elif stmt_type is _PPFor:
            targets.append(stmt.target)
            pending.extend(stmt.body)
            pending.extend(stmt.else_body)
        elif stmt_type is _PPWith:
            for item in stmt.items:
                if item[1] is not None:
                    targets.append(item[1])
            pending.extend(stmt.body)
        elif stmt_type is _PPIf or stmt_type is _PPWhile:
            pending.extend(stmt.body)
            pending.extend(stmt.else_body)
        elif stmt_type is _PPTry:
            pending.extend(stmt.body)
            for handler in stmt.handlers:
                pending.extend(handler[2])
            pending.extend(stmt.else_body)
            pending.extend(stmt.finally_body)
        elif stmt_type is _PPFuncDef or stmt_type is _PPClassDef:
            if stmt_type is _PPFuncDef and stmt.name == "__init__":
                for param in stmt.params:
                    if (len(param) == 4 and type(param[2]) is _PPName
                            and param[2].ident in ("int", "float", "bool", "complex")):
                        needs_bodies = True
            pending.extend(stmt.body)
        elif stmt_type is _PPExpr:
            call = stmt.expr
            if type(call) is _PPCall and len(call.args) == 3 and type(call.args[1]) is _PPStr:
                text = ""
                for raw_text, _is_raw in call.args[1].parts:
                    text = text + raw_text
                called = ""
                if type(call.func) is _PPName:
                    called = call.func.ident
                elif type(call.func) is _PPAttr and text == BASES:
                    called = call.func.name
                if text.isidentifier() and (called == "setattr" or called == "__setattr__"):
                    setattr_writes.append((call.args[0], text))
    writes: list = []
    object_writes: dict = {}
    classes = dict(aliases)
    for stmt in raw_mod.body:
        if type(stmt) is _PPClassDef:
            classes.setdefault(stmt.name, module_name + "." + stmt.name)
    while targets:
        target = targets.pop()
        target_type = type(target)
        if target_type is _PPTuple or target_type is _PPList:
            targets.extend(target.elems)
        elif target_type is _PPStarred:
            targets.append(target.value)
        elif target_type is _PPAttr:
            if target.name == "__class__":
                needs_bodies = True
            path = _closed_world_raw_dotted_path(target.obj, classes if target.name == BASES else aliases)
            if path is not None:
                writes.append((path, target.name))
            elif target.name == BASES or type(target.obj) is not _PPName or target.obj.ident != "self":
                object_writes[target.name] = True
    for receiver, name in setattr_writes:
        if name == "__class__":
            needs_bodies = True
        path = _closed_world_raw_dotted_path(receiver, classes if name == BASES else aliases)
        if path is not None:
            writes.append((path, name))
        else:
            object_writes[name] = True
    for name in object_writes:
        writes.append(("", name))
    if not library:
        writes.extend(named_attribute_writes(source, module_name, classes))
    rows = subclass_rows(raw_mod, module_name, aliases, library, source)
    if any(name == BASES for _path, name in writes):
        # The new bases may be any classes.
        rows.append((module_name, "", [""], [ANY], [ANY]))
    return writes, needs_bodies, rows


def _closed_world_publish_assigned_methods(native_exports, attribute_writes) -> None:
    """Record on each class export its methods that an assignment anywhere in
    the program may replace on the class or hide on an instance:
    ``parser.optionxform = str``. The receiver's class is not known here. A
    class that gets another ``__init__`` or ``__new__`` by its own name has
    ASSIGNED_CONSTRUCTOR."""
    names = {name for path, name in attribute_writes
             if path not in native_exports and not path.startswith(BY_NAME)}
    if not names:
        return
    for path, name in attribute_writes:
        module, _separator, class_name = path.rpartition(".")
        written = native_exports.get(module, {}).get(class_name) if name in CONSTRUCTOR_NAMES else None
        if isinstance(written, dict):
            written.pop(PLAIN_CONSTRUCTOR, None)
            if written.get("kind") == "class":
                written[ASSIGNED_CONSTRUCTOR] = True
    for exports in native_exports.values():
        for info in exports.values():
            if isinstance(info, dict) and info.get("kind") == "class":
                info[ASSIGNED_METHODS] = tuple([
                    method["name"] for method in info.get("methods", ()) if method["name"] in names
                ])


def _closed_world_assignable_globals(native_exports, annotated_globals, boxed_modules,
                                     raw_pointer_modules) -> dict:
    """``{module: [name, ...]}``: the variables another module can assign.

    They are kept as objects then, whatever type their module gives them.
    Only modules with boxed Python ints count. In a module that can hold raw
    pointers (``raw_pointer_modules``) an annotation fixes the storage, and
    the others need a value that is known to be no pointer.
    """
    from pcc.frontends.python.export_meta import decode_type
    from pcc.frontends.python.py_ast import BoolType as _BoolType
    from pcc.frontends.python.py_ast import FloatType as _FloatType

    out: dict = {}
    for module_name, exports in native_exports.items():
        if module_name not in boxed_modules or not isinstance(exports, dict):
            continue
        raw = module_name in raw_pointer_modules
        annotated = annotated_globals.get(module_name, ())
        names = []
        for name, info in exports.items():
            if not isinstance(info, dict) or info.get("kind") not in ("constant", "module_global"):
                continue
            if info.get("owning_module", module_name) != module_name:
                continue
            if info.get("export_name", name) != name:
                continue
            if raw and name in annotated:
                continue
            if raw and info.get("storage_owner") != "managed" and not (
                    "value_ty" in info
                    and isinstance(decode_type(info["value_ty"]), (_BoolType, _FloatType))):
                continue
            names.append(name)
        if names:
            out[module_name] = names
    return out


def _closed_world_publish_assigned_globals(native_exports, attribute_writes, assignable) -> None:
    """Keep in object storage a global that another module assigns.

    ``assignable`` comes from ``_closed_world_assignable_globals``. Its
    export publishes an object slot, which the provider's own inference
    follows (``_published_module_binding_type``): any value may be there when
    a function of the provider reads it. So every reader and writer shares
    one ``PyObject*`` binding. Another export keeps its form and only tells
    that its value is not known at compile time.
    """
    from pcc.frontends.python.py_ast import DynType as _DynType

    for path, name in attribute_writes:
        exports = native_exports.get(path)
        if not isinstance(exports, dict):
            continue
        names = assignable.get(path)
        if names is None or name not in names:
            if name in exports:
                exports[name]["assigned_outside"] = True
            continue
        exports[name] = {
            "kind": "module_global",
            "owning_module": path,
            "export_name": name,
            "value_ty": encode_type(_DynType("dyn")),
            "box_int_abi": True,
            "storage_owner": "managed",
            "assigned_outside": True,
        }


def _read_global_writes_wire(path: str):
    """``(writes, assignable, definitions, subclasses)`` an export shard
    recorded in its edges file."""
    with open(path, "r", encoding="utf-8") as f:
        payload = json.loads(f.read())
    record = payload.get("global_writes") or {}
    writes = []
    for row in record.get("writes", ()):
        writes.append((str(row[0]), str(row[1])))
    assignable = {}
    for module_name, names in (record.get("assignable") or {}).items():
        assignable[str(module_name)] = [str(name) for name in names]
    definitions = {}
    for module_name, names in (record.get("definitions") or {}).items():
        definitions[str(module_name)] = [str(name) for name in names]
    return writes, assignable, definitions, record.get("subclasses", ())


def _read_star_sources_wire(path: str) -> list:
    """The modules whose sources the star imports of an export shard read."""
    with open(path, "r", encoding="utf-8") as f:
        payload = json.loads(f.read())
    record = payload.get("global_writes") or {}
    return [str(name) for name in record.get("star_sources", ())]


def _closed_world_shallow_func_body(lifter, raw_func, include_assigns: bool):
    from pcc.frontends.python.py_parse import _Assign as _PPAssign
    from pcc.frontends.python.py_parse import _Expr as _PPExpr
    from pcc.frontends.python.py_parse import _Str as _PPStr

    out = []
    # Annotations in the body see the function's bindings, as in the full lift.
    ret_ty = lifter.enter_marker_scope(raw_func)
    for raw_stmt in raw_func.body:
        raw_type = type(raw_stmt)
        if raw_type is _PPExpr and type(raw_stmt.expr) is _PPStr and not out:
            out.append(lifter.lift_stmt(raw_stmt))
            continue
        if include_assigns and raw_type is _PPAssign:
            out.append(lifter.lift_stmt(raw_stmt))
    lifter.exit_marker_scope()
    return tuple(out), ret_ty


def _closed_world_shallow_func(lifter, raw_func, body_and_return):
    from pcc.frontends.python import py_ast as _pa

    args_list = []
    for param in raw_func.params:
        args_list.append(lifter._lift_arg(param))
    deco_list = []
    for dec in raw_func.decorators or ():
        deco_list.append(lifter.lift_expr(dec))
    body, ret_ty = body_and_return
    return _pa.FuncDef(
        lifter._span(raw_func.line),
        str(raw_func.name),
        tuple(args_list),
        ret_ty,
        tuple(body),
        tuple(deco_list),
        False,
        bool(raw_func.is_async),
        raw_func.returns is not None,
    )


def _closed_world_shallow_lift_module(raw_mod, filename: str, module_name: str):
    """Lift only the AST surface needed by closed-world export discovery.

    Full function bodies are unnecessary for the native export table. Keeping
    only signatures, decorators, docstrings, class-body assignments, and
    ``__init__`` field assignments avoids lifting most sibling modules in
    parallel codegen workers while preserving the py_ast shape consumed by the
    existing export/re-export logic.
    """
    from pcc.frontends.python.private_names import mangle_class_body
    from pcc.frontends.python.py_lift import _Lifter as _ClosedWorldLifter, _names_dataclass
    from pcc.frontends.python.py_lift import lower_annotation_scopes
    from pcc.frontends.python.py_parse import _Assign as _PPAssign
    from pcc.frontends.python.py_parse import _ClassDef as _PPClassDef
    from pcc.frontends.python.py_parse import _Expr as _PPExpr
    from pcc.frontends.python.py_parse import _FuncDef as _PPFuncDef
    from pcc.frontends.python.py_parse import _Import as _PPImport
    from pcc.frontends.python.py_parse import _ImportFrom as _PPImportFrom
    from pcc.frontends.python.py_parse import _Str as _PPStr
    from pcc.frontends.python import py_ast as _pa

    lower_annotation_scopes(raw_mod)
    lifter = _ClosedWorldLifter(filename)
    # Signatures resolve machine-lane markers through the same bindings as
    # the full lift (py_lift._Lifter.marker_binding), so the exports agree.
    lifter.enter_module(raw_mod, module_name)
    body = []
    docstring = None
    for raw_stmt in raw_mod.body:
        raw_type = type(raw_stmt)
        if raw_type is _PPImportFrom or raw_type is _PPImport:
            # An import can name the owner of a qualified base. Keep the
            # statement so runtime typing aliases and re-exports agree
            # with the full lift even when worker bodies are omitted.
            body.append(lifter.lift_stmt(raw_stmt))
            continue
        if raw_type is _PPAssign:
            body.append(lifter.lift_stmt(raw_stmt))
            continue
        if raw_type is _PPExpr and type(raw_stmt.expr) is _PPStr:
            lifted_expr = lifter.lift_stmt(raw_stmt)
            if docstring is None:
                try:
                    docstring = lifted_expr.expr.value
                except Exception:
                    docstring = None
            body.append(lifted_expr)
            continue
        if raw_type is _PPFuncDef:
            func_body = _closed_world_shallow_func_body(
                lifter,
                raw_stmt,
                include_assigns=False,
            )
            body.append(
                _closed_world_shallow_func(
                    lifter,
                    raw_stmt,
                    func_body,
                )
            )
            continue
        if raw_type is not _PPClassDef:
            continue
        if lifter.runtime_classes:
            raw_stmt = lifter.runtime_classes.get(id(raw_stmt), raw_stmt)

        class_body = []
        decorators = []
        for dec in raw_stmt.decorators:
            decorators.append(lifter.lift_expr(dec))
        lifter.enter_marker_scope(raw_stmt)
        if _names_dataclass(decorators):
            lifter.dataclass_scopes.append(len(lifter.marker_scopes))
        for raw_body_stmt in raw_stmt.body:
            body_type = type(raw_body_stmt)
            if body_type is _PPAssign:
                class_body.append(lifter.lift_stmt(raw_body_stmt))
                continue
            if body_type is _PPFuncDef:
                include_assigns = str(raw_body_stmt.name) == "__init__"
                method_body = _closed_world_shallow_func_body(
                    lifter,
                    raw_body_stmt,
                    include_assigns=include_assigns,
                )
                class_body.append(
                    _closed_world_shallow_func(
                        lifter,
                        raw_body_stmt,
                        method_body,
                    )
                )
        if _names_dataclass(decorators):
            lifter.dataclass_scopes.pop()
        lifter.exit_marker_scope()
        bases = []
        keywords = []
        for base in raw_stmt.bases:
            if (
                isinstance(base, tuple)
                and len(base) == 4
                and base[0] == "__pcc_kwarg__"
            ):
                keywords.append((base[1], lifter.lift_expr(base[2])))
                continue
            bases.append(lifter.lift_expr(base))
        body.append(
            _pa.ClassDef(
                lifter._span(raw_stmt.line),
                str(raw_stmt.name),
                tuple(bases),
                tuple(keywords),
                # The full lift mangles private names; the exports agree.
                mangle_class_body(str(raw_stmt.name), tuple(class_body)),
                tuple(decorators),
            )
        )
    return _pa.Module(module_name, tuple(body), docstring)


def _closed_world_is_identity_decorator(stmt) -> bool:
    """Whether all that a function does is return its first argument.

    An imported decorator of this kind need not be called: the definition
    binds its own function. One that also stores something, such as an
    attribute of the function, runs like any other decorator.
    """
    from pcc.frontends.python.py_ast import ExprStmt as _ExprStmt
    from pcc.frontends.python.py_ast import Name as _Name
    from pcc.frontends.python.py_ast import Return as _Return
    from pcc.frontends.python.py_ast import StrLit as _StrLit

    args = _py_ast_field_value(stmt, "args", ())
    if not args:
        return False
    first_arg = args[0]
    if _py_ast_field_value(first_arg, "kind", "") not in ("pos", "pos_only"):
        return False
    first_name = _py_ast_field_value(first_arg, "name", "")
    if not first_name:
        return False
    body = _py_ast_field_value(stmt, "body", ())
    if not body:
        return False
    for prefix_stmt in body[:-1]:
        if not _closed_world_is_node(prefix_stmt, _ExprStmt):
            return False
        if not _closed_world_is_node(_py_ast_field_value(prefix_stmt, "expr", None), _StrLit):
            return False
    final_stmt = body[-1]
    if not _closed_world_is_node(final_stmt, _Return):
        return False
    return_value = _py_ast_field_value(final_stmt, "value", None)
    return _closed_world_is_node(return_value, _Name) and (
        _py_ast_field_value(return_value, "ident", "") == first_name
    )


# Keep defining-module reader identities, not caller-supplied identity tokens.
_OWNED_EXPORT_FIELD_NAMES = _py_ast_field_names
_OWNED_EXPORT_FIELD_VALUE = _py_ast_field_value
_OWNED_EXPORT_IS_NODE = _closed_world_is_node
_OWNED_EXPORT_RESOLVE_FROM = _resolve_ast_import_from_module
_OWNED_EXPORT_PACKAGE_PARTS = _package_parts_for_module
_OWNED_EXPORT_JOIN_PARTS = _join_dotted_parts


def _closed_world_owned_export_metadata(
    parsed_modules, module_names, src_paths, all_module_names, native_exports,
):
    """Adjacent dependency/full-mark reuse for the canonical owned worker.

    The facade authenticates the producer and every intervening callback.
    Its freshly parsed/lifted AST has not escaped to custom callbacks.  The
    exact root checks below narrow that ownership contract; they do not prove
    arbitrary user-supplied descendants immutable.  Direct APIs never use it.
    Return None when the narrow route is unavailable, without reading nodes.
    """
    from pcc.frontends.python.py_ast import Module

    if (type(parsed_modules) is not list or len(parsed_modules) != 1
            or type(module_names) is not list or len(module_names) != 1
            or type(src_paths) is not list or len(src_paths) != 1
            or type(all_module_names) is not list
            or type(native_exports) is not dict):
        return None
    module = parsed_modules[0]
    if (type(module) is not Module or type(module.body) is not tuple
            or type(module.name) is not str
            or (module.docstring is not None and type(module.docstring) is not str)
            or type(module_names[0]) is not str or type(src_paths[0]) is not str):
        return None
    for name in all_module_names:
        if type(name) is not str:
            return None
    try:
        ordinary_readers = (
            _py_ast_field_names is _OWNED_EXPORT_FIELD_NAMES
            and _py_ast_field_value is _OWNED_EXPORT_FIELD_VALUE
            and _closed_world_is_node is _OWNED_EXPORT_IS_NODE
            and _resolve_ast_import_from_module is _OWNED_EXPORT_RESOLVE_FROM
            and _package_parts_for_module is _OWNED_EXPORT_PACKAGE_PARTS
            and _join_dotted_parts is _OWNED_EXPORT_JOIN_PARTS
        )
    except NameError:
        return None
    if not ordinary_readers:
        return None
    node_rows = []
    try:
        dependencies = _closed_world_module_dependencies_with_nodes(
            parsed_modules, module_names, src_paths, all_module_names, node_rows,
        )
        uses = _mark_closed_world_function_object_exports_with_nodes(
            parsed_modules, module_names, src_paths, native_exports,
            all_module_names, node_rows,
        )
        return dependencies, uses
    finally:
        # Release this extra list before encoding and on exception tracebacks.
        for nodes in node_rows:
            nodes.clear()
        node_rows.clear()
