"""Top-level module generation entrypoint for L1CodeGen."""

from __future__ import annotations

import os
import sys
import time
from typing import Optional

from pcc.frontends.c.codegen.c_varargs import postprocess_varargs_ir
from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Assign, AugAssign, ClassDef, Delete, Raise, DynType, ExprStmt, For, FuncDef, Global, If, ImportFrom, Module, Name, Pass, Stmt, StrLit, Try, While, With
from pcc.frontends.python.py_ast import Call, ListExpr, TupleExpr, augmented_scalar_changes_type
from pcc.frontends.python.builtin_function_values import walrus_target_names
from pcc.frontends.python.codegen.builtin_exceptions import module_bound_builtin_names
from pcc.frontends.python.codegen.core_helpers import builtin_function_names, recursion_counted_names
from pcc.frontends.python.codegen.layer1_support import _absolute_import_from_module, _import_from_binds_nothing_at_runtime, _import_from_module_or_empty, _import_names_from_stmt, _is_import_from_stmt, _is_import_stmt, _split_scaffold_import
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python import pipeline_memory
from pcc.frontends.python.module_inputs import note_function_object
from pcc.frontends.python.codegen.hoist_lowering import hoist_nested_funcdefs
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.debug_info_lowering import debug_source_path
from pcc.frontends.python.codegen.platform_machine_abis import C_LIBRARY_MARKER
from pcc.frontends.python.codegen.runtime_abi import declare_runtime, fit_runtime_calls
from pcc.frontends.python.codegen.typed_int_bounded_proof import compute_bounded_int_abi_function_names
from pcc.frontends.python.codegen.vthread_effect_analysis import (
    UNRESOLVED_CALL_PREFIX,
    classify_vthread_park_boundaries,
    compute_vthread_may_park_callables,
)
from pcc.frontends.python.codegen.vthread_effect_analysis import _lexical_scope_nodes
from pcc.frontends.python.codegen.module_global_lowering import _predeclare_owned_builtin_import_globals
from pcc.frontends.python.codegen.mixed_globals import mixed_module_variables
from pcc.frontends.python.codegen.module_unbound_reads import possibly_unbound_globals
from pcc.frontends.python.codegen.default_cells import declare_default_cells, define_default_cells
from pcc.frontends.python.codegen.str_default_cells import emit_module_str_default_cells
from pcc.frontends.python.pipeline_import_policy import native_builtin_import_from_owns

_UNSAFE_SCAFFOLD_MODULES = frozenset({"pcc.unsafe"})
_TYPE_SCAFFOLD_MODULES = frozenset({"pcc"})
_COMPILE_TIME_SCAFFOLD_MODULES = frozenset(
    {"pcc.runtime.py.py_abi_constants"}
)
_FREESTANDING_MARKER = "__pcc_freestanding__"


def _has_raw_root_scope(host) -> bool:
    for statement in host.ast_module.body:
        if isinstance(statement, Assign):
            for target in statement.targets:
                if isinstance(target, Name) and target.ident in (
                    "__pcc_runtime_port__", "__pcc_freestanding__",
                ):
                    return True
    scopes = [host.ast_module.body]
    while scopes:
        body = scopes.pop()
        for node in _lexical_scope_nodes(body):
            if isinstance(node, (FuncDef, ClassDef)):
                scopes.append(node.body)
            if _is_import_from_stmt(node):
                module = _import_from_module_or_empty(node)
                if host._is_extern_scaffold_import_module(module) or module in ("pcc", "pcc.unsafe"):
                    return True
            elif _is_import_stmt(node):
                for module, alias in node.names:
                    if host._is_extern_scaffold_import_module(module) or module in ("pcc", "pcc.unsafe"):
                        return True
    return False


def _configure_known_root_stores(host) -> None:
    """Select only compiler-emitted managed roots, never the public raw ABI."""
    enabled = (
        str(os.environ.get("PCC_KNOWN_ROOT_STORES", "0")).lower()
        in ("1", "true", "yes", "on")
        and host._known_object_refcounts
        and not host._freestanding_module
        and not host._runtime_port_module
        and not host._module_has_c_abi_export
        and not host._module_uses_raw_int_scaffold
        and not _has_raw_root_scope(host)
    )
    # generate(module=...) can reuse a codegen owner for another ABI domain.
    # Always restore the original declaration before applying this proof.
    for name in ("pcc_gc_store_root", "pcc_gc_store_root_take"):
        selected = name + "_known" if enabled else name
        host.runtime[name] = host.module.globals[selected]


def _is_freestanding_marker_assign(stmt: Stmt) -> bool:
    if not isinstance(stmt, Assign) or len(stmt.targets) != 1:
        return False
    target = stmt.targets[0]
    return isinstance(target, Name) and target.ident in (_FREESTANDING_MARKER, C_LIBRARY_MARKER)


def _codegen_log(parent, enabled: bool, label: str) -> None:
    if not enabled:
        return
    mod_name = parent.ast_module.name or "<module>"
    sys.stderr.write("[pcc.frontends.c.codegen] " + mod_name + ":" + label + "\n")


def _frontend_phase_timing(parent, enabled: bool, phase: str, started: float) -> None:
    if not enabled:
        return
    elapsed_ms = int((time.monotonic() - started) * 1000)
    sys.stderr.write(
        "pcc frontend phase module=" + (parent.ast_module.name or "<module>")
        + " name=" + phase + " elapsed_ms=" + str(elapsed_ms) + "\n"
    )


def _emit_exported_function_adapters(host) -> None:
    """Define the adapter of every module def whose object is exported.

    An importer calls such a function directly while its live binding is the
    function object whose entry is this adapter, so the adapter belongs to
    the export ABI: define it even when module execution stops before the
    ``def`` (an import that fails earlier in the module, for instance).
    """
    exports = getattr(host, "_native_function_object_exports", {})
    module_defs = {}
    for stmt in host.ast_module.body:
        if isinstance(stmt, FuncDef):
            module_defs[stmt.name] = stmt
    duplicates = getattr(host, "_duplicate_module_function_names", set())
    for name, fd in module_defs.items():
        fn = host.functions.get(name)
        if fd.is_async or name in duplicates or not isinstance(fn, ir.Function):
            continue
        adapter = host.module.globals.get(fn.name + "_native_adapter")
        if isinstance(adapter, ir.Function) and not adapter.is_declaration:
            # The ``def`` defined it, whoever else uses the function.
            continue
        if not note_function_object(host.ast_module.name, name, exports.get(name, False)):
            continue
        runtime_args = tuple(arg for arg in fd.args if arg.name != "")
        host._emit_native_func_adapter(name, fn, runtime_args, (), fd.return_ty)


def _emit_declared_method_adapters(host) -> None:
    """Define the method adapters no class statement of this module defined.

    A checked method call compares the live method's native entry with this
    adapter. A class whose namespace publishes its methods differently never
    matches it, but the symbol must exist. The same holds for the methods of
    an exported class, whose adapters an importing module names.
    """
    if host._native_module_exports:
        for stmt in host.ast_module.body:
            if isinstance(stmt, ClassDef):
                info = host.class_lowering.classes.get(stmt.name)
                if info is not None:
                    for method_name in info.methods:
                        if info.method_kinds.get(method_name, "instance") == "instance":
                            host._own_method_adapter(info, method_name)
    declared = host._declared_method_adapters
    while declared:
        name = next(iter(declared))
        orig_name, fn, runtime_args, return_ty = declared[name]
        host._emit_native_func_adapter(orig_name, fn, runtime_args, (), return_ty)


def _iter_module_block_decls(stmt: Stmt, static_bool_condition=None):
    """Yield ``def``/``class`` statements nested in module-scope blocks.

    Python treats ``def`` and ``class`` as executable statements, so packages
    commonly put them under import-time ``if`` blocks. pcc lowers the bodies
    statically, then statement lowering publishes the callable/class binding
    only when its containing path executes.
    """
    if isinstance(stmt, (FuncDef, ClassDef)):
        yield stmt
        return
    if isinstance(stmt, If):
        static_cond = (
            static_bool_condition(stmt.cond)
            if static_bool_condition is not None
            else None
        )
        if static_cond is True:
            selected_bodies = (stmt.body,)
        elif static_cond is False:
            selected_bodies = (stmt.else_body,)
        else:
            selected_bodies = (stmt.body, stmt.else_body)
        for body in selected_bodies:
            for child in body:
                yield from _iter_module_block_decls(child, static_bool_condition)
        return
    if isinstance(stmt, (While, For)):
        for child in stmt.body:
            yield from _iter_module_block_decls(child, static_bool_condition)
        for child in stmt.else_body:
            yield from _iter_module_block_decls(child, static_bool_condition)
        return
    if isinstance(stmt, Try):
        for child in stmt.body:
            yield from _iter_module_block_decls(child, static_bool_condition)
        for handler in stmt.handlers:
            for child in handler.body:
                yield from _iter_module_block_decls(child, static_bool_condition)
        for child in stmt.else_body:
            yield from _iter_module_block_decls(child, static_bool_condition)
        for child in stmt.finally_body:
            yield from _iter_module_block_decls(child, static_bool_condition)
        return
    if isinstance(stmt, With):
        for child in stmt.body:
            yield from _iter_module_block_decls(child, static_bool_condition)


def _iter_module_handler_names(stmt: Stmt):
    """Except-as binds/deletes a module name, without entering child scopes."""
    pending = [stmt]
    while pending:
        current = pending.pop()
        if isinstance(current, (FuncDef, ClassDef)):
            continue
        if isinstance(current, Try):
            for handler in current.handlers:
                if handler.name is not None:
                    yield handler.name
                pending.extend(handler.body)
        for field in ("body", "else_body", "finally_body"):
            pending.extend(getattr(current, field, ()))


def _iter_module_import_froms(stmt: Stmt):
    """``from M import ...`` statements of the module scope, in blocks too."""
    pending = [stmt]
    while pending:
        current = pending.pop()
        if isinstance(current, (FuncDef, ClassDef)):
            continue
        if isinstance(current, ImportFrom):
            yield current
            continue
        if isinstance(current, Try):
            for handler in current.handlers:
                pending.extend(handler.body)
        for field in ("body", "else_body", "finally_body"):
            pending.extend(getattr(current, field, ()))


def _iter_target_names(target):
    """Yield the names that an assignment target binds."""
    targets = [target]
    while targets:
        target = targets.pop()
        if isinstance(target, Name):
            yield target.ident
        elif isinstance(target, (TupleExpr, ListExpr)):
            targets.extend(target.elems)
        elif (isinstance(target, Call) and isinstance(target.func, Name)
              and target.func.ident in ("*", "__starred__")):
            targets.extend(target.args)


def _iter_module_object_target_names(stmt: Stmt):
    """Reserve loop bindings, the names that a with statement unpacks and
    promoted augmented results before scalar writes."""
    pending = [stmt]
    while pending:
        current = pending.pop()
        if isinstance(current, (FuncDef, ClassDef)):
            continue
        if isinstance(current, AugAssign) and isinstance(current.target, Name):
            if augmented_scalar_changes_type(current):
                yield current.target.ident
        elif isinstance(current, For):
            yield from _iter_target_names(current.target)
        elif isinstance(current, With):
            for _context, target in current.items:
                if isinstance(target, (TupleExpr, ListExpr)):
                    yield from _iter_target_names(target)
        if isinstance(current, Try):
            for handler in current.handlers:
                pending.extend(handler.body)
        for field in ("body", "else_body", "finally_body"):
            pending.extend(getattr(current, field, ()))


def _iter_module_block_name_assigns(stmt: Stmt):
    """Yield the names that assignments in a module-scope block bind."""
    if isinstance(stmt, (FuncDef, ClassDef)):
        return
    if isinstance(stmt, Assign):
        for target in stmt.targets:
            yield from _iter_target_names(target)
        return
    if isinstance(stmt, (If, While, For)):
        for child in stmt.body:
            yield from _iter_module_block_name_assigns(child)
        for child in stmt.else_body:
            yield from _iter_module_block_name_assigns(child)
        return
    if isinstance(stmt, Try):
        for child in stmt.body:
            yield from _iter_module_block_name_assigns(child)
        for handler in stmt.handlers:
            for child in handler.body:
                yield from _iter_module_block_name_assigns(child)
        for child in stmt.else_body:
            yield from _iter_module_block_name_assigns(child)
        for child in stmt.finally_body:
            yield from _iter_module_block_name_assigns(child)
        return
    if isinstance(stmt, With):
        for child in stmt.body:
            yield from _iter_module_block_name_assigns(child)


class GenerationLoweringMixin:
    def _reset_generation_module(
        self, module: Module, reuse_initial_ir: bool, retain_text: bool,
    ) -> None:
        """Reset per-generation state, preserving pipeline configuration.

        The private first-use route keeps its IR and declarations; a public
        override replaces them. ClassLowering remains constructor-owned.
        """
        saved_skip_program_main = self._skip_program_main
        saved_freestanding_module = self._freestanding_module
        saved_runtime_port_module = self._runtime_port_module
        saved_sibling_module_inits = self._sibling_module_inits
        saved_native_module_exports = self._native_module_exports
        saved_target_triple = self.module.triple
        saved_data_layout = self.module.data_layout
        debug_input_path = debug_source_path(
            module, self._module_source_path if module is self.ast_module else "",
        )
        setattr(self, "ast_module", module)
        setattr(self, "_ast_body", module.body)
        setattr(self, "_module_bound_builtin_names", module_bound_builtin_names(module))
        setattr(self, "_recursion_counted_names", recursion_counted_names(module))
        setattr(self, "_builtin_function_names", builtin_function_names(module))
        setattr(self, "_try_err_block", None)
        if not reuse_initial_ir:
            setattr(self, "module", ir.Module(name=module.name or "pcc_py_module"))
            self.module.context = ir.Context()
        # Target-sensitive builders inspect their owning module while
        # lowering. Replacing it must preserve the selected ABI, not just
        # restore a target directive after instructions have been emitted.
        self.module.triple = saved_target_triple
        self.module.data_layout = saved_data_layout
        self.module._direct_indexed_retain_text = retain_text
        # Public overrides replace the IR module, so rebuild its owned
        # debug/runtime declarations. The fresh worker route retains the
        # constructor module and its matching declarations instead.
        if not reuse_initial_ir:
            self._di_init(debug_input_path)
            setattr(self, "runtime", declare_runtime(self.module))
            setattr(self, "_printf", self._declare_printf())
        fit_runtime_calls(self.runtime, self.module.triple)
        setattr(self, "functions", {})
        setattr(self, "_funcdef_functions", {})
        setattr(self, "_native_symbol_funcdefs", {})
        setattr(self, "_native_adapter_bodies", {})
        setattr(self, "_declared_method_adapters", {})
        setattr(self, "_live_method_dispatch", False)
        setattr(self, "_known_receiver", "")
        setattr(self, "_exact_class_call", None)
        setattr(self, "_function_definition_ordinals", {})
        setattr(self, "_duplicate_module_function_names", set())
        setattr(self, "_c_abi_export_symbols", set())
        setattr(self, "_module_has_c_abi_export", False)
        setattr(self, "_fn_err_exit_blocks", {})
        setattr(self, "_fn_err_exit_gc_root_names", {})
        setattr(self, "_fn_gc_root_slot_registry", {})
        setattr(self, "_function_root_groups", {})
        setattr(self, "_fn_err_exit_gc_root_slots", {})
        setattr(self, "_fn_err_exit_owned_slots", {})
        setattr(self, "_fn_err_exit_operands", {})
        setattr(self, "_operand_cells", {})
        setattr(self, "_fn_err_exit_finish_blocks", {})
        setattr(self, "_fn_release_blocks", {})
        setattr(self, "_emptied_operand", None)
        setattr(self, "_fn_gc_root_exit_sites", {})
        setattr(self, "_shared_return_exits", {})
        setattr(self, "_post_call_frame_blocks", {})
        setattr(self, "_source_file_lines_cache", {})
        setattr(self, "_owned_dynamic_call_values", set())
        setattr(self, "_raw_runtime_unpack_sinks", [])
        setattr(self, "_last_fresh_direct_native_ctor_value", None)
        marshal.reset_boxed_i64_constants()
        setattr(self, "_fmt_int", None)
        setattr(self, "_fmt_float", None)
        setattr(self, "_fmt_bool_true", None)
        setattr(self, "_fmt_bool_false", None)
        setattr(self, "_str_pool", {})
        setattr(self, "_str_obj_pool", {})
        setattr(self, "_bytes_obj_pool", {})
        setattr(self, "_tuple_obj_pool", {})
        setattr(self, "_static_literal_init_fn", None)
        setattr(self, "_attr_pool", {})
        setattr(self, "_cstr_pool", {})
        setattr(self, "_str_counter", 0)
        setattr(self, "_cstr_counter", 0)
        setattr(self, "_native_lambda_func_counter", 0)
        setattr(self, "_native_lambda_callback_counter", 0)
        setattr(self, "_lambda_counter", [])
        setattr(self, "_class_type_export_cache", {})
        setattr(self, "_class_aliases", {})
        setattr(self, "_extern_bindings", {})
        setattr(self, "_unsafe_bindings", {})
        setattr(self, "_extern_decls", {})
        setattr(self, "_boxed_int_module_global_names", set())
        setattr(self, "_star_function_names", set())
        setattr(self, "_native_module_aliases", {})
        setattr(self, "_native_module_constant_bindings", {})
        setattr(self, "_native_builtin_module_aliases", {})
        setattr(self, "_native_builtin_value_aliases", {})
        setattr(self, "_native_module_attr_globals", {})
        setattr(self, "_native_file_values", set())
        setattr(self, "_native_file_env_flags", {})
        setattr(self, "_native_fileinput_values", set())
        setattr(self, "_native_fileinput_env_flags", {})
        setattr(self, "_weakref_env_flags", {})
        setattr(self, "_cross_module_func_defs", {})
        setattr(self, "_cross_module_identity_decorators", {})
        setattr(self, "_cross_module_static_entries", {})
        setattr(self, "_cross_module_semantic_functions", {})
        setattr(self, "_function_import_alias_undo", [])
        setattr(self, "_module_block_func_defs", {})
        setattr(self, "_module_block_funcdef_ids", set())
        setattr(self, "_unboxed_typed_int_abi_cache", {})
        setattr(self, "_typed_int_abi_call_arg_safety", [])
        setattr(self, "_bounded_int_abi_function_names", [])
        setattr(self, "_funcdef_yield_sentinel_cache", {})
        setattr(self, "_generator_func_names", set())
        setattr(self, "_vthread_may_park_func_ids", set())
        setattr(self, "_vthread_may_park_func_names", set())
        setattr(self, "_vthread_may_park_method_ids", set())
        setattr(self, "_vthread_may_park_method_keys", set())
        setattr(self, "_vthread_may_park_method_names", set())
        setattr(self, "_vthread_rejected_park_boundaries", {})
        setattr(self, "current_class", None)
        setattr(self, "current_method_kind", None)
        setattr(self, "_skip_program_main", saved_skip_program_main)
        setattr(self, "_freestanding_module", saved_freestanding_module)
        setattr(self, "_runtime_port_module", saved_runtime_port_module)
        setattr(self, "_sibling_module_inits", saved_sibling_module_inits)
        setattr(self, "_native_module_exports", saved_native_module_exports)

    def _emit_module_definitions(self, debug_codegen: bool, worker_timing: bool) -> None:
        """Emit top-level function/class bodies in their original source order."""
        detail = (worker_timing and os.environ.get("PCC_PROFILE_WORKER_GC_DETAIL", "") == "1"
                  and pipeline_memory.worker_gc_detail_enabled(self.ast_module.name or "<module>"))
        stmt_index = 0
        for stmt in self.ast_module.body:
            if isinstance(stmt, FuncDef):
                emit_started = time.monotonic() if worker_timing else 0.0
                gc_start = pipeline_memory.worker_gc_detail_stamp() if detail else None
                if worker_timing:
                    sys.stderr.write(
                        "pcc frontend function start module="
                        + (self.ast_module.name or "<module>")
                        + " name="
                        + stmt.name
                        + "\n"
                    )
                _codegen_log(
                    self,
                    debug_codegen,
                    "emit func begin " + str(stmt_index) + " " + stmt.name,
                )
                self._emit_user_function(stmt)
                if detail:
                    pipeline_memory.worker_gc_detail_span(self.ast_module.name or "<module>", "function", stmt.name, gc_start)
                if worker_timing:
                    sys.stderr.write(
                        "pcc frontend function done module="
                        + (self.ast_module.name or "<module>")
                        + " name="
                        + stmt.name
                        + " elapsed_ms="
                        + str(int((time.monotonic() - emit_started) * 1000))
                        + "\n"
                    )
                _codegen_log(
                    self,
                    debug_codegen,
                    "emit func end " + str(stmt_index) + " " + stmt.name,
                )
            elif isinstance(stmt, ClassDef):
                emit_started = time.monotonic() if worker_timing else 0.0
                gc_start = pipeline_memory.worker_gc_detail_stamp() if detail else None
                if worker_timing:
                    sys.stderr.write(
                        "pcc frontend class start module="
                        + (self.ast_module.name or "<module>")
                        + " name="
                        + stmt.name
                        + "\n"
                    )
                _codegen_log(
                    self,
                    debug_codegen,
                    "emit class begin " + str(stmt_index) + " " + stmt.name,
                )
                self.class_lowering.emit_methods(stmt)
                if detail:
                    pipeline_memory.worker_gc_detail_span(self.ast_module.name or "<module>", "class", stmt.name, gc_start)
                if worker_timing:
                    sys.stderr.write(
                        "pcc frontend class done module="
                        + (self.ast_module.name or "<module>")
                        + " name="
                        + stmt.name
                        + " elapsed_ms="
                        + str(int((time.monotonic() - emit_started) * 1000))
                        + "\n"
                    )
                _codegen_log(
                    self,
                    debug_codegen,
                    "emit class end " + str(stmt_index) + " " + stmt.name,
                )
            stmt_index += 1

    def _generate_impl(
        self, module: Optional[Module] = None, reuse_initial_ir: bool = False,
    ) -> str:
        """Lower the AST module to an LLVM IR text blob.

        ``module`` may be supplied to override the one given to the
        constructor, matching the task contract.
        """
        debug_codegen = bool(os.environ.get("PCC_DEBUG_CODEGEN_PHASES"))
        phase_timing = str(
            os.environ.get("PCC_PY_FRONTEND_WORKER_TIMING", "") or ""
        ).strip().lower() in ("1", "true", "yes", "on")
        detail = (phase_timing and os.environ.get("PCC_PROFILE_WORKER_GC_DETAIL", "") == "1"
                  and pipeline_memory.worker_gc_detail_enabled(self.ast_module.name or "<module>"))
        phase_started = time.monotonic() if phase_timing else 0.0
        gc_start = pipeline_memory.worker_gc_detail_stamp() if detail else None


        _codegen_log(self, debug_codegen, "start")
        # Proofs belong to this generation, including generate() without an
        # explicit module. Replace the dict so consumers of the prior
        # generation do not share newly populated proofs.
        setattr(self, "_vthread_binding_cache", {})
        saved_direct_retain_text = getattr(self.module, "_direct_indexed_retain_text", False)
        if module is not None:
            GenerationLoweringMixin._reset_generation_module(
                self, module, reuse_initial_ir, saved_direct_retain_text,
            )
        if self._linked_library_files:
            from pcc.frontends.python.codegen.library_files import bind_library_files

            bind_library_files(self)

        # ``self.class_lowering`` is constructed once in __init__; do
        # NOT reassign here — under pcc-py self-host the default-None
        # → ClassLowering(self) reassignment dropped the new value
        # and made every ``self.class_lowering.X(...)`` fall through
        # to dynamic ``py_cpy_*`` dispatch (forcing libpython).

        # Pre-pass: hoist nested ``def`` blocks out of outer FuncDef /
        # ClassDef method bodies to the module's top level. pcc has
        # no closure-conversion path yet, so the hoisted function is
        # rewritten with a unique ``__nested_<outer>_<name>`` symbol
        # and the original binding in the enclosing body is replaced
        # by an alias-Assign — ``<inner_name> = <hoisted_name>`` —
        # so direct calls ``inner_name(arg)`` continue to route
        # through the existing user-function call path.
        self.class_lowering.prepare_class_init_outlines()
        _codegen_log(self, debug_codegen, "hoist begin")
        hoisted = hoist_nested_funcdefs(self)
        _codegen_log(self, debug_codegen, "hoist end " + str(len(hoisted)))
        # This fixed point must run after closure hoisting (so direct nested
        # calls have their final symbols) and before declarations (so affected
        # functions receive the resumable pointer ABI).  Both the analysis and
        # the resulting lowering are compiled into pcc1; there is no host-only
        # source rewrite in this path.
        _codegen_log(self, debug_codegen, "vthread may-park begin")
        from pcc.frontends.python.codegen import vthread_effect_analysis as _generation_effects

        effect_bundle = _generation_effects._generation_local_vthread_context(
            self.ast_module, self._native_module_exports,
            compute_vthread_may_park_callables, classify_vthread_park_boundaries,
        )
        effect_context = None
        share_effect_rows = False
        if effect_bundle is None:
            park_effects = compute_vthread_may_park_callables(
                self.ast_module, self._native_module_exports,
            )
        else:
            effect_context, share_effect_rows = effect_bundle
            effect_bundle = None
            park_effects = _generation_effects._compute_local_vthread_effects(
                self.ast_module, self._native_module_exports,
                local_context=effect_context, _shared_owned_context=True,
            )
        (
            may_park_ids,
            may_park_names,
            may_park_method_ids,
            may_park_method_keys,
        ) = park_effects
        setattr(self, "_vthread_may_park_func_ids", may_park_ids)
        setattr(self, "_vthread_may_park_func_names", may_park_names)
        setattr(self, "_vthread_may_park_method_ids", may_park_method_ids)
        setattr(self, "_vthread_may_park_method_keys", may_park_method_keys)
        setattr(self, "_vthread_may_park_method_names", _generation_effects.collect_all_method_effect_names(
            self.ast_module, self._native_module_exports, may_park_method_keys,
        ))
        if not share_effect_rows:
            rejected_park_boundaries = classify_vthread_park_boundaries(
                self.ast_module,
                may_park_names,
                self._native_module_exports,
                may_park_method_keys,
            )
        else:
            rejected_park_boundaries = _generation_effects.classify_vthread_park_boundaries(
                self.ast_module,
                may_park_names,
                self._native_module_exports,
                may_park_method_keys,
                _owned_local_context=effect_context,
            )
        effect_context = None
        setattr(
            self,
            "_vthread_rejected_park_boundaries",
            rejected_park_boundaries,
        )
        for method_key in may_park_method_keys:
            reason = rejected_park_boundaries.get(method_key)
            # A call of an ordinary method is an ordinary call: should that
            # method have to wait, it waits without giving up its thread.
            if reason and not reason.startswith(UNRESOLVED_CALL_PREFIX):
                raise L1CodegenError(
                    "may_park method boundary is not statically resumable: "
                    + method_key
                    + ": "
                    + reason
                )
        _codegen_log(
            self,
            debug_codegen,
            "vthread may-park end " + str(len(may_park_names)),
        )

        # ``def`` is an executable rebinding statement.  Distinct same-named
        # definitions need distinct native bodies, and all reads/calls of that
        # name must use the live module binding so an earlier function can
        # escape before the later definition executes.  Preserve source order
        # when declaring the widened globals; set iteration would make host
        # and self-host IR order depend on hash-table details.
        module_func_defs: list[FuncDef] = []
        for candidate in self.ast_module.body:
            if isinstance(candidate, FuncDef):
                module_func_defs.append(candidate)
                continue
            if isinstance(candidate, (Try, With, If, While, For)):
                for decl in _iter_module_block_decls(candidate):
                    if isinstance(decl, FuncDef):
                        module_func_defs.append(decl)

        module_function_counts: dict[str, int] = {}
        for candidate in module_func_defs:
            module_function_counts[candidate.name] = (
                module_function_counts.get(candidate.name, 0) + 1
            )
        duplicate_names: list[str] = []
        duplicate_seen: set[str] = set()
        for candidate in module_func_defs:
            if module_function_counts.get(candidate.name, 0) < 2:
                continue
            if candidate.name in duplicate_seen:
                continue
            duplicate_seen.add(candidate.name)
            duplicate_names.append(candidate.name)
        self._duplicate_module_function_names = set(duplicate_names)
        for duplicate_name in duplicate_names:
            self._ensure_module_global_name(
                duplicate_name,
                DynType(name="dyn"),
            )

        _codegen_log(self, debug_codegen, "module flags raw-int begin")
        setattr(
            self,
            "_module_uses_raw_int_scaffold",
            self._module_imports_raw_int_scaffold(),
        )
        _codegen_log(self, debug_codegen, "module flags raw-int end")
        _codegen_log(self, debug_codegen, "module flags c-abi begin")
        setattr(self, "_module_has_c_abi_export", self._module_imports_c_abi_export())
        _configure_known_root_stores(self)
        _codegen_log(self, debug_codegen, "module flags c-abi end")
        _codegen_log(self, debug_codegen, "module flags typed-int begin")
        setattr(
            self,
            "_bounded_int_abi_function_names",
            compute_bounded_int_abi_function_names(self.ast_module),
        )
        setattr(
            self,
            "_typed_int_abi_call_arg_safety",
            self._compute_typed_int_abi_call_arg_safety(),
        )
        _codegen_log(self, debug_codegen, "module flags typed-int end")
        _codegen_log(self, debug_codegen, "module flags done")

        # Predeclare function/class bodies, then queue every executable
        # module-level statement in source order.  A ``def`` is executable:
        # its callable binding becomes visible at that exact point, including
        # to modules reached through an import cycle.
        main_body: list[Stmt] = []
        module_block_decls: list[Stmt] = []
        declared_module_func_ids: set[int] = set()
        declared_module_classes: set[str] = set()

        # A handler binding has object storage even if an earlier assignment
        # used a scalar. Declare it before module roots and function bodies,
        # so called functions read the same binding and observe its deletion.
        for stmt in self.ast_module.body:
            for binding_name in _iter_module_handler_names(stmt):
                self._ensure_module_global_name(binding_name, DynType(name="dyn"))
                if getattr(self, "_module_del_target_names", None) is None:
                    self._module_del_target_names = set()
                self._module_del_target_names.add(binding_name)

        # Reserve object bindings before an earlier scalar assignment can
        # choose narrower storage. Zero iterations must leave the prior binding
        # unchanged, or leave an absent name unbound.
        for stmt in self.ast_module.body:
            for binding_name in _iter_module_object_target_names(stmt):
                self._ensure_module_global_name(binding_name, DynType(name="dyn"))
                if getattr(self, "_module_del_target_names", None) is None:
                    self._module_del_target_names = set()
                self._module_del_target_names.add(binding_name)

        if not self._freestanding_module and not self._runtime_port_module:
            for binding_name in mixed_module_variables(self.ast_module.body):
                self._ensure_module_global_name(binding_name, DynType(name="dyn"))

        # A typing or abc import stores a name that a module-level statement
        # also assigns only when the name has a run-time value (import
        # lowering); any other such name is unbound until a statement
        # assigns it, so a read checks it instead of loading null.
        for stmt in self.ast_module.body:
            for import_stmt in _iter_module_import_froms(stmt):
                if not _import_from_binds_nothing_at_runtime(import_stmt):
                    continue
                import_module = _import_from_module_or_empty(import_stmt)
                for attr_name, as_name in import_stmt.names:
                    local_name = as_name or attr_name
                    if (attr_name == "*" or not self._compile_time_import_name_is_assigned(local_name)
                            or self._import_stores_compile_time_value(import_module + "." + attr_name, local_name)):
                        continue
                    self._ensure_module_global_name(local_name, DynType(name="dyn"))
                    if getattr(self, "_module_del_target_names", None) is None:
                        self._module_del_target_names = set()
                    self._module_del_target_names.add(local_name)

        # A variable that another module's variable is imported into holds what
        # that one holds, even if a statement before gives it a number or a bool.
        if not self._freestanding_module and not getattr(self, "_runtime_port_module", False):
            for stmt in self.ast_module.body:
                for import_stmt in _iter_module_import_froms(stmt):
                    for attr_name, as_name in import_stmt.names:
                        local_name = as_name or attr_name
                        if attr_name != "*" and self._compile_time_import_name_is_assigned(local_name):
                            self._ensure_module_global_name(local_name, DynType(name="dyn"))

        # A function may run before the module binds a variable that it reads.
        if not self._freestanding_module and not getattr(self, "_runtime_port_module", False):
            if getattr(self, "_module_del_target_names", None) is None:
                self._module_del_target_names = set()
            unbound_names, unbound_classes = possibly_unbound_globals(self.ast_module.body)
            self._module_del_target_names.update(unbound_names)
            self._module_unbound_classes = unbound_classes

        stmt_index = 0
        for stmt in self.ast_module.body:
            if debug_codegen:
                _codegen_log(self, debug_codegen, "declare begin")
            # Record every ``del <name>`` target anywhere in the module,
            # including inside function bodies where ``global x; del x``
            # unbinds a module global.  Only a name deleted somewhere can be
            # unbound, so reads of every other global stay a plain load.
            self._collect_module_del_targets(stmt)
            if isinstance(stmt, FuncDef):
                if (
                    self._freestanding_module
                    and self._func_c_abi_export_symbol(stmt) is None
                ):
                    raise RuntimeError(
                        "freestanding module functions require "
                        "@c_abi_export: "
                        + stmt.name
                    )
                declared_module_func_ids.add(id(stmt))
                self._prescan_function_module_globals(stmt)
                self._declare_user_function(stmt)
                declare_default_cells(self, "", stmt)
                # Closure conversion appends synthetic ``__nested_*``
                # declarations to the module body so their native bodies can
                # be emitted.  They were never source-level module statements:
                # executing them here would evaluate closure/default values in
                # the wrong (module) scope.
                if (
                    not self._freestanding_module
                    and not stmt.name.startswith("__nested_")
                ):
                    main_body.append(stmt)
            elif isinstance(stmt, ClassDef):
                if self._freestanding_module:
                    raise RuntimeError(
                        "freestanding modules do not support class definitions: "
                        + stmt.name
                    )
                declared_module_classes.add(stmt.name)
                for class_stmt in stmt.body:
                    if isinstance(class_stmt, FuncDef):
                        self._prescan_function_module_globals(class_stmt)
                self.class_lowering.declare_class(stmt)
                # Synthetic function-local classes are duplicated at module
                # scope only so their method bodies can be declared/emitted.
                # Their class object must be constructed by the executable
                # ClassDef retained in the enclosing function body.
                if stmt.name not in self._hoisted_class_capture_params:
                    main_body.append(stmt)
            elif _is_import_stmt(stmt) and not _is_import_from_stmt(stmt):
                if self._freestanding_module:
                    raise RuntimeError(
                        "freestanding modules only support scaffold from-imports"
                    )
                for mod_name, as_name in _import_names_from_stmt(stmt):
                    if self._is_test_facade_import_module(mod_name):
                        continue
                    if mod_name in (
                        "builtins",
                        "sys",
                        "os",
                        "time",
                        "string",
                        "platform",
                        "fileinput",
                        "shlex",
                        "math",
                        "codecs",
                        "copy",
                        "functools",
                        "gc",
                        "weakref",
                        "threading",
                        "pcc.virtual_thread",
                        "pcc",
                        "inspect",
                        "contextlib",
                        "contextvars",
                        "warnings",
                        "textwrap",
                    ):
                        self._register_native_builtin_module_alias(
                            as_name or mod_name,
                            mod_name,
                        )
                        continue
                    # ``import os.path`` (no alias): the binding is
                    # ``os`` (top-level), which should still be treated
                    # as the native ``os`` module — register it as an
                    # alias so ``os.path.X(...)`` and ``os.X(...)``
                    # both reach native dispatch.
                    if as_name is None and "." in mod_name:
                        top = mod_name.split(".")[0]
                        if top in (
                            "builtins",
                            "sys",
                            "os",
                            "platform",
                            "fileinput",
                            "shlex",
                            "math",
                            "codecs",
                            "copy",
                            "functools",
                            "gc",
                            "weakref",
                            "threading",
                            "pcc.virtual_thread",
                            "pcc",
                            "inspect",
                            "contextlib",
                            "contextvars",
                            "warnings",
                            "textwrap",
                        ):
                            self._register_native_builtin_module_alias(
                                top,
                                top,
                            )
                            continue
                    native_table = self._native_module_exports
                    if self._native_export_module_in_program(mod_name):
                        local_name = (
                            mod_name.split(".")[0]
                            if as_name is None and "." in mod_name
                            else as_name or mod_name
                        )
                        alias_module = mod_name
                        if as_name is None and "." in mod_name:
                            top_module = mod_name.split(".")[0]
                            if self._native_export_module_in_program(top_module):
                                alias_module = top_module
                        # Class bases are resolved before import execution.
                        # Preserve the same parent binding as _emit_import.
                        self._register_native_module_alias(local_name, alias_module)
                        continue
                    # Match _emit_import's binding convention: bind
                    # the top-level for ``import a.b`` (no alias) so
                    # ``a.b.c`` lookups via getattr succeed.
                    if as_name is None and "." in mod_name:
                        local_name = mod_name.split(".")[0]
                    else:
                        local_name = as_name or mod_name
                    # abc has a runtime-owned module now. Its staging root
                    # is cleared after publication; functions emitted before
                    # module initialization must read the live namespace.
                    if mod_name == "abc" or self._resolve_pcc_native_extension_path(mod_name) is not None:
                        gv = self._native_extension_module_global(local_name)
                        self._native_extension_modules()[local_name] = gv
                        continue
                    self._plan_unprovided_import_global(local_name, mod_name)
                main_body.append(stmt)
            elif _is_import_from_stmt(stmt):
                # Compile-time scaffold imports (pcc.extern / pcc.ir)
                # carry no runtime CPython globals — their names are
                # consumed by codegen during the emit pass. Seed the
                # binding set now so extern decls that follow (and
                # extern calls in user functions) see them.
                import_module = _absolute_import_from_module(stmt)
                runtime_import_stmt = stmt
                # Function bodies are emitted before module initialization.
                # Seed pcc's callable type markers before function bodies while
                # keeping real exports on the normal predeclaration path.
                # So do the names of a line that builtin dispatch owns, such as
                # RLock in "from threading import current_thread, RLock".
                resolved_import = self._resolve_relative_import(stmt)
                if resolved_import == "pcc" or any(
                    native_builtin_import_from_owns(resolved_import, name)
                    for name, _alias in _import_names_from_stmt(stmt)
                ):
                    remaining_import_names = []
                    for binding in _import_names_from_stmt(stmt):
                        member_stmt = ImportFrom(stmt.span, stmt.module, (binding,), stmt.level)
                        if not (
                            (resolved_import == "pcc" or native_builtin_import_from_owns(resolved_import, binding[0]))
                            and self._register_native_builtin_import_from_aliases(member_stmt, resolved_import)
                        ):
                            remaining_import_names.append(binding)
                    stmt = ImportFrom(stmt.span, stmt.module, tuple(remaining_import_names), stmt.level)
                markers, stmt = _split_scaffold_import(self, stmt)
                if markers is not None:
                    self._register_extern_scaffold_imports(markers)
                compile_time_scaffold = (
                    import_module in _COMPILE_TIME_SCAFFOLD_MODULES
                    and import_module in (self._native_module_exports or {})
                )
                if self._freestanding_module and not (
                    stmt is None
                    or import_module in _UNSAFE_SCAFFOLD_MODULES
                    or import_module in _TYPE_SCAFFOLD_MODULES
                    or compile_time_scaffold
                ):
                    raise RuntimeError(
                        "freestanding modules only support imports from "
                        "pcc.extern, pcc.unsafe, and registered compile-time "
                        "scaffolds: "
                        + import_module
                    )
                if stmt is None:
                    pass
                elif self._is_test_facade_import_module(import_module):
                    pass
                elif import_module in _UNSAFE_SCAFFOLD_MODULES:
                    self._register_unsafe_scaffold_imports(stmt)
                elif (_import_from_binds_nothing_at_runtime(stmt)
                      and not self._all_import_from_names_are_native_builtins(stmt, import_module)):
                    # typing, abc, __future__ and click: statement lowering
                    # binds nothing, so no run-time global is planned either.
                    # A typing line that also names a form without a native
                    # alias (from typing import Callable, TypeVar) planned a
                    # CPython global per name that stayed NULL, and TypeVar
                    # calls went through it.
                    if import_module == "typing":
                        self._register_typing_compile_time_aliases(stmt)
                elif _predeclare_owned_builtin_import_globals(self, stmt, None):
                    pass
                elif self._register_native_builtin_import_from_aliases(
                    stmt,
                    self._resolve_relative_import(stmt),
                ):
                    pass
                elif (
                    self._resolve_pcc_native_extension_path(
                        self._resolve_relative_import(stmt)
                    )
                    is not None
                ):
                    resolved_extension = self._resolve_relative_import(stmt)
                    for attr_name, as_name in _import_names_from_stmt(stmt):
                        if attr_name == "*":
                            self._native_extension_star_module_global(
                                resolved_extension
                            )
                            continue
                        local_name = as_name or attr_name
                        gv = self._native_extension_module_global(local_name)
                        self._native_extension_modules()[local_name] = gv
                else:
                    # Multi-file compile: pre-register native sibling
                    # imports in the first pass so user function bodies
                    # emitted immediately after see the extern binding.
                    # The regular CPython-backed side-effect (allocating
                    # a module global) is skipped for native siblings.
                    native_table = self._native_module_exports
                    resolved = (
                        self._resolve_relative_import(stmt)
                        if native_table is not None
                        else None
                    )
                    handled_as_native_submodule = False
                    if native_table is not None:
                        remaining_names = []
                        for attr_name, as_name in _import_names_from_stmt(stmt):
                            full_submodule = self._native_import_from_submodule(
                                resolved,
                                attr_name,
                            )
                            if full_submodule is None:
                                full_submodule = (
                                    self._resolve_relative_import_submodule(
                                        stmt,
                                        resolved,
                                        attr_name,
                                    )
                                )
                            if (
                                full_submodule is not None
                                and self._native_export_module_in_program(full_submodule)
                            ):
                                self._register_native_module_alias(
                                    as_name or attr_name,
                                    full_submodule,
                                )
                                continue
                            remaining_names.append((attr_name, as_name))
                        handled_as_native_submodule = not remaining_names
                    if handled_as_native_submodule:
                        pass
                    elif (
                        native_table is not None
                        and self._has_native_import_from_targets(
                            stmt,
                            resolved,
                        )
                    ):
                        self._predeclare_native_cross_module(
                            stmt,
                            resolved,
                            native_table.get(resolved, {}),
                        )
                    else:
                        for attr_name, as_name in _import_names_from_stmt(stmt):
                            if attr_name == "*":
                                self._plan_unprovided_import_star(resolved_import)
                                continue
                            local_name = as_name or attr_name
                            self._plan_unprovided_import_global(
                                local_name, self._resolve_relative_import(stmt)
                            )
                if not self._freestanding_module:
                    main_body.append(runtime_import_stmt)
            elif isinstance(stmt, (Pass, Global)):
                # Neither does anything at module scope.
                pass
            elif self._freestanding_module and _is_freestanding_marker_assign(stmt):
                # A compile-time contract marker, not a runtime module global.
                pass
            elif (
                self._freestanding_module
                and stmt_index == 0
                and isinstance(stmt, ExprStmt)
                and isinstance(stmt.expr, StrLit)
            ):
                # Module docstrings are compile-time metadata, not executable
                # freestanding state.
                pass
            elif isinstance(stmt, Assign) and self._maybe_register_extern_assign(stmt):
                # Pre-register extern("symbol", ...) decls during the
                # declare pass so user-function bodies emitted next can
                # resolve the extern callable. Do NOT append to
                # main_body — nothing runtime to emit.
                pass
            elif isinstance(stmt, ExprStmt) and self._maybe_define_unsafe_global_stmt(
                stmt
            ):
                # Compile-time data definition for runtime substrate
                # modules. The generated library object must contain the
                # global symbol even though its synthetic main() is later
                # stripped by the runtime Makefile.
                pass
            elif isinstance(
                stmt,
                (ExprStmt, Assign, AugAssign, If, While, For, Try, With, Delete, Raise),
            ):
                if self._freestanding_module:
                    raise RuntimeError(
                        "freestanding modules do not support executable "
                        "module-scope statements: "
                        + type(stmt).__name__
                    )
                # Top-level statements that belong in the synthetic
                # module-main function so they execute at program
                # start. Top-level ``Name = <expr>`` also declares a
                # module-level global so other functions can read it.
                if isinstance(stmt, Assign):
                    self._maybe_register_class_alias_assign(stmt)
                    self._declare_module_globals_for(stmt)
                # A ``:=`` in the statement binds a module global as an
                # assignment does, also inside a comprehension (PEP 572).
                for target_name in sorted(walrus_target_names(stmt)):
                    self._ensure_module_global_name(target_name, DynType("dyn"))
                # Nested Try/With/If bodies may contain ``import X`` /
                # ``from X import Y`` statements whose bindings need to
                # be registered as module globals so downstream function
                # bodies can resolve them. Pre-scan the transitive body
                # for imports without altering runtime semantics.
                if isinstance(stmt, (Try, With, If, While, For)):
                    self._prescan_nested_imports(stmt)
                    for target_name in _iter_module_block_name_assigns(stmt):
                        self._ensure_module_global_name(
                            target_name,
                            DynType("dyn"),
                        )
                    for decl in _iter_module_block_decls(
                        stmt,
                        self._static_bool_condition,
                    ):
                        if isinstance(decl, FuncDef):
                            decl_id = id(decl)
                            if decl_id in declared_module_func_ids:
                                continue
                            declared_module_func_ids.add(decl_id)
                            self._ensure_module_global_name(
                                decl.name,
                                DynType("dyn"),
                            )
                            self._prescan_function_module_globals(decl)
                            self._declare_user_function(decl)
                            self._module_block_func_defs[decl.name] = decl
                            self._module_block_funcdef_ids.add(decl_id)
                            module_block_decls.append(decl)
                            continue
                        if isinstance(decl, ClassDef):
                            if decl.name in declared_module_classes:
                                continue
                            declared_module_classes.add(decl.name)
                            for class_stmt in decl.body:
                                if isinstance(class_stmt, FuncDef):
                                    self._prescan_function_module_globals(class_stmt)
                            self.class_lowering.declare_class(decl)
                            module_block_decls.append(decl)
                main_body.append(stmt)
            elif isinstance(stmt, (Global, Pass)):
                pass
            else:
                mod_name = self.ast_module.name or "<mod>"
                raise NotImplementedError(
                    "Layer 1 only supports top-level FuncDef / ClassDef / "
                    f"Import / Assign / AugAssign / ExprStmt / If / While / "
                    f"For / Try / With / Delete / Raise / Pass / Global at module scope; got {type(stmt).__name__}"
                    f" (in module {mod_name!r}, stmt_index={stmt_index})"
                )
            if debug_codegen:
                _codegen_log(self, debug_codegen, "declare end")
            stmt_index += 1

        # A source function that can be deleted needs the live namespace
        # protocol before ANY function body is emitted. Otherwise an earlier
        # getter can retain the static declaration after a later global del.
        if not (self._freestanding_module or self._runtime_port_module
                or self._module_has_c_abi_export):
            for definition in self.ast_module.body:
                if (isinstance(definition, FuncDef)
                        and definition.name in getattr(self, "_module_del_target_names", ())
                        and not definition.name.startswith("__nested_")):
                    slot = self._native_extension_module_global(definition.name)
                    self._native_extension_modules()[definition.name] = slot
            for name, live in self._own_object_globals.items():
                if live:
                    self._native_extension_modules()[name] = self._native_extension_module_global(name)
        self._predeclare_native_builtin_module_attr_stores(tuple(self.ast_module.body))
        _frontend_phase_timing(self, phase_timing, "prepare", phase_started)
        if detail:
            pipeline_memory.worker_gc_detail_span(self.ast_module.name or "<module>", "generation", "prepare", gc_start)

        # Phase, body and render diagnostics use one decision per generation.
        # Environment changes become visible to the next generation, not halfway
        # through this one's prepare/body boundary.
        worker_timing = phase_timing
        gc_start = pipeline_memory.worker_gc_detail_stamp() if detail else None
        GenerationLoweringMixin._emit_module_definitions(
            self, debug_codegen, worker_timing,
        )
        if detail:
            pipeline_memory.worker_gc_detail_span(self.ast_module.name or "<module>", "generation", "definitions", gc_start)
        phase_started = time.monotonic() if phase_timing else 0.0
        gc_start = pipeline_memory.worker_gc_detail_stamp() if detail else None
        for decl in module_block_decls:
            if isinstance(decl, FuncDef):
                _codegen_log(self, debug_codegen, "emit block func begin " + decl.name)
                self._emit_user_function(decl)
                _codegen_log(self, debug_codegen, "emit block func end " + decl.name)
            elif isinstance(decl, ClassDef):
                _codegen_log(self, debug_codegen, "emit block class begin " + decl.name)
                self.class_lowering.emit_methods(decl)
                _codegen_log(self, debug_codegen, "emit block class end " + decl.name)
        _frontend_phase_timing(self, phase_timing, "block_bodies", phase_started)
        if detail:
            pipeline_memory.worker_gc_detail_span(self.ast_module.name or "<module>", "generation", "block_bodies", gc_start)

        phase_started = time.monotonic() if phase_timing else 0.0
        gc_start = pipeline_memory.worker_gc_detail_stamp() if detail else None
        # Multi-file compile mode: non-entry modules emit a
        # ``_pcc_py_module_top_<mod>()`` initialiser instead of the
        # program entry ``@main``. The entry module's @main is
        # responsible for calling each other module's top-level init
        # before its own body runs.
        if self._freestanding_module:
            pass
        elif self._skip_program_main:
            _codegen_log(self, debug_codegen, "module top init begin")
            self._emit_module_top_init(main_body)
            _codegen_log(self, debug_codegen, "module top init end")
        else:
            _codegen_log(self, debug_codegen, "program main begin")
            self._emit_program_main(main_body)
            _codegen_log(self, debug_codegen, "program main end")
        _frontend_phase_timing(self, phase_timing, "module_init", phase_started)
        if detail:
            pipeline_memory.worker_gc_detail_span(self.ast_module.name or "<module>", "generation", "module_init", gc_start)

        phase_started = time.monotonic() if phase_timing else 0.0
        gc_start = pipeline_memory.worker_gc_detail_stamp() if detail else None
        if not self._freestanding_module:
            _codegen_log(self, debug_codegen, "module teardown begin")
            self._emit_module_teardown()
            _codegen_log(self, debug_codegen, "module teardown end")
            _emit_exported_function_adapters(self)
            _emit_declared_method_adapters(self)

        # Direct-mode shared frame landings reference two module tables whose
        # length is known only now; size them before any rendering/capture.
        self._finalize_traceback_index_tables()
        # Other modules load omitted str defaults from these cells; they may
        # pool literals, so define them before the pool is finalized.
        emit_module_str_default_cells(self)
        define_default_cells(self)
        # The static str literal pool is complete only now as well.
        self._finalize_static_literal_init()
        _frontend_phase_timing(self, phase_timing, "finalize", phase_started)
        if detail:
            pipeline_memory.worker_gc_detail_span(self.ast_module.name or "<module>", "generation", "finalize", gc_start)

        if (
            not saved_direct_retain_text
            and str(os.environ.get("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "") or "")
            .strip().lower() in ("1", "true", "yes", "on")
        ):
            direct_started = time.monotonic() if worker_timing else 0.0
            gc_start = pipeline_memory.worker_gc_detail_stamp() if detail else None
            self._direct_indexed_module = self.module.direct_indexed_module()
            if detail:
                pipeline_memory.worker_gc_detail_span(self.ast_module.name or "<module>", "generation", "direct_capture", gc_start)
            if worker_timing:
                from pcc.ir.direct_indexed_kernel import (
                    direct_indexed_module_cfg_stats,
                    direct_indexed_module_cfg_stats_text,
                )

                sys.stderr.write(
                    "pcc direct indexed capture module="
                    + (self.ast_module.name or "<module>")
                    + " elapsed_ms="
                    + str(int((time.monotonic() - direct_started) * 1000))
                    + " supported_records="
                    + str(self.module._direct_indexed_supported_records)
                    + " fallback_records="
                    + str(self.module._direct_indexed_fallback_records)
                    + "\n"
                )
                # CFG sizing for representation receipts (blocks, edges and
                # the post-call block families), on the same timing channel.
                sys.stderr.write(
                    "pcc direct indexed kernel cfg module="
                    + (self.ast_module.name or "<module>")
                    + " "
                    + direct_indexed_module_cfg_stats_text(
                        direct_indexed_module_cfg_stats(
                            self._direct_indexed_module
                        )
                    )
                    + "\n"
                )
        _codegen_log(self, debug_codegen, "module str begin")
        render_started = time.monotonic() if worker_timing else 0.0
        gc_start = pipeline_memory.worker_gc_detail_stamp() if detail else None
        direct_only = (
            str(os.environ.get("PCC_DIRECT_INDEXED_KERNEL_EMIT", "") or "")
            .strip()
            .lower()
            in ("1", "true", "yes", "on")
            and str(os.environ.get("PCC_TEXT_INDEXED_KERNEL_EMIT", "") or "")
            .strip().lower() not in ("1", "true", "yes", "on")
            and not (
                str(
                    os.environ.get("PCC_DIRECT_INDEXED_KERNEL_VALIDATE", "")
                    or ""
                )
                .strip()
                .lower()
                in ("1", "true", "yes", "on")
            )
        )
        if direct_only and not saved_direct_retain_text:
            out = ""
        else:
            _mark_freestanding_no_builtins(self)
            out = str(self.module)
            out = postprocess_varargs_ir(out)
        if detail:
            pipeline_memory.worker_gc_detail_span(self.ast_module.name or "<module>", "generation", "render", gc_start)
        if worker_timing:
            sys.stderr.write(
                "pcc llvm text render module="
                + (self.ast_module.name or "<module>")
                + " elapsed_ms="
                + str(int((time.monotonic() - render_started) * 1000))
                + "\n"
            )
        _codegen_log(self, debug_codegen, "module str end " + str(len(out)))
        return out


def _mark_freestanding_no_builtins(codegen) -> None:
    """Tell any optimizer not to synthesize libc calls in the runtime.

    A freestanding module or runtime port *is* the libc implementation: it
    defines ``memset``, ``memcpy``, ``bzero`` and friends.  Without a marker,
    an optimizer is entitled to recognize the byte-fill loop inside
    ``@memset`` and rewrite it into a call to ``memset`` -- itself.  A real
    compiler avoids that with ``-ffreestanding``/``-fno-builtin``; the IR
    spelling is the ``"no-builtins"`` function attribute.

    pcc emitted no function attributes at all, which is why this went
    unnoticed: pcc's own pass tier does not perform that transform, so nothing
    in the normal path exercised it.  LLVM's ``default<O2>`` does: applied to
    all 170 runtime archive members it produced a runtime whose every program
    hung at startup, spinning inside ``bzero``.  The gap is in pcc's emission,
    not in the optimizer that found it, and it would bite the first owned pass
    that learns to recognize a memset shape.

    The attribute is rendered after the signature's closing paren, which the
    self backend's function-header decoder ignores, so the self path is
    unaffected.
    """
    if not (
        getattr(codegen, "_freestanding_module", False)
        or getattr(codegen, "_runtime_port_module", False)
    ):
        return
    module = getattr(codegen, "module", None)
    functions = getattr(module, "_functions", None) if module is not None else None
    if not functions:
        return
    for fn in functions:
        if fn.is_declaration:
            continue
        attributes = getattr(fn, "attributes", None)
        if attributes is None:
            continue
        attributes.add('"no-builtins"')
