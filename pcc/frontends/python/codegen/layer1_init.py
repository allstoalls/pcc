"""Constructor-state initialization for ``L1CodeGen``."""

from __future__ import annotations

import os

from pcc.frontends.python.thread_runtime_config import implicit_thread_safepoints_enabled
from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import FuncDef, Module, Type
from pcc.frontends.python.codegen.class_gen import ClassLowering
from pcc.frontends.python.codegen.builtin_exceptions import module_bound_builtin_names
from pcc.frontends.python.codegen.core_helpers import builtin_function_names, recursion_counted_names
from pcc.frontends.python.codegen.debug_info_lowering import debug_source_path
from pcc.frontends.python.codegen.default_cells import functions_with_cells
from pcc.frontends.python.codegen.layer1_support import _default_native_module_exports
from pcc.frontends.python.codegen.runtime_abi import declare_runtime


class Layer1InitMixin:
    def _init_l1_state(
        self,
        module: Module,
        emit_cpy_main_exitcode: bool,
        ir_scaffold_mode: str,
    ) -> None:
        self.ast_module = module
        self._ast_body = module.body
        # Builtins' names a module binding hides (module_global_shadows_builtin).
        self._module_bound_builtin_names: frozenset = module_bound_builtin_names(module)
        self._recursion_counted_names = recursion_counted_names(module)
        self._builtin_function_names: frozenset = builtin_function_names(module)
        self._try_err_block = None
        self._cpy_operand_cleanup_block = None
        self._finally_stack = []
        # Bare re-raise lowering consults this compiler-state stack after a
        # handler clears the runtime TLS exception.  Host Python can create
        # the attribute lazily, but self-hosted L1CodeGen has a fixed layout:
        # make the stack real constructor state so pcc1 observes handler
        # pushes performed by exception lowering.
        self._active_handler_excs: list = []
        self._handled_exception_scopes: list = []
        # (BinOp, py_obj_inplace_op code) of the augmented assignment being
        # lowered as ``x = x <op> y``; the code while its operation is
        # emitted from lowered operands.
        self._inplace_binop = None
        # Set in the general arm of a float expression (float_tree_lowering).
        self._float_tree_general = False
        self._binop_inplace_code = None
        self._return_handoff_sites: list = []
        self._return_cleanup_roots: list = []
        # The for-loop currently being lowered, so the for-target
        # representation-join analysis can find its position in the
        # enclosing function body.  Real constructor state for the
        # same reason as the handler stack above: pcc1's L1CodeGen has
        # a fixed layout and cannot grow the attribute lazily.
        self._for_join_stmt_stack: list = []
        # local name -> module it was bound from by ``from X import Y``.
        # Real constructor state: cross-module class resolution consults
        # it, and pcc1's L1CodeGen has a fixed layout.
        self._import_from_module_cache = None
        # Private source-annotation lookup cache, keyed by exact frozen
        # current Module identity (native import rewrite can replace it).
        self._annotation_module_bindings_cache: list = []
        self._emitting_finally = False
        # A function or lambda value is always a native function object:
        # the CPython wrappers (py_cpy_wrap_pcc_*, operator getters) need
        # libpython, which no compile links.
        self._prefer_native_callable_values = True
        # The class body being emitted, while one is (class_body_scope.py).
        self._class_body_scope = None
        # The traceback entry of its errors (enter_class_body_frame there).
        self._class_body_frame = None
        # The ``__qualname__`` of the lambda whose body is being emitted.
        self._lambda_enclosing_qualname = ""
        self._cpy_values = set()
        # `_cpy_values` is a domain tag only: it also contains borrowed
        # loads from CPython-backed locals and module globals.  Keep the
        # unconsumed new-reference subset separate so call boundaries can
        # release fresh values without touching borrowed owners.
        self._owned_cpy_values = set()
        self.emit_cpy_main_exitcode = emit_cpy_main_exitcode
        if ir_scaffold_mode not in ("off", "on"):
            raise ValueError(
                "invalid ir_scaffold_mode "
                + repr(ir_scaffold_mode)
                + "; expected 'off' or 'on'"
            )
        self.ir_scaffold_mode = ir_scaffold_mode
        self.module = ir.Module(name=module.name or "pcc_py_module")
        # A module owns its named types: the shared default context would
        # declare an earlier module's types in this one too.
        self.module.context = ir.Context()
        # The worker can consume this constructor-owned IR exactly once.
        self._initial_ir_available: bool = True
        # The isolated ordinary frontend worker alone grants this scoped
        # capability after reading and inferring its canonical frozen AST.
        # Public generation and callback-injected workers stay conservative.
        self._owned_frozen_scope_input: bool = False
        # Opt-in No.100 differential artifact.  Ordinary codegen never builds
        # it; explicit capture keeps the fixed-layout pcc1 object honest while
        # the direct kernel plane is brought up beside the text oracle.
        self._direct_indexed_module = None
        self._di_init(debug_source_path(module))
        self.runtime: dict[str, ir.Function] = declare_runtime(self.module)
        self._codegen_trace_enabled = bool(os.environ.get("PCC_DEBUG_CODEGEN_PHASES"))
        self._codegen_trace_capacity = 64
        self._codegen_trace_ring: list[tuple] = []
        self._codegen_trace_next: int = 0
        self._codegen_trace_diagnosed: bool = False
        self._codegen_current_stmt_index: int = -1
        self._codegen_current_stmt_kind: str = ""
        self._codegen_current_expr_kind: str = ""
        self._codegen_current_module_name: str = module.name or "<module>"
        self._known_object_refcounts = str(os.environ.get("PCC_KNOWN_OBJECT_REFS", "1")).lower() in ("1", "true", "yes", "on")
        # Resolved once: _direct_virtual_dispatch_enabled is asked at every
        # overridden-method call site, which is hundreds of thousands of them
        # on a self-host compile.  compile_cache already lists this name in
        # _CODEGEN_ENV_NAMES, so it is build identity and cannot change under
        # a running compile.
        self._direct_virtual_method_calls = str(
            os.environ.get("PCC_DIRECT_VIRTUAL_METHOD_CALLS", "") or ""
        ).strip().lower() in ("1", "true", "yes", "on")
        self._debug_release_checks = bool(
            os.environ.get("PCC_DEBUG_RELEASES", "").strip()
            or os.environ.get("PCC_DEBUG_RUNTIME", "").strip()
        )
        self._printf = self._declare_printf()
        self.functions: dict[str, ir.Function] = {}
        # A Python name may be rebound by a later ``def``.  Keep the final
        # name lookup in ``functions`` while retaining the distinct native
        # body belonging to every executable FuncDef statement.
        self._funcdef_functions: dict[int, ir.Function] = {}
        self._native_symbol_funcdefs: dict[str, FuncDef] = {}
        # Adapter symbol -> native body, and the adapters a checked method
        # call named before their class statement was lowered.
        self._native_adapter_bodies: dict[str, ir.Function] = {}
        self._declared_method_adapters: dict[str, tuple] = {}
        # Set while the live arm of a checked call is lowered.
        self._live_method_dispatch = False
        # ``self`` or ``cls`` while a call is lowered where that name is known
        # to hold an object of the class that the method was written in.
        self._known_receiver = ""
        # The ``cls(...)`` call lowered where ``cls`` is the lexical class.
        self._exact_class_call = None
        self._manual_pointer_abi_functions: set[str] = set()
        self._function_definition_ordinals: dict[str, int] = {}
        self._duplicate_module_function_names: set[str] = set()
        self._c_abi_export_symbols: set[str] = set()
        self._module_has_c_abi_export = False
        self._fn_err_exit_blocks: dict[str, ir.Block] = {}
        self._fn_err_exit_gc_root_names: dict[str, set[str]] = {}
        # GC frame-root registration is ALLOCA-keyed per function (a local
        # name can be re-bound to a fresh alloca mid-function); these keep
        # the physical enter/leave ledger balanced per slot. Dedup is by
        # object identity (never value-name strings, whose uniquification
        # timing differs between host and self-hosted stages).
        self._fn_gc_root_slot_registry: dict[str, list] = {}
        self._function_root_groups: dict = {}
        self._fn_err_exit_gc_root_slots: dict[str, list] = {}
        self._fn_err_exit_owned_slots: dict[str, list] = {}
        self._fn_err_exit_operands: dict[str, dict] = {}
        self._fn_err_exit_finish_blocks: dict[str, ir.Block] = {}
        # Where the cells of a function's names are emptied after an error.
        self._fn_release_blocks: dict[str, ir.Block] = {}
        # The operand cell that the last instruction emptied: (cell, block, length).
        self._emptied_operand = None
        self._fn_err_exit_for_target_slots: dict[str, list] = {}
        self._fn_valueclass_payload_root_slots: dict[str, list] = {}
        self._slot_call_root_records: list = []
        self._slot_call_root_record_index: dict = {}
        self._slot_call_borrowed_operands: dict = {}
        self._slot_call_read_operands: dict = {}
        self._exact_list_parameter_guards: dict = {}
        self._slot_call_cleanup_function: Optional[ir.Function] = None
        self._slot_call_cleanup_blocks: dict[tuple, tuple] = {}
        # fn.name -> the operand cells that its statements share: operand_cells.
        self._operand_cells: dict = {}
        self._slot_call_result_sinks: list = []
        # Whether each open comprehension is a generator expression.
        self._comprehension_generators: list = []
        self._slot_call_payload_sinks: list = []
        self._raw_runtime_unpack_sinks: list = []
        # The value of the return statement being lowered: the one place
        # pcc.virtual_thread.forward_call() may appear.
        self._vthread_forward_return = None
        self._valueclass_payload_sources: list = []
        self._valueclass_payload_source_index: dict = {}
        self._fn_valueclass_error_slots: dict = {}
        self._valueclass_payload_temporaries: dict[str, list] = {}
        # Function-exit blocks whose cleanup already emitted root leaves;
        # a slot registered later retro-patches its leave into each site
        # (entry enters always run, so every exit must leave every slot).
        self._fn_gc_root_exit_sites: dict[str, list] = {}
        # fn.name -> (function, leave block, value slot, rooted): return_lowering.
        self._shared_return_exits: dict = {}
        # id(fn) -> err-target name -> line -> block.
        # Nested plain keys, not one tuple key: see
        # ExceptionLoweringMixin._ensure_post_call_frame_block.
        self._post_call_frame_blocks: dict[int, dict] = {}
        # Source text for traceback frames, read once per file: see
        # ExceptionLoweringMixin._emit_exception_frame.
        self._source_file_lines_cache: dict[str, list] = {}
        # Values produced by `py_obj_call` on the generic dynamic-dispatch
        # path.  Always a new reference; not inferable from the AST shape.
        self._owned_dynamic_call_values: set = set()
        # Compile-time, one-shot provenance marker.  It never enters emitted
        # IR: a list.append consumer clears it before lowering its argument,
        # then accepts only the exact SSA returned by emit_instantiate.
        self._last_fresh_direct_native_ctor_value = None
        self._funcdef_yield_sentinel_cache: dict[int, bool] = {}
        self._vthread_binding_cache: dict = {}
        self._generator_ctx_stack: list = []
        self._generator_with_context_names: list = []
        # One constructor-owned classification set for every mixin. Module
        # overrides replace it; readers must not invent None/empty defaults
        # or lazily initialize a declared-but-NULL self-host slot.
        self._generator_func_names: set[str] = set()
        # Closed-world virtual-thread effect analysis fills these before
        # function declaration.  Keep exact FuncDef identities separate from
        # direct-call names so a pcc1 build never has to infer the effect from
        # a host-only Python generator transform.
        self._vthread_may_park_func_ids: set[int] = set()
        self._vthread_may_park_func_names: set[str] = set()
        self._vthread_may_park_method_ids: set[int] = set()
        self._vthread_may_park_method_keys: set[str] = set()
        self._vthread_may_park_method_names: set[str] = set()
        self._vthread_rejected_park_boundaries: dict[str, str] = {}
        self.builder: Optional[ir.IRBuilder] = None
        self.current_function: Optional[ir.Function] = None
        self.current_func_def: Optional[FuncDef] = None
        self._current_entry_block = None
        self._entry_alloca_insert_before_function = None
        # Lazily built map of ``except ImportError`` fallback imports.
        self._import_fallbacks: Optional[dict] = None
        # Lazily built set of the names that the module's statements assign.
        self._module_assigned_names: Optional[set] = None
        self._module_declared_names: Optional[set] = None
        self._module_import_origins: Optional[dict] = None
        self._module_import_conflicts: Optional[frozenset] = None
        # Source keys of local loads bound on every path (no check needed).
        self._definitely_bound_loads: set = set()
        self._entry_alloca_insert_index = -1
        # First inline error edge published from a function's entry block.
        # Entry-hoisted GC protocol code (root frame enters, slot
        # initializers) must land before it so every exceptional path sees
        # the same registered roots the text oracle's split block gives it.
        self._entry_inline_edge_anchor_function = None
        self._entry_inline_edge_anchor_record = None
        # Direct-mode shared frame landings: one block per (function, error
        # target) reads a payload index; the module tables below map that
        # index to the raise site's (line, source text).
        self._direct_frame_landings: dict[int, dict[str, tuple]] = {}
        # id(fn) -> the cell that has the index of the edge being taken.
        self._direct_frame_index_cells: dict = {}
        # One reusable exception-selection slot per (function, label).
        self._selection_slots_by_function: dict[int, dict[str, tuple]] = {}
        self._tb_index_lines: list[int] = []
        self._tb_index_sources: list = []
        self._tb_index_carets: list[int] = []
        self._tb_index_by_file: dict[str, dict[tuple, int]] = {}
        self._tb_lines_global = None
        self._tb_sources_global = None
        self._tb_carets_global = None
        self._tb_site_globals: dict[tuple, ir.GlobalVariable] = {}
        # (source text, carets) per traceback site span.
        self._tb_display_cache: dict[tuple, tuple] = {}
        self.current_class = None
        self.current_method_kind = None
        self._async_body_depth = 0
        self.class_lowering: ClassLowering = ClassLowering(self)
        self._current_global_names: set[str] = set()
        self.env: dict[str, tuple[ir.Value, ir.Type, Type]] = {}
        self._module_globals: dict[str, tuple[ir.GlobalVariable, Type]] = {}
        self._module_global_init_flags: dict[str, ir.GlobalVariable] = {}
        # Module classes that code may read before they exist
        # (module_unbound_reads.py).
        self._module_unbound_classes = frozenset()
        # The pipeline fills this with the parser input path.  Keep it explicit
        # constructor state because an empty package has no statement span from
        # which module/resource ``__file__`` could otherwise be recovered.
        self._module_source_path: str = ""
        # What the module records as its file instead of that path: a runtime
        # module's place in the source tree, the same in every checkout.
        self._recorded_source_path: str = ""
        # Set by the pipeline before lowering.  Target-sensitive unsafe
        # intrinsics must not consult the host platform during cross-target
        # codegen; the IR triple is only serialized after generation.
        self._target_triple: str = ""
        self._cpy_module_flags: dict[str, bool] = {}
        self.env_class_hint: dict[str, str] = {}
        self.env_class_object_hint: dict[str, str] = {}
        # Runtime mutation of a known class attribute invalidates static
        # instance-attribute loads. Host Python can create these fields lazily,
        # but self-hosted L1CodeGen instances use a fixed object layout.
        self._class_attr_runtime_state: dict[tuple[str, str], str] = {}
        self._class_attr_mutation_in_loop_depth = 0
        self._literal_dict_expr_bindings: dict[str, object] = {}
        self._virtual_literal_dict_expr_bindings: set[str] = set()
        self.env_list_elem_class_hint: dict[str, str] = {}
        # Exact constructor/result identities for local IR values. Unknown
        # assignments clear the entry; control-flow joins intersect them.
        self._ir_builder_env_flags: dict[str, str] = {}
        self._ir_scaffold_source_provider_binding = None
        self._ir_scaffold_field_owner_mro = None
        self._class_aliases: dict[str, str] = {}
        # Scaffold bindings are populated by import lowering and read back by
        # assignment/call lowering.  They cannot be lazy on a self-hosted
        # fixed-layout L1CodeGen: ``hasattr`` sees the declared slot even when
        # its value is still NULL, so the first import would mutate NULL.
        self._extern_bindings: dict[str, str] = {}
        self._unsafe_bindings: dict[str, str] = {}
        # Module globals bound to a raw address; None until first asked.
        self._raw_pointer_global_names: Optional[set[str]] = None
        self._extern_decls: dict[str, tuple[str, list[str], str, bool]] = {}
        self._module_uses_raw_int_scaffold = False
        self._box_int_locals = False
        self._exact_int_env_flags: dict[str, bool] = {}
        self._boxed_int_module_global_names: set[str] = set()
        # Immutable per-function representation plan.  `_exact_int_env_flags`
        # tracks the semantic type of the current binding and can be cleared
        # by an intervening object assignment; this set keeps a later int
        # rebind on the entry-planned object slot.
        self._planned_exact_int_local_names: set[str] = set()
        # Locals written through both an unboxed float/bool and an
        # object.  Their slot must be the object one from the entry
        # block; a scalar slot would coerce the object store instead.
        self._planned_object_local_names: set[str] = set()
        self.loop_stack: list[tuple[ir.Block, ir.Block]] = []
        self._fmt_int: Optional[ir.GlobalVariable] = None
        self._fmt_float: Optional[ir.GlobalVariable] = None
        self._fmt_bool_true: Optional[ir.GlobalVariable] = None
        self._fmt_bool_false: Optional[ir.GlobalVariable] = None
        self._str_pool: dict[str, ir.GlobalVariable] = {}
        self._str_obj_pool: dict[str, ir.GlobalVariable] = {}
        # Static immortal bytes objects for bytes literals.
        self._bytes_obj_pool: dict[bytes, ir.GlobalVariable] = {}
        # Tuples of constants (constant_tuples.py), each after those in it.
        self._tuple_obj_pool: dict = {}
        # Static immortal int objects for literals outside the tagged lane.
        self._int_obj_pool: dict = {}
        self._static_literal_init_fn = None
        self._static_agg_counter = 0
        self._static_dict_counter = 0
        self._static_seq_counter = 0
        self._attr_pool: dict[str, ir.GlobalVariable] = {}
        self._cstr_pool: dict[str, ir.GlobalVariable] = {}
        self._str_counter = 0
        self._cstr_counter = 0
        # These counters are read by lambda lowering after an ``hasattr``
        # guard.  A self-hosted L1CodeGen has a fixed class layout, so a
        # declared-but-uninitialized slot can appear present while still
        # containing NULL.  Initialize them as ordinary constructor state.
        self._native_lambda_func_counter = 0
        self._native_lambda_callback_counter = 0
        self._lambda_counter: list[str] = []
        self._class_type_export_cache: dict[tuple[str, str], Optional[str]] = {}
        self._tmp_counter = 0
        self._for_unpack_temporary_names: set[str] = set()
        self._skip_program_main: bool = False
        self._python_library: bool = False
        self._freestanding_module: bool = False
        # Runtime ports (``__pcc_runtime_port__ = True``) keep raw pointers in
        # the pointer lane.  Derived from the module body here so every codegen
        # construction site (single source, multi-module, frontend workers)
        # agrees with type inference without pipeline plumbing.
        self._runtime_port_module: bool = _module_declares_runtime_port(module)
        # The functions of the source whose def statement runs once, and the
        # cells of their defaults: id(default) -> (symbol, default).
        self._functions_with_cells: dict = functions_with_cells(module.body)
        self._default_cells: dict = {}
        self._read_default_cells: set[str] = set()
        self._filled_default_cells: set[str] = set()
        # Whether the last statement of the module is reached.
        self._module_body_ends: bool = False
        # This module's FuncDef nodes and their ids (str_default_cells).
        self._local_funcdef_nodes: Optional[list] = None
        self._local_funcdef_ids: set[int] = set()
        # id(value) -> (module-level source global, value): lets cleanup sites
        # re-derive a global-backed value that their block does not dominate.
        self._global_backed_values: dict = {}
        self._sibling_module_inits: object = ()
        self._program_start_calls: object = ()
        # The library sources whose paths the program's entry defines
        # (library_files); empty where one module compiles alone.
        self._linked_library_files: object = ()
        # The imports of a library module that link nothing (library_imports);
        # None for a module of the program.
        self._library_imports: object = None
        # A multi-module program's closure; empty where one module compiles
        # alone (native_modules._native_export_module_in_program).
        self._program_module_names: object = set()
        self._native_module_exports: Optional[dict] = _default_native_module_exports(
            module.name
        )
        self._native_function_object_exports: dict[str, bool] = {}
        # This module's own class records carry the descendant facts
        # (class_override_index); the export view omits the module itself.
        self._own_class_descendant_facts: dict = {}
        self._native_boxed_int_functions: dict[str, bool] = {}
        self._own_object_globals: dict[str, bool] = {}
        self._star_function_names: set[str] = set()
        self._native_module_aliases: dict[str, str] = {}
        self._native_module_constant_bindings: dict[str, dict] = {}
        self._native_module_object_aliases: dict[str, str] = {}
        self._native_extension_module_env: dict[str, ir.GlobalVariable] = {}
        self._native_builtin_module_aliases: dict[str, str] = {}
        self._native_builtin_value_aliases: dict[str, str] = {}
        self._native_module_attr_globals: dict[
            tuple[str, str],
            ir.GlobalVariable,
        ] = {}
        self._native_file_values: set = set()
        # A local spelling can denote a different receiver in every
        # function, including methods, nested functions and module init.
        self._native_file_env_flags: dict[tuple[str, str], bool] = {}
        self._native_fileinput_values: set = set()
        self._native_fileinput_env_flags: dict[tuple[str, str], bool] = {}
        self._threading_env_flags: dict[str, str] = {}
        self._threading_list_elem_flags: dict[str, str] = {}
        self._thread_safepoints_enabled = implicit_thread_safepoints_enabled()
        # Resolved on first frame emission, once the target triple is known.
        self._precise_stack_frames_mapped = None
        self._runtime_threads_enabled = (
            self._thread_safepoints_enabled or self._module_imports_threading(module)
        )
        self._weakref_env_flags: dict[str, bool] = {}
        self._cpy_env_flags: dict[str, bool] = {}
        self._cross_module_func_defs: dict[str, FuncDef] = {}
        self._cross_module_identity_decorators: dict[str, bool] = {}
        # Module-scope ``from m import f`` names whose static body may be
        # called directly while the live binding is still that function:
        # local name -> the provider's native adapter symbol.
        self._cross_module_static_entries: dict[str, str] = {}
        self._cross_module_semantic_functions: dict[str, tuple[str, str]] = {}
        # Undo records for module-visible aliases a function-local from-import
        # overwrote; ``_emit_user_function`` installs one list per function.
        self._function_import_alias_undo: list = []
        self._module_block_func_defs: dict[str, FuncDef] = {}
        self._module_block_funcdef_ids: set[int] = set()
        self._owned_local_names: set[str] = set()
        self._owned_local_has_value: set[str] = set()
        self._owned_local_flag_slots: dict[str, ir.Value] = {}
        self._owned_local_flag_allocas: dict[str, ir.Value] = {}
        self._for_target_owned_names: set[str] = set()
        self._gc_rooted_local_names: set[str] = set()
        self._gc_rooted_local_order: list[str] = []
        self._borrowed_gc_rooted_local_names: set[str] = set()
        self._pinned_gc_rooted_local_names: set[str] = set()
        # Temporary roots of a literal's own fresh container (ids of their
        # slots): every clear takes pcc_gc_temp_root_leave_fresh.
        self._fresh_container_root_slots: set[int] = set()
        self._container_temp_root_slot_names: list[str] = []
        self._lambda_lexical_shadow_names: set[str] = set()
        self._suppress_implicit_gc_roots = False
        self._suppress_borrowed_return_retain = False
        # Names bound by `except ... as <name>`. A local assigned the value of
        # one of these (e.g. `saved = e`) borrows a caught exception whose only
        # surviving reference is that local, so it must be GC-rooted or the
        # tracing collect sweeps the exception's referents. See
        # gc-5backend-exception-referent-roots-no-libpython.md.
        self._except_binding_names: set[str] = set()
        self._current_param_names: set[str] = set()
        # The flag that ends the comprehension loops being emitted, and the
        # generator expression of which next() reads one item.
        self._comprehension_stop = None
        self._first_item_source = None
        self._unboxed_typed_int_abi_cache: dict[str, bool] = {}
        self._typed_int_abi_call_arg_safety: list[tuple[str, list[bool]]] = []
        self._bounded_int_abi_function_names: list[str] = []
        self._hoisted_capture_params = {}
        # (class or "", function, line, column) -> captured names that are cells
        self._hoisted_capture_cells = {}
        # Code descriptors made for the body of an async generator whose own
        # definition has not been compiled yet.
        self._async_body_descriptors = {}
        self._hoisted_class_capture_params = {}
        # Function-local class methods: (class, method, line, col) ->
        # (capture parameter names, enclosing source names).
        self._hoisted_method_capture_params = {}
        # Function-local class -> its per-execution ``__class__`` cell local.
        self._local_class_cells = {}
        # Function-local class -> the cell its statement binds when its
        # methods read the class's own name.
        self._local_class_name_cells = {}
        # Function-local class -> per-base flags: True for a base evaluated
        # only when the class statement runs (its layout comes from it then).
        self._local_class_runtime_bases = {}
        self._hoisted_enclosing_class = {}
        self._hoisted_enclosing_method_kind = {}
        self._closure_boxed_params = {}
        self._hoisted_qualnames = {}
        # Module class -> (name, span) of each class statement around its own.
        self._outer_class_statements = {}
        self._hoist_wrap_caps = {}


def _module_declares_runtime_port(module) -> bool:
    """Mirror of ``type_infer._InferCtx``: a module-scope
    ``__pcc_runtime_port__ = True`` assignment marks a runtime port."""
    for stmt in getattr(module, "body", ()) or ():
        if type(stmt).__name__ != "Assign":
            continue
        value = getattr(stmt, "value", None)
        if type(value).__name__ != "BoolLit" or not getattr(value, "value", False):
            continue
        for target in getattr(stmt, "targets", ()):
            if getattr(target, "ident", None) == "__pcc_runtime_port__":
                return True
    return False
