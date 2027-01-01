"""Auto-generated pure-data static method entries for L1CodeGen.

DO NOT EDIT BY HAND.  Regenerate via
``scripts/regen_l1_codegen_static_methods.py`` after changing
``host_contract.L1_CODEGEN_HOST_METHODS`` or a mixin source
signature.

This file lives in the no-libpython bootstrap closure for pcc1,
so it stays restricted to tuples, lists, dicts, string literals,
and the eager chunk functions below.

The generated source stores compact parameter triples and inflates
the original tuple-of-dicts schema eagerly.  Repeating that schema
inline made the previous parts total tens of megabytes of IR.
Chunk functions append into one list, avoiding repeated tuple
concatenation while keeping each lowering unit bounded.
"""
from __future__ import annotations

_DYN_TYPE = ('dyn',)

def _append_method(out, method_name, param_specs):
    param_types = []
    call_sig = []
    for param_spec in param_specs:
        param_name = param_spec[0]
        param_kind = param_spec[1]
        has_default = param_spec[2]
        call_sig.append({
            'name': param_name,
            'kind': param_kind,
            'annotation': _DYN_TYPE,
            'default': None,
            'has_default': has_default,
        })
        if param_name != '':
            # Only the bare * separator has no runtime parameter.
            param_types.append(_DYN_TYPE)
    out.append({
        'name': method_name,
        'kind': 'instance',
        'return_ty': _DYN_TYPE,
        'param_types': tuple(param_types),
        'call_sig': tuple(call_sig),
        'box_int_abi': False,
    })

def _part_0(out):
    _append_method(out, '_imported_module_name_is_rebound', (('self', 'pos', False), ('local_name', 'pos', False)))
    _append_method(out, '_store_unpack_root_target', (('self', 'pos', False), ('lhs', 'pos', False), ('root', 'pos', False), ('value_ty', 'pos', False)))
    _append_method(out, '_alloca_in_entry', (('self', 'pos', False), ('ir_ty', 'pos', False), ('name', 'pos', False), ('', 'kw_only', False), ('init_null', 'kw_only', True)))
    _append_method(out, '_as_gc_ptr', (('self', 'pos', False), ('value', 'pos', False), ('', 'kw_only', False), ('name', 'kw_only', True)))
    _append_method(out, '_attr_expr_returns_owned_object', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_builder_block_is_terminated', (('self', 'pos', False),))
    _append_method(out, '_call_user', (('self', 'pos', False), ('fn', 'pos', False), ('args_ir', 'pos', False), ('call_name', 'pos', False), ('span', 'pos', True), ('root_result', 'pos', True), ('pinned_arg_temps', 'pos', True), ('result_slot', 'pos', True), ('aggregate_result_ty', 'pos', True), ('null_signals_error', 'pos', True)))
    _append_method(out, '_class_attr_descriptor_class', (('self', 'pos', False), ('class_name', 'pos', False), ('attr_name', 'pos', False)))


def _part_1(out):
    _append_method(out, '_class_hint_for_expr', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_class_hint_from_annotation', (('self', 'pos', False), ('ann', 'pos', False)))
    _append_method(out, '_coerce', (('self', 'pos', False), ('v', 'pos', False), ('from_ty', 'pos', False), ('to_ty', 'pos', False), ('source_expr', 'pos', True)))
    _append_method(out, '_collect_explicit_global_names', (('self', 'pos', False), ('stmts', 'pos', False)))
    _append_method(out, '_container_store_temp_needs_release', (('self', 'pos', False), ('expr', 'pos', False), ('value_ty', 'pos', False), ('is_cpy', 'pos', False), ('value', 'pos', True)))
    _append_method(out, '_qualified_import_for_local_name', (('self', 'pos', False), ('local_name', 'pos', False)))
    _append_method(out, '_local_slot_decl_type', (('self', 'pos', False), ('ident', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_local_slot_ir_type', (('self', 'pos', False), ('ident', 'pos', False), ('ty', 'pos', False)))


def _part_2(out):
    _append_method(out, '_pcc_pointer_source_needs_pin', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_run_time_import_name_set', (('self', 'pos', False),))
    _append_method(out, '_native_export_module_in_program', (('self', 'pos', False), ('module_name', 'pos', False)))
    _append_method(out, '_cstr_global', (('self', 'pos', False), ('payload', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_cstr_literal', (('self', 'pos', False), ('payload', 'pos', False)))
    _append_method(out, '_current_try_err_block', (('self', 'pos', False),))
    _append_method(out, '_debug_check_release', (('self', 'pos', False), ('obj', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_declare_external_function', (('self', 'pos', False), ('name', 'pos', False), ('ret_ty', 'pos', False), ('param_tys', 'pos', False), ('', 'kw_only', False), ('var_arg', 'kw_only', True)))


def _part_3(out):
    _append_method(out, '_declare_module_globals_for', (('self', 'pos', False), ('stmt', 'pos', False)))
    _append_method(out, '_declare_printf', (('self', 'pos', False),))
    _append_method(out, '_decorator_c_abi_export_symbol', (('self', 'pos', False), ('dec', 'pos', False)))
    _append_method(out, '_decorator_c_abi_typed_signature', (('self', 'pos', False), ('dec', 'pos', False)))
    _append_method(out, '_decorator_is_noop_whitelist', (('self', 'pos', False), ('dec', 'pos', False)))
    _append_method(out, '_decorator_is_runtime_partial_factory', (('self', 'pos', False), ('dec', 'pos', False)))
    _append_method(out, '_decorator_is_runtime_value', (('self', 'pos', False), ('dec', 'pos', False)))
    _append_method(out, '_decorator_is_user_factory_call', (('self', 'pos', False), ('dec', 'pos', False)))


def _part_4(out):
    _append_method(out, '_decorator_qualname', (('self', 'pos', False), ('dec', 'pos', False)))
    _append_method(out, '_decorator_repr', (('self', 'pos', False), ('dec', 'pos', False)))
    _append_method(out, '_discard_owned_local_gc_root', (('self', 'pos', False), ('name', 'pos', False), ('alloca', 'pos', False)))
    _append_method(out, '_emit_as_object', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_arg_for_abi_param', (('self', 'pos', False), ('ast_arg', 'pos', False), ('target_ty', 'pos', False), ('param_ir_ty', 'pos', False), ('contract_names', 'pos', True)))
    _append_method(out, '_emit_arg_for_abi_param_with_cleanup', (('self', 'pos', False), ('ast_arg', 'pos', False), ('target_ty', 'pos', False), ('param_ir_ty', 'pos', False), ('pinned_pcc', 'pos', False), ('contract_names', 'pos', True), ('later_args', 'pos', True)))
    _append_method(out, '_emit_builtin_runtime_isinstance', (('self', 'pos', False), ('obj_expr', 'pos', False), ('class_ident', 'pos', False), ('obj_val', 'pos', True)))
    _append_method(out, '_emit_call_args_tuple', (('self', 'pos', False), ('args', 'pos', False)))


def _part_5(out):
    _append_method(out, '_emit_class_global_root_enters', (('self', 'pos', False),))
    _append_method(out, '_emit_comprehension_generator', (('self', 'pos', False), ('kind', 'pos', False), ('container', 'pos', False), ('generators', 'pos', False), ('tuple_unpacks', 'pos', False), ('idx', 'pos', False), ('elt_expr', 'pos', False), ('key_expr', 'pos', False), ('val_expr', 'pos', False)))
    _append_method(out, '_emit_comprehension_innermost', (('self', 'pos', False), ('kind', 'pos', False), ('container', 'pos', False), ('elt_expr', 'pos', False), ('key_expr', 'pos', False), ('val_expr', 'pos', False)))
    _append_method(out, '_emit_coroutine_from_adapter', (('self', 'pos', False), ('display_name', 'pos', False), ('adapter', 'pos', False), ('args_tuple', 'pos', False), ('code', 'pos', False)))
    _append_method(out, '_emit_extern_call', (('self', 'pos', False), ('decl', 'pos', False), ('args', 'pos', False), ('call_expr', 'pos', True)))
    _append_method(out, '_emit_extern_call_impl', (('self', 'pos', False), ('decl', 'pos', False), ('args', 'pos', False), ('result_slot', 'pos', True)))
    _append_method(out, '_emit_c_string_extern_call', (('self', 'pos', False), ('decl', 'pos', False), ('args', 'pos', False), ('result_slot', 'pos', True)))
    _append_method(out, '_emit_cpy_attr', (('self', 'pos', False), ('obj_val', 'pos', False), ('name', 'pos', False)))


def _part_6(out):
    _append_method(out, '_emit_cpy_attr_with_cleanup', (('self', 'pos', False), ('obj_val', 'pos', False), ('attr_name', 'pos', False), ('live_owned', 'pos', False), ('rooted_pcc', 'pos', True), ('pinned_pcc', 'pos', True)))
    _append_method(out, '_emit_cpy_method_call1_value', (('self', 'pos', False), ('mod_val', 'pos', False), ('attr_name', 'pos', False), ('arg_val', 'pos', False), ('', 'kw_only', False), ('arg_owned', 'kw_only', False), ('receiver_owned', 'kw_only', False)))
    _append_method(out, '_emit_cpy_method_call_src', (('self', 'pos', False), ('mod_val', 'pos', False), ('attr_name', 'pos', False), ('arg_exprs', 'pos', False), ('kwargs', 'pos', True), ('operand_order', 'pos', True), ('receiver_owned', 'pos', True)))
    _append_method(out, '_emit_cpython_dict_items', (('self', 'pos', False), ('items', 'pos', False), ('pinned_pcc', 'pos', True)))
    _append_method(out, '_emit_cpython_list_ops', (('self', 'pos', False), ('ops', 'pos', False), ('pinned_pcc', 'pos', True)))
    _append_method(out, '_emit_cpython_tuple_ops', (('self', 'pos', False), ('ops', 'pos', False), ('pinned_pcc', 'pos', True)))
    _append_method(out, '_emit_current_gc_frame_enter', (('self', 'pos', False), ('frame_map', 'pos', False), ('slots', 'pos', False)))
    _append_method(out, '_emit_current_gc_frame_enter_lifo', (('self', 'pos', False), ('frame_map', 'pos', False), ('slots', 'pos', False)))


def _part_7(out):
    _append_method(out, '_emit_dict_literal', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_dynamic_call_args_tuple', (('self', 'pos', False), ('args', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_container_call_check', (('self', 'pos', False), ('span', 'pos', False), ('container_roots', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_dynamic_args_with_roots', (('self', 'pos', False), ('args', 'pos', False), ('roots', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_rooted_args_tuple', (('self', 'pos', False), ('args', 'pos', False)))
    _append_method(out, '_emit_dynamic_call_kwargs_object', (('self', 'pos', False), ('kwargs', 'pos', False), ('kwargs_expr', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_emit_generic_dyn_method_call_on_value', (('self', 'pos', False), ('recv_obj', 'pos', False), ('attr_name', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_shared_container_update', (('self', 'pos', False), ('expr', 'pos', False)))


def _part_8(out):
    _append_method(out, '_emit_finally_entry', (('self', 'pos', False), ('entry', 'pos', False)))
    _append_method(out, '_split_starstar_kwargs_unpack', (('self', 'pos', False), ('arg_exprs', 'pos', False)))
    _append_method(out, '_binop_route_defers_pins', (('self', 'pos', False), ('op', 'pos', False), ('lhs_ty', 'pos', False), ('rhs_ty', 'pos', False), ('result_ty', 'pos', False)))
    _append_method(out, '_emit_binop_value_routed', (('self', 'pos', False), ('op', 'pos', False), ('lhs', 'pos', False), ('lhs_ty', 'pos', False), ('rhs', 'pos', False), ('rhs_ty', 'pos', False), ('result_ty', 'pos', False), ('pinned_pcc_on_error', 'pos', True), ('slow_pins', 'pos', True)))
    _append_method(out, '_emit_dyn_tagged_int_object_binop', (('self', 'pos', False), ('op', 'pos', False), ('lhs', 'pos', False), ('lhs_ty', 'pos', False), ('rhs', 'pos', False), ('rhs_ty', 'pos', False), ('', 'kw_only', False), ('pinned_pcc_on_error', 'kw_only', True), ('slow_pins', 'kw_only', True)))
    _append_method(out, '_emit_empty_tuple', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_emit_entry_gc_frame_enter', (('self', 'pos', False), ('frame_map', 'pos', False), ('slots', 'pos', False)))
    _append_method(out, '_emit_post_call_error_cleanup', (('self', 'pos', False), ('error_dest', 'pos', False), ('', 'kw_only', False), ('release_on_error', 'kw_only', False), ('cpy_release_on_error', 'kw_only', False), ('rooted_release_on_error', 'kw_only', False), ('pinned_release_on_error', 'kw_only', False), ('lifo_owned_root_slots_on_error', 'kw_only', False), ('landing_slot', 'kw_only', True), ('payload', 'kw_only', True)))


def _part_9(out):
    _append_method(out, '_direct_frame_landing', (('self', 'pos', False), ('err_target', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_finalize_traceback_index_tables', (('self', 'pos', False),))
    _append_method(out, '_traceback_index_for', (('self', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_traceback_source_text', (('self', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_traceback_display', (('self', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_error_site_span', (('self', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_traceback_source_lines', (('self', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_emit_exact_container_subscript_load_object', (('self', 'pos', False), ('expr', 'pos', False), ('obj', 'pos', False)))


def _part_10(out):
    _append_method(out, '_emit_exact_int_compare', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_exact_int_operand_object', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_expr', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_expr_as_i64', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_expr_as_pcc_object', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_expr_stmt', (('self', 'pos', False), ('stmt', 'pos', False)))
    _append_method(out, '_emit_expr_with_native_callable_values', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_gc_frame_leave_for_slot', (('self', 'pos', False), ('alloca', 'pos', False)))


def _part_11(out):
    _append_method(out, '_emit_gc_frame_leave_lifo_for_slot', (('self', 'pos', False), ('alloca', 'pos', False)))
    _append_method(out, '_enter_container_temp_root', (('self', 'pos', False), ('value', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_inline_tagged_int_binop_or_call', (('self', 'pos', False), ('op', 'pos', False), ('lhs_obj', 'pos', False), ('rhs_obj', 'pos', False), ('fn_name', 'pos', False), ('', 'kw_only', False), ('slow_pins', 'kw_only', True), ('slow_err_check', 'kw_only', True), ('slow_err_cleanup', 'kw_only', True), ('inplace_code', 'kw_only', True)))
    _append_method(out, '_emit_ir_scaffold_isinstance', (('self', 'pos', False), ('obj_val', 'pos', False), ('class_name', 'pos', False)))
    _append_method(out, '_emit_isinstance_call', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_runtime_object_compare', (('self', 'pos', False), ('expr', 'pos', False), ('lhs_obj', 'pos', False), ('rhs_obj', 'pos', False), ('name_prefix', 'pos', False), ('pinned_release_on_error', 'pos', True), ('roots', 'pos', True)))
    _append_method(out, '_emit_module_global_root_enters', (('self', 'pos', False),))
    _append_method(out, '_emit_module_root_enters', (('self', 'pos', False),))


def _part_12(out):
    _append_method(out, '_emit_owned_stdlib_module_bindings', (('self', 'pos', False),))
    _append_method(out, '_emit_module_teardown', (('self', 'pos', False),))
    _append_method(out, '_emit_module_teardown_call', (('self', 'pos', False), ('module_name', 'pos', True)))
    _append_method(out, '_emit_program_end_call', (('self', 'pos', False),))
    _append_method(out, '_build_program_end', (('self', 'pos', False), ('fn', 'pos', False), ('calls', 'pos', False)))
    _append_method(out, '_emit_module_top_init', (('self', 'pos', False), ('body', 'pos', False)))
    _append_method(out, '_emit_static_literal_init_call', (('self', 'pos', False),))
    _append_method(out, '_finalize_static_literal_init', (('self', 'pos', False),))


def _part_13(out):
    _append_method(out, '_static_literal_init_function', (('self', 'pos', False),))
    _append_method(out, '_emit_method_arg_as_pcc_object', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_name', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_owned_builtin_exception_class', (('self', 'pos', False), ('tag', 'pos', False), ('expr', 'pos', True)))
    _append_method(out, '_emit_owned_namespace_runtime_value', (('self', 'pos', False), ('runtime_name', 'pos', False), ('arguments', 'pos', False), ('expr', 'pos', True)))
    _append_method(out, '_emit_builtin_from_python', (('self', 'pos', False), ('expr', 'pos', False), ('function', 'pos', False), ('argument', 'pos', False), ('attribute', 'pos', True)))
    _append_method(out, '_emit_description_global', (('self', 'pos', False), ('module_name', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_emit_sys_exit_value', (('self', 'pos', False), ('expr', 'pos', True)))


def _part_14(out):
    _append_method(out, '_emit_owned_module_name_lookup', (('self', 'pos', False), ('expr', 'pos', False), ('builtin_fallback_tag', 'pos', True), ('builtin_fallback', 'pos', True)))
    _append_method(out, '_emit_module_name_lookup_into', (('self', 'pos', False), ('expr', 'pos', False), ('output', 'pos', False), ('builtin_fallback_tag', 'pos', True), ('builtin_fallback', 'pos', True)))
    _append_method(out, '_emit_owned_attribute_mutation', (('self', 'pos', False), ('expr', 'pos', False), ('runtime_name', 'pos', False)))
    _append_method(out, '_emit_native_builtin_callable_type_error', (('self', 'pos', False), ('builder', 'pos', False), ('message', 'pos', False), ('name', 'pos', False), ('suffix', 'pos', False)))
    _append_method(out, '_emit_native_builtin_callable_value', (('self', 'pos', False), ('name', 'pos', False), ('expr', 'pos', True)))
    _append_method(out, '_emit_native_func_adapter', (('self', 'pos', False), ('orig_name', 'pos', False), ('full_fn', 'pos', False), ('original_args', 'pos', False), ('free_names', 'pos', False), ('return_ty', 'pos', False)))
    _append_method(out, '_native_adapter_input_error_block', (('self', 'pos', False), ('owned_inputs', 'pos', False)))
    _append_method(out, '_emit_native_func_value', (('self', 'pos', False), ('orig_name', 'pos', False), ('resolved_name', 'pos', False), ('full_fn', 'pos', False), ('free_names', 'pos', False), ('adapter_key', 'pos', True)))


def _part_15(out):
    _append_method(out, '_emit_native_os_environ_setitem_store', (('self', 'pos', False), ('target', 'pos', False), ('value_expr', 'pos', False)))
    _append_method(out, '_emit_native_os_environ_setitem_value', (('self', 'pos', False), ('target', 'pos', False), ('value', 'pos', False), ('value_ty', 'pos', False), ('', 'kw_only', False), ('release_value', 'kw_only', True)))
    _append_method(out, '_emit_native_os_environ_subscript', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_native_os_call', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_callback_call', (('self', 'pos', False), ('expr', 'pos', False), ('args', 'pos', False), ('kwargs', 'pos', False)))
    _append_method(out, '_emit_may_park_import_call', (('self', 'pos', False), ('expr', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_emit_may_park_value_call', (('self', 'pos', False), ('expr', 'pos', False), ('name', 'pos', False), ('native', 'pos', True)))
    _append_method(out, '_maybe_emit_looked_up_may_park_call', (('self', 'pos', False), ('expr', 'pos', False)))


def _part_16(out):
    _append_method(out, '_drive_or_take_frame_result', (('self', 'pos', False), ('expr', 'pos', False), ('callee_name', 'pos', False), ('child_slot', 'pos', False), ('child_root_ptr', 'pos', False), ('typed_value', 'pos', False)))
    _append_method(out, '_move_call_result_to_frame', (('self', 'pos', False), ('result_root', 'pos', False), ('child_root_ptr', 'pos', False), ('span', 'pos', False), ('what', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_current_fd_wait', (('self', 'pos', False), ('fd', 'pos', False), ('events', 'pos', False), ('timeout_ms', 'pos', False), ('runtime_name', 'pos', True)))
    _append_method(out, '_emit_virtual_thread_tcp_abandon_state', (('self', 'pos', False), ('frame_root', 'pos', False), ('close_progress', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_accept', (('self', 'pos', False), ('args', 'pos', False), ('call_expr', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_arg_i64', (('self', 'pos', False), ('frame_root', 'pos', False), ('index', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_arg_item', (('self', 'pos', False), ('frame_root', 'pos', False), ('index', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_cleanup_block', (('self', 'pos', False), ('frame_root', 'pos', False), ('close_progress', 'pos', False)))


def _part_17(out):
    _append_method(out, '_emit_virtual_thread_tcp_capture_generation', (('self', 'pos', False), ('frame_root', 'pos', False), ('fd', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_clear_state', (('self', 'pos', False), ('frame_root', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_close', (('self', 'pos', False), ('args', 'pos', False), ('call_expr', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_connect', (('self', 'pos', False), ('args', 'pos', False), ('call_expr', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_listen', (('self', 'pos', False), ('args', 'pos', False), ('call_expr', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_owned_i64', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_park_retry', (('self', 'pos', False), ('fd', 'pos', False), ('generation', 'pos', False), ('events', 'pos', False), ('deadline', 'pos', False), ('frame_root', 'pos', False), ('cleanup', 'pos', False), ('outer_error', 'pos', False), ('close_progress', 'pos', False), ('retry', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_recv', (('self', 'pos', False), ('args', 'pos', False), ('call_expr', 'pos', False)))


def _part_18(out):
    _append_method(out, '_emit_virtual_thread_tcp_send_all', (('self', 'pos', False), ('args', 'pos', False), ('call_expr', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_set_progress', (('self', 'pos', False), ('frame_root', 'pos', False), ('progress', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_set_state_i64', (('self', 'pos', False), ('frame_root', 'pos', False), ('index', 'pos', False), ('value', 'pos', False), ('label', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_state', (('self', 'pos', False), ('call_expr', 'pos', False), ('kind', 'pos', False), ('args', 'pos', False), ('timeout_index', 'pos', False), ('initial_progress', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_state_i64', (('self', 'pos', False), ('frame_root', 'pos', False), ('index', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_state_item', (('self', 'pos', False), ('frame_root', 'pos', False), ('index', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_tcp_status_guard', (('self', 'pos', False), ('status', 'pos', False), ('expected', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_enter_virtual_thread_operand_root', (('self', 'pos', False), ('value', 'pos', False), ('source_expr', 'pos', False), ('label', 'pos', False)))


def _part_19(out):
    _append_method(out, '_emit_native_virtual_thread_call', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_native_virtual_thread_value_call', (('self', 'pos', False), ('kind', 'pos', False), ('args', 'pos', False), ('kwargs', 'pos', False), ('call_expr', 'pos', True)))
    _append_method(out, '_load_virtual_thread_operand_root', (('self', 'pos', False), ('root', 'pos', False)))
    _append_method(out, '_release_virtual_thread_argument', (('self', 'pos', False), ('obj', 'pos', False), ('source_expr', 'pos', False)))
    _append_method(out, '_release_rooted_pcc_lifetimes', (('self', 'pos', False), ('roots', 'pos', False)))
    _append_method(out, '_emit_none_literal', (('self', 'pos', False),))
    _append_method(out, '_emit_int_literal_object', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_static_int_literal_object', (('self', 'pos', False), ('value', 'pos', False)))


def _part_20(out):
    _append_method(out, '_emit_object_tuple_from_values', (('self', 'pos', False), ('values', 'pos', False), ('', 'kw_only', False), ('name', 'kw_only', False)))
    _append_method(out, '_emit_operator_getter', (('self', 'pos', False), ('getter_name', 'pos', False), ('key', 'pos', False)))
    _append_method(out, '_emit_owned_local_cleanup', (('self', 'pos', False), ('skip_name', 'pos', True), ('skip_payload', 'pos', True), ('shared_exit_leaves', 'pos', True), ('shared_pinned_target', 'pos', True)))
    _append_method(out, '_emit_pcc_args_list', (('self', 'pos', False), ('arg_exprs', 'pos', False), ('name_hint', 'pos', False), ('cpy_live_owned', 'pos', True), ('cpy_temp_root_out', 'pos', True)))
    _append_method(out, '_emit_post_call_err_check', (('self', 'pos', False), ('span', 'pos', True), ('', 'kw_only', False), ('release_on_error', 'kw_only', True), ('cpy_release_on_error', 'kw_only', True), ('rooted_release_on_error', 'kw_only', True), ('pinned_release_on_error', 'kw_only', True), ('lifo_owned_root_slots_on_error', 'kw_only', True), ('error_value', 'kw_only', True), ('error_status', 'kw_only', True)))
    _append_method(out, '_emit_print_float_value', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_emit_print_many', (('self', 'pos', False), ('call', 'pos', False)))
    _append_method(out, '_emit_program_main', (('self', 'pos', False), ('body', 'pos', False)))


def _part_21(out):
    _append_method(out, '_emit_release_owned_local_if_flagged', (('self', 'pos', False), ('name', 'pos', False), ('alloca', 'pos', False), ('incoming', 'pos', True)))
    _append_method(out, '_emit_stmts', (('self', 'pos', False), ('stmts', 'pos', False)))
    _append_method(out, '_emit_unprovided_import_error', (('self', 'pos', False), ('module_name', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_emit_str_literal', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_emit_unary', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_value_as_pcc_object_or_bridge', (('self', 'pos', False), ('value', 'pos', False), ('value_ty', 'pos', False), ('name_hint', 'pos', False), ('', 'kw_only', False), ('consume_valueclass_payload_fields', 'kw_only', True), ('cpy_owned_on_error', 'kw_only', True), ('rooted_pcc_on_error', 'kw_only', True), ('pinned_pcc_on_error', 'kw_only', True), ('pcc_release_on_error', 'kw_only', True), ('result_slot', 'kw_only', True)))
    _append_method(out, '_emit_value_array_subscript_load', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_resume_function', (('self', 'pos', False), ('name', 'pos', False), ('fn', 'pos', False), ('ast_func_def', 'pos', False), ('n_args', 'pos', False)))


def _part_22(out):
    _append_method(out, '_emit_virtual_thread_spawn', (('self', 'pos', False), ('args', 'pos', False), ('kwargs', 'pos', False), ('call_expr', 'pos', True)))
    _append_method(out, '_emit_walrus', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_ensure_class_type_registered', (('self', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_ensure_fn_err_exit', (('self', 'pos', False),))
    _append_method(out, '_ensure_module_global_name', (('self', 'pos', False), ('name', 'pos', False), ('target_ty', 'pos', False)))
    _append_method(out, '_ensure_native_module_alias_class_export', (('self', 'pos', False), ('alias_name', 'pos', False), ('attr_name', 'pos', False)))
    _append_method(out, '_ensure_borrowed_local_gc_root', (('self', 'pos', False), ('name', 'pos', False), ('alloca', 'pos', False), ('ir_ty', 'pos', False)))
    _append_method(out, '_ensure_local_gc_frame_root', (('self', 'pos', False), ('name', 'pos', False), ('alloca', 'pos', False), ('ir_ty', 'pos', False), ('frame_map', 'pos', True), ('', 'kw_only', False), ('allow_module', 'kw_only', True)))


def _part_23(out):
    _append_method(out, '_ensure_owned_local_flag', (('self', 'pos', False), ('name', 'pos', False), ('alloca', 'pos', True), ('', 'kw_only', False), ('allow_module', 'kw_only', True), ('always', 'kw_only', True)))
    _append_method(out, '_ensure_owned_local_gc_root', (('self', 'pos', False), ('name', 'pos', False), ('alloca', 'pos', False), ('ir_ty', 'pos', False)))
    _append_method(out, '_owned_local_flag_for', (('self', 'pos', False), ('name', 'pos', False), ('alloca', 'pos', True)))
    _append_method(out, '_expr_looks_cpython', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_expr_returns_owned_object', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_pcc_pointer_source_is_owned', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_expr_returns_unsafe_raw_pointer', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_find_user_funcdef', (('self', 'pos', False), ('name', 'pos', False)))


def _part_24(out):
    _append_method(out, '_finish_cpy_call_kw', (('self', 'pos', False), ('fn_val', 'pos', False), ('name_hint', 'pos', False), ('pos_exprs', 'pos', False), ('kwargs', 'pos', False), ('operand_order', 'pos', True)))
    _append_method(out, '_fresh', (('self', 'pos', False), ('hint', 'pos', True)))
    _append_method(out, '_func_decorators', (('self', 'pos', False), ('fd', 'pos', False)))
    _append_method(out, '_funcdef_has_yield_sentinel', (('self', 'pos', False), ('fd', 'pos', False)))
    _append_method(out, '_funcdef_is_continuation_factory', (('self', 'pos', False), ('fd', 'pos', False)))
    _append_method(out, '_funcdef_is_transparent_call', (('self', 'pos', False), ('fd', 'pos', False)))
    _append_method(out, '_funcdef_uses_boxed_int_abi', (('self', 'pos', False), ('fd', 'pos', False), ('', 'kw_only', False), ('c_abi_sym', 'kw_only', False)))
    _append_method(out, '_function_arg_ir_type_or_none', (('self', 'pos', False), ('fn', 'pos', False), ('index', 'pos', False), ('ir_arg', 'pos', False)))


def _part_25(out):
    _append_method(out, '_gc_one_slot_borrowed_frame_map', (('self', 'pos', False),))
    _append_method(out, '_gc_one_slot_frame_map', (('self', 'pos', False),))
    _append_method(out, '_gc_release', (('self', 'pos', False), ('obj', 'pos', False), ('label', 'pos', True), ('known_object', 'pos', True)))
    _append_method(out, '_note_global_backed_value', (('self', 'pos', False), ('value', 'pos', False), ('source', 'pos', False)))
    _append_method(out, '_emit_class_receiver', (('self', 'pos', False), ('info', 'pos', False)))
    _append_method(out, '_value_available_at_insertion_point', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_gc_release_if_owned', (('self', 'pos', False), ('obj', 'pos', False), ('source_expr', 'pos', False)))
    _append_method(out, '_emit_bit_as_bool_object', (('self', 'pos', False), ('bit', 'pos', False), ('label', 'pos', False)))


def _part_26(out):
    _append_method(out, '_note_never_gc_object', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_value_is_never_gc_object', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_gc_retain', (('self', 'pos', False), ('obj', 'pos', False), ('name', 'pos', True), ('known_object', 'pos', True)))
    _append_method(out, '_gc_frame_entry', (('self', 'pos', False), ('name', 'pos', False), ('slots', 'pos', False), ('frame_map', 'pos', True)))
    _append_method(out, '_emit_slot_call_binary_in_place', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False), ('runtime_name', 'pos', False), ('output', 'pos', False)))
    _append_method(out, '_slot_call_in_place_operand', (('self', 'pos', False), ('operand', 'pos', False)))
    _append_method(out, '_get_floor_intrinsic', (('self', 'pos', False),))
    _append_method(out, '_get_fmt_bool_false', (('self', 'pos', False),))


def _part_27(out):
    _append_method(out, '_get_fmt_bool_true', (('self', 'pos', False),))
    _append_method(out, '_get_fmt_float', (('self', 'pos', False),))
    _append_method(out, '_get_fmt_int', (('self', 'pos', False),))
    _append_method(out, '_has_starred_unpack', (('self', 'pos', False), ('arg_exprs', 'pos', False)))
    _append_method(out, '_has_starstar_unpack', (('self', 'pos', False), ('arg_exprs', 'pos', False), ('kwargs', 'pos', False)))
    _append_method(out, '_has_unpacked_operands', (('self', 'pos', False), ('arg_exprs', 'pos', False), ('kwargs', 'pos', False)))
    _append_method(out, '_init_l1_state', (('self', 'pos', False), ('module', 'pos', False), ('emit_cpy_main_exitcode', 'pos', False), ('ir_scaffold_mode', 'pos', False)))
    _append_method(out, '_instruction_is_terminator', (('self', 'pos', False), ('instr', 'pos', False)))


def _part_28(out):
    _append_method(out, '_instruction_opname_text', (('self', 'pos', False), ('instr', 'pos', False)))
    _append_method(out, '_int_expr_needs_exact_object_boundary', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_int_exprs_are_boxed', (('self', 'pos', False),))
    _append_method(out, '_ir_module_symbol_target', (('self', 'pos', False), ('attr', 'pos', False)))
    _append_method(out, '_ir_scaffold_class_symbol', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_ir_scaffold_enabled', (('self', 'pos', False),))
    _append_method(out, '_ir_type_matches', (('self', 'pos', False), ('actual', 'pos', False), ('expected', 'pos', False)))
    _append_method(out, '_is_extern_scaffold_import_module', (('self', 'pos', False), ('module_name', 'pos', False)))


def _part_29(out):
    _append_method(out, '_is_object', (('self', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_is_scalar', (('self', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_is_starred_unpack', (('self', 'pos', False), ('arg_exprs', 'pos', False)))
    _append_method(out, '_is_starred_unpack_expr', (('self', 'pos', False), ('arg', 'pos', False)))
    _append_method(out, '_is_test_facade_import_module', (('self', 'pos', False), ('module_name', 'pos', False)))
    _append_method(out, '_join_reversed_strs', (('self', 'pos', False), ('parts', 'pos', False)))
    _append_method(out, '_lambda_attr_chain', (('self', 'pos', False), ('expr', 'pos', False), ('param_name', 'pos', False)))
    _append_method(out, '_lambda_method_call', (('self', 'pos', False), ('expr', 'pos', False), ('param_name', 'pos', False)))


def _part_30(out):
    _append_method(out, '_lambda_simple_subscript', (('self', 'pos', False), ('expr', 'pos', False), ('param_name', 'pos', False)))
    _append_method(out, '_load_cpython_builtin', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_map_type', (('self', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_mark_cpy_value', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_mark_owned_cpy_value', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_cpy_value_is_owned', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_forget_owned_cpy_value', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_release_cpy_callable_if_owned', (('self', 'pos', False), ('fn_val', 'pos', False)))


def _part_31(out):
    _append_method(out, '_guard_cpy_value_not_null', (('self', 'pos', False), ('value', 'pos', False), ('owned_on_error', 'pos', True), ('rooted_pcc_on_error', 'pos', True), ('pinned_pcc_on_error', 'pos', True), ('pcc_release_on_error', 'pos', True)))
    _append_method(out, '_guard_cpy_status_not_negative', (('self', 'pos', False), ('status', 'pos', False), ('owned_on_error', 'pos', True), ('rooted_pcc_on_error', 'pos', True), ('pinned_pcc_on_error', 'pos', True), ('pcc_release_on_error', 'pos', True)))
    _append_method(out, '_cpy_literal_cleanup_values', (('self', 'pos', False), ('container', 'pos', False), ('first_callable', 'pos', False), ('second_callable', 'pos', False), ('pending_owned', 'pos', False), ('extra_owned', 'pos', True)))
    _append_method(out, '_load_cpython_builtin_with_cleanup', (('self', 'pos', False), ('name', 'pos', False), ('live_owned', 'pos', False), ('pinned_pcc', 'pos', True)))
    _append_method(out, '_cpy_kw_mapping_is_own_kwargs_param', (('self', 'pos', False), ('kwargs_expr', 'pos', False)))
    _append_method(out, '_require_supported_cpy_kw_mapping', (('self', 'pos', False), ('kwargs_expr', 'pos', False)))
    _append_method(out, '_leave_container_temp_root', (('self', 'pos', False), ('slot', 'pos', False)))
    _append_method(out, '_make_cpy_operand_cleanup_block', (('self', 'pos', False), ('live_owned', 'pos', False), ('rooted_pcc', 'pos', False), ('target', 'pos', False), ('name', 'pos', False), ('pinned_pcc', 'pos', True), ('rooted_pcc_lifetimes', 'pos', True)))


def _part_32(out):
    _append_method(out, '_emit_expr_with_cpy_operand_cleanup', (('self', 'pos', False), ('expr', 'pos', False), ('live_owned', 'pos', False), ('rooted_pcc', 'pos', True), ('pinned_pcc', 'pos', True), ('as_pcc_object', 'pos', True), ('as_object', 'pos', True), ('as_i64', 'pos', True), ('rooted_pcc_lifetimes', 'pos', True), ('keep_object', 'pos', True)))
    _append_method(out, '_begin_cpy_operand_evaluation', (('self', 'pos', False), ('fn_val', 'pos', False)))
    _append_method(out, '_emit_checked_cpython_call_arg', (('self', 'pos', False), ('expr', 'pos', False), ('live_owned', 'pos', False), ('rooted_pcc_on_error', 'pos', True)))
    _append_method(out, '_bridge_cpy_arglist_operand', (('self', 'pos', False), ('value', 'pos', False), ('cpy_live_owned', 'pos', False), ('rooted_pcc_on_error', 'pos', True)))
    _append_method(out, '_mark_owned_local_for_unpack_target', (('self', 'pos', False), ('target', 'pos', False), ('value_ty', 'pos', False), ('value_is_owned', 'pos', True)))
    _append_method(out, '_mark_owned_local_if_object', (('self', 'pos', False), ('name', 'pos', False), ('ir_ty', 'pos', False), ('expr', 'pos', True)))
    _append_method(out, '_marshal_to_cpython', (('self', 'pos', False), ('v', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_marshal_to_cpython_consuming_source', (('self', 'pos', False), ('value', 'pos', False), ('value_ty', 'pos', False), ('source_expr', 'pos', False), ('cpy_owned_on_error', 'pos', True), ('rooted_pcc_on_error', 'pos', True), ('pinned_pcc_on_error', 'pos', True), ('pcc_release_on_error', 'pos', True)))


def _part_33(out):
    _append_method(out, '_maybe_emit_builtin_type_method', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_maybe_emit_bytes_method_via_dyn', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_maybe_emit_discard_assignment', (('self', 'pos', False), ('target', 'pos', False), ('value_expr', 'pos', False)))
    _append_method(out, '_maybe_emit_exact_int_object', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_maybe_emit_valueclass_constructor_payload', (('self', 'pos', False), ('target_ty', 'pos', False), ('value_expr', 'pos', False)))
    _append_method(out, '_maybe_emit_issubclass_builtin', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_maybe_register_class_alias_assign', (('self', 'pos', False), ('stmt', 'pos', False)))
    _append_method(out, '_method_arg_prefers_native_callable_value', (('self', 'pos', False), ('expr', 'pos', False)))


def _part_34(out):
    _append_method(out, '_method_returns_receiver', (('self', 'pos', False), ('fd', 'pos', False)))
    _append_method(out, '_module_global_valueclass_payload_field_slot', (('self', 'pos', False), ('gv', 'pos', False), ('field_path', 'pos', False), ('', 'kw_only', False), ('name', 'kw_only', False)))
    _append_method(out, '_module_global_needs_teardown', (('self', 'pos', False), ('gv', 'pos', False), ('declared_ty', 'pos', False)))
    _append_method(out, '_module_symbol_suffix', (('self', 'pos', False), ('module_name', 'pos', True)))
    _append_method(out, '_module_teardown_name', (('self', 'pos', False), ('module_name', 'pos', True)))
    _append_method(out, '_name_returns_native_builtin_callable_value', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_name_returns_owned_function_value', (('self', 'pos', False), ('ident', 'pos', False)))
    _append_method(out, '_native_builtin_module_for_name', (('self', 'pos', False), ('ident', 'pos', False)))


def _part_35(out):
    _append_method(out, '_native_builtin_value_for_name', (('self', 'pos', False), ('ident', 'pos', False)))
    _append_method(out, '_note_owned_object_value', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_note_scalar_box', (('self', 'pos', False), ('scalar', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_value_is_owned_object', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_note_owned_dynamic_call_value', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_value_is_owned_dynamic_call', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_native_builtin_value_kind_for_expr', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_native_module_attr_global', (('self', 'pos', False), ('module_name', 'pos', False), ('attr_name', 'pos', False)))


def _part_36(out):
    _append_method(out, '_native_module_for_name', (('self', 'pos', False), ('ident', 'pos', False)))
    _append_method(out, '_sys_attribute_is_assigned', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_visible_module_alias', (('self', 'pos', False), ('aliases', 'pos', False), ('ident', 'pos', False)))
    _append_method(out, '_program_module_variable', (('self', 'pos', False), ('module_name', 'pos', False), ('attr_name', 'pos', False)))
    _append_method(out, '_shared_module_variable', (('self', 'pos', False), ('target', 'pos', False)))
    _append_method(out, '_native_module_expr_export_info', (('self', 'pos', False), ('module_expr', 'pos', False), ('attr_name', 'pos', False), ('for_guard', 'pos', True)))
    _append_method(out, '_ordered_declare_extern_class_args', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_param_ir_and_bind_type', (('self', 'pos', False), ('arg', 'pos', False), ('', 'kw_only', False), ('require_annotation', 'kw_only', False), ('owner_name', 'kw_only', False), ('box_int_params', 'kw_only', True)))


def _part_37(out):
    _append_method(out, '_patch_fn_err_exit_gc_root_leave', (('self', 'pos', False), ('name', 'pos', False), ('alloca', 'pos', False)))
    _append_method(out, '_position_at_entry_hoist_point', (('self', 'pos', False),))
    _append_method(out, '_prescan_function_module_globals', (('self', 'pos', False), ('fd', 'pos', False)))
    _append_method(out, '_ptr_to_cstr', (('self', 'pos', False), ('gv', 'pos', False)))
    _append_method(out, '_push_try_err_block', (('self', 'pos', False), ('err_bb', 'pos', False)))
    _append_method(out, '_raw_scaffold_object_rhs_is_owned', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_register_extern_scaffold_imports', (('self', 'pos', False), ('stmt', 'pos', False)))
    _append_method(out, '_register_native_builtin_import_from_aliases', (('self', 'pos', False), ('stmt', 'pos', False), ('import_module', 'pos', False)))


def _part_38(out):
    _append_method(out, '_register_native_builtin_module_alias', (('self', 'pos', False), ('local_name', 'pos', False), ('module_name', 'pos', False)))
    _append_method(out, '_register_unsafe_scaffold_imports', (('self', 'pos', False), ('stmt', 'pos', False)))
    _append_method(out, '_release_context_label', (('self', 'pos', False), ('kind', 'pos', False)))
    _append_method(out, '_release_existing_owned_local', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_release_expr_label', (('self', 'pos', False), ('kind', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_resolve_call_kwargs', (('self', 'pos', False), ('positional', 'pos', False), ('kwargs_pairs', 'pos', False), ('formal_args', 'pos', False), ('skip_self', 'pos', True)))
    _append_method(out, '_resolve_class_alias', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_resolve_class_attr_mro', (('self', 'pos', False), ('class_name', 'pos', False), ('attr_name', 'pos', False)))


def _part_39(out):
    _append_method(out, '_resolve_method_mro', (('self', 'pos', False), ('class_name', 'pos', False), ('method_name', 'pos', False)))
    _append_method(out, '_resolve_relative_import', (('self', 'pos', False), ('stmt', 'pos', False)))
    _append_method(out, '_restore_try_err_block', (('self', 'pos', False), ('prev_err_block', 'pos', False)))
    _append_method(out, '_should_box_python_ints', (('self', 'pos', False),))
    _append_method(out, '_strict_first_cpy_call', (('self', 'pos', False), ('fn', 'pos', False)))
    _append_method(out, '_strict_stub_user_function_with_cpy_fallback', (('self', 'pos', False), ('fn', 'pos', False), ('fd', 'pos', False)))
    _append_method(out, '_strict_stub_function_with_cpy_fallback', (('self', 'pos', False), ('fn', 'pos', False), ('function_name', 'pos', False)))
    _append_method(out, '_storage_ir_type', (('self', 'pos', False), ('ty', 'pos', False)))


def _part_40(out):
    _append_method(out, '_store_entry_initializer', (('self', 'pos', False), ('ptr', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_store_module_global_root_value', (('self', 'pos', False), ('gv', 'pos', False), ('value', 'pos', False), ('', 'kw_only', False), ('declared_ty', 'kw_only', True), ('value_is_owned', 'kw_only', True), ('is_cpy_value', 'kw_only', True), ('raw_pointer', 'kw_only', True)))
    _append_method(out, '_clear_module_global_valueclass_payload_roots', (('self', 'pos', False), ('gv', 'pos', False), ('declared_ty', 'pos', False)))
    _append_method(out, '_refresh_module_global_valueclass_payload_roots', (('self', 'pos', False), ('gv', 'pos', False), ('declared_ty', 'pos', False)))
    _append_method(out, '_threading_constructor_kind_for_expr', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_threading_list_elem_kind_for_expr', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_threading_list_elem_kind_for_type', (('self', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_to_double', (('self', 'pos', False), ('v', 'pos', False), ('ty', 'pos', False)))


def _part_41(out):
    _append_method(out, '_object_to_double', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_to_int64', (('self', 'pos', False), ('v', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_truthy', (('self', 'pos', False), ('v', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_try_emit_native_file_stream_print', (('self', 'pos', False), ('call', 'pos', False)))
    _append_method(out, '_emit_print_flush', (('self', 'pos', False), ('call', 'pos', False), ('stream_kind', 'pos', False)))
    _append_method(out, '_emit_print_one', (('self', 'pos', False), ('arg', 'pos', False)))
    _append_method(out, '_unpack_target_value_is_owned', (('self', 'pos', False), ('value_ty', 'pos', False)))
    _append_method(out, '_unbox_scalar_attr_result', (('self', 'pos', False), ('result', 'pos', False), ('result_ty', 'pos', False), ('read', 'pos', True)))


def _part_42(out):
    _append_method(out, '_unbox_expected_scalar', (('self', 'pos', False), ('value', 'pos', False), ('scalar_ty', 'pos', False), ('span', 'pos', False), ('owned', 'pos', False)))
    _append_method(out, '_emit_expr_for_type', (('self', 'pos', False), ('expr', 'pos', False), ('target_ty', 'pos', False)))
    _append_method(out, '_emit_expr_keeping_object', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_expected_scalar_type', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_selects_expected_scalar', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_operand_truth', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_expected_receiver_class', (('self', 'pos', False), ('receiver', 'pos', False)))
    _append_method(out, '_instance_receiver_class', (('self', 'pos', False), ('receiver', 'pos', False)))


def _part_43(out):
    _append_method(out, '_emit_checked_property_read', (('self', 'pos', False), ('expr', 'pos', False), ('owner', 'pos', False), ('getter', 'pos', False), ('obj', 'pos', False), ('runtime_attr_name', 'pos', False)))
    _append_method(out, '_property_follows_receiver', (('self', 'pos', False), ('receiver', 'pos', False), ('owner', 'pos', False), ('name', 'pos', False), ('kind', 'pos', False)))
    _append_method(out, '_unsafe_intrinsic_for_name', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_unsafe_checked_i64_value', (('self', 'pos', False), ('value', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_unsafe_void_result', (('self', 'pos', False),))
    _append_method(out, '_utf8_byte_values', (('self', 'pos', False), ('payload', 'pos', False)))
    _append_method(out, '_valueclass_field_info', (('self', 'pos', False), ('ty', 'pos', False), ('attr_name', 'pos', False)))
    _append_method(out, '_valueclass_field_payload_ir_type', (('self', 'pos', False), ('field_ty', 'pos', False)))


def _part_44(out):
    _append_method(out, '_valueclass_payload_expr_type', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_valueclass_payload_pointer_field_paths', (('self', 'pos', False), ('ty', 'pos', False), ('prefix', 'pos', True)))
    _append_method(out, '_emit_entry_valueclass_payload_field_slot', (('self', 'pos', False), ('payload_alloca', 'pos', False), ('field_path', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_ensure_valueclass_payload_gc_roots', (('self', 'pos', False), ('name', 'pos', False), ('payload_alloca', 'pos', False), ('ty', 'pos', False), ('', 'kw_only', False), ('borrowed', 'kw_only', True)))
    _append_method(out, '_emit_valueclass_payload_field_eq', (('self', 'pos', False), ('lhs_field', 'pos', False), ('rhs_field', 'pos', False), ('field_ty', 'pos', False)))
    _append_method(out, '_emit_valueclass_payload_fields_eq', (('self', 'pos', False), ('lhs', 'pos', False), ('rhs', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_valueclass_payload_ir_type', (('self', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_is_valueclass_payload_type', (('self', 'pos', False), ('ty', 'pos', False)))


def _part_45(out):
    _append_method(out, '_virtual_thread_frame_map', (('self', 'pos', False), ('n_slots', 'pos', False)))
    _append_method(out, '_weakref_call_expr_returns_owned_object', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_weakref_constructor_kind_for_expr', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_abi_ir_type', (('self', 'pos', False), ('ty', 'pos', False), ('', 'kw_only', False), ('box_int_abi', 'kw_only', False)))
    _append_method(out, '_attr_name_ptr', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_codegen_trace_dump', (('self', 'pos', False), ('exc', 'pos', False)))
    _append_method(out, '_codegen_trace_push', (('self', 'pos', False), ('boundary', 'pos', False), ('stmt_index', 'pos', False), ('stmt_kind', 'pos', False), ('expr_kind', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_codegen_trace_set_stmt_context', (('self', 'pos', False), ('stmt_index', 'pos', False), ('stmt_kind', 'pos', False)))


def _part_46(out):
    _append_method(out, '_codegen_trace_span', (('self', 'pos', False), ('node', 'pos', False)))
    _append_method(out, '_emit_attribute_error_if_null', (('self', 'pos', False), ('value', 'pos', False), ('attr_name', 'pos', False), ('span', 'pos', False), ('module_name', 'pos', True)))
    _append_method(out, '_emit_direct_method_call', (('self', 'pos', False), ('method_fn', 'pos', False), ('self_val', 'pos', False), ('info', 'pos', False), ('method_name', 'pos', False), ('arg_exprs', 'pos', False), ('kwargs', 'pos', True), ('park_expr', 'pos', True), ('result_slot', 'pos', True), ('receiver_expr', 'pos', True)))
    _append_method(out, '_emit_async_native_func_value_adapter', (('self', 'pos', False), ('orig_name', 'pos', False), ('body_adapter', 'pos', False), ('code', 'pos', False)))
    _append_method(out, '_active_handler_exception_for_current_function', (('self', 'pos', False),))
    _append_method(out, '_traceback_func_name', (('self', 'pos', False),))
    _append_method(out, '_emit_exception_frame', (('self', 'pos', False), ('exc', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_emit_generator_wrapper_function', (('self', 'pos', False), ('fd', 'pos', False), ('fn', 'pos', False), ('symbol_name', 'pos', True), ('class_info', 'pos', True), ('method_kind', 'pos', True)))


def _part_47(out):
    _append_method(out, '_emit_native_func_signature', (('self', 'pos', False), ('original_args', 'pos', False)))
    _append_method(out, '_emit_stmt', (('self', 'pos', False), ('stmt', 'pos', False)))
    _append_method(out, '_emit_thread_safepoint', (('self', 'pos', False),))
    _append_method(out, '_emit_application_safepoint', (('self', 'pos', False), ('runs_signal_handlers', 'pos', True)))
    _append_method(out, '_instrument_python_activation', (('self', 'pos', False), ('fn', 'pos', False), ('qualname', 'pos', True), ('module_frame', 'pos', True), ('captured', 'pos', True), ('generator', 'pos', True)))
    _append_method(out, '_open_python_activation', (('self', 'pos', False), ('fn', 'pos', False), ('module_frame', 'pos', True)))
    _append_method(out, '_pooled_cstr_ptr', (('self', 'pos', False), ('payload', 'pos', False), ('prefix', 'pos', True)))
    _append_method(out, '_zero_of', (('self', 'pos', False), ('ir_ty', 'pos', False)))


def _part_48(out):
    _append_method(out, '_begin_handled_exception_scope', (('self', 'pos', False), ('exception_slot', 'pos', False), ('preserve', 'pos', True), ('suspends', 'pos', True)))
    _append_method(out, '_emit_handled_exception_scope_exit', (('self', 'pos', False), ('entry', 'pos', False), ('clear_root', 'pos', True), ('binding_slot', 'pos', True), ('binding_name', 'pos', True)))
    _append_method(out, '_emit_suspend_handled_exception_scopes', (('self', 'pos', False),))
    _append_method(out, '_emit_resume_handled_exception_scopes', (('self', 'pos', False),))
    _append_method(out, '_emit_chain_pending_handled_exception', (('self', 'pos', False),))
    _append_method(out, '_exception_selection_owner_slot', (('self', 'pos', False), ('value', 'pos', False), ('label', 'pos', False), ('owner_name', 'pos', True)))
    _append_method(out, '_clear_exception_selection_owner_slot', (('self', 'pos', False), ('slot', 'pos', False)))
    _append_method(out, '_handler_name_is_global', (('self', 'pos', False), ('name', 'pos', False)))


def _part_49(out):
    _append_method(out, '_prepare_handler_name', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_emit_exception_class_match', (('self', 'pos', False), ('expr', 'pos', False), ('frame_slot', 'pos', True)))
    _append_method(out, '_generator_boxes_python_ints', (('self', 'pos', False), ('fd', 'pos', False)))
    _append_method(out, '_generator_tuple_build_name', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_generator_expr_may_suspend', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_suspending_tuple_literal', (('self', 'pos', False), ('expr', 'pos', False), ('build_slot', 'pos', False), ('item_slot', 'pos', False)))
    _append_method(out, '_emit_display_of_values', (('self', 'pos', False), ('maker', 'pos', False), ('items', 'pos', False), ('pins', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_makes_display_in_one_call', (('self', 'pos', False), ('elems', 'pos', False)))


def _part_50(out):
    _append_method(out, '_emit_cancel_pending_return_roots', (('self', 'pos', False), ('loop_exit', 'pos', True), ('root_base', 'pos', True), ('only_slot', 'pos', True)))
    _append_method(out, '_emit_owned_return_through_finally', (('self', 'pos', False), ('value', 'pos', False), ('stmt', 'pos', False), ('source_slot', 'pos', True)))
    _append_method(out, '_emit_generator_yield_expr', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_builtin_exception_and_branch', (('self', 'pos', False), ('exc_name', 'pos', False), ('message', 'pos', False), ('span', 'pos', False), ('', 'kw_only', False), ('open_dead_continuation', 'kw_only', True), ('about', 'kw_only', True)))
    _append_method(out, '_owned_operands', (('self', 'pos', False), ('operands', 'pos', False)))
    _append_method(out, '_call_releasing_operands', (('self', 'pos', False), ('runtime_name', 'pos', False), ('args', 'pos', False), ('operands', 'pos', False), ('span', 'pos', False), ('name', 'pos', True)))
    _append_method(out, '_owned_release_needed', (('self', 'pos', False), ('obj', 'pos', False), ('source_expr', 'pos', False)))
    _append_method(out, '_release_operands', (('self', 'pos', False), ('values', 'pos', False)))


def _part_51(out):
    _append_method(out, '_extern_enter_root', (('self', 'pos', False), ('value', 'pos', False), ('owned', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_extern_load_root', (('self', 'pos', False), ('root', 'pos', False)))
    _append_method(out, '_extern_take_root', (('self', 'pos', False), ('root', 'pos', False)))
    _append_method(out, '_extern_release_roots', (('self', 'pos', False), ('roots', 'pos', False)))
    _append_method(out, '_extern_cleanup_block', (('self', 'pos', False), ('roots', 'pos', False), ('target', 'pos', False), ('leases', 'pos', True)))
    _append_method(out, '_extern_release_foreign_leases', (('self', 'pos', False), ('leases', 'pos', False)))
    _append_method(out, '_extern_check_lease_cleanup', (('self', 'pos', False), ('failed', 'pos', False), ('roots', 'pos', False)))
    _append_method(out, '_extern_raise_pending', (('self', 'pos', False), ('error_block', 'pos', False), ('owned_result', 'pos', True)))


def _part_52(out):
    _append_method(out, '_new_slot_call_root', (('self', 'pos', False), ('label', 'pos', False), ('synchronous_lexical', 'pos', True)))
    _append_method(out, '_slot_call_root_is_registered', (('self', 'pos', False), ('slot', 'pos', False)))
    _append_method(out, '_slot_call_root_record', (('self', 'pos', False), ('slot', 'pos', False)))
    _append_method(out, '_emit_root_slot_move', (('self', 'pos', False), ('destination', 'pos', False), ('source', 'pos', False), ('', 'kw_only', False), ('label', 'kw_only', True), ('name', 'kw_only', True), ('private_destination', 'kw_only', True)))
    _append_method(out, '_slot_call_result_sink', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_slot_call_note_published', (('self', 'pos', False), ('slot', 'pos', False)))
    _append_method(out, '_release_slot_call_roots', (('self', 'pos', False), ('roots', 'pos', False)))
    _append_method(out, '_note_operand_end', (('self', 'pos', False), ('slot', 'pos', False)))


def _part_53(out):
    _append_method(out, '_slot_call_cleanup_block', (('self', 'pos', False), ('roots', 'pos', False), ('target', 'pos', False), ('leases', 'pos', True)))
    _append_method(out, '_slot_call_check_status', (('self', 'pos', False), ('status', 'pos', False), ('operation', 'pos', False), ('span', 'pos', True)))
    _append_method(out, '_slot_call_copy_source', (('self', 'pos', False), ('destination', 'pos', False), ('source', 'pos', False), ('borrowed', 'pos', True), ('span', 'pos', True)))
    _append_method(out, '_slot_call_name_source', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_publish_slot_call_owned', (('self', 'pos', False), ('slot', 'pos', False), ('value', 'pos', False), ('', 'kw_only', False), ('label', 'kw_only', True)))
    _append_method(out, '_emit_slot_call_operand', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False), ('borrow_stable', 'pos', True), ('callee', 'pos', True), ('later', 'pos', True)))
    _append_method(out, '_emit_slot_call_operand_lowered', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False), ('borrow_stable', 'pos', True), ('callee', 'pos', True)))
    _append_method(out, '_ordinary_call_needs_runtime_binding', (('self', 'pos', False), ('expr', 'pos', False), ('fd', 'pos', False), ('skip_self', 'pos', True), ('require_object_result', 'pos', True)))


def _part_54(out):
    _append_method(out, '_super_call_needs_runtime_binding', (('self', 'pos', False), ('args', 'pos', False), ('kwargs', 'pos', False), ('fd', 'pos', False), ('skip_self', 'pos', False)))
    _append_method(out, '_emit_runtime_bound_user_call', (('self', 'pos', False), ('expr', 'pos', False), ('name', 'pos', False), ('fn', 'pos', False), ('return_type', 'pos', True), ('', 'kw_only', False), ('loaded_positional_method', 'kw_only', True), ('method_receiver', 'kw_only', True), ('operation', 'kw_only', True)))
    _append_method(out, '_emit_direct_user_function_call', (('self', 'pos', False), ('', 'kw_only', False), ('display_name', 'kw_only', False), ('fn', 'kw_only', False), ('ast_func_def', 'kw_only', False), ('args', 'kw_only', False), ('kwargs', 'kw_only', False), ('hoist_capture_name', 'kw_only', True)))
    _append_method(out, '_native_class_method_def', (('self', 'pos', False), ('class_info', 'pos', False), ('method_name', 'pos', False)))
    _append_method(out, '_func_c_abi_export_symbol', (('self', 'pos', False), ('fd', 'pos', False)))
    _append_method(out, '_finish_native_callable_metadata', (('self', 'pos', False), ('output', 'pos', False), ('code', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_slot_call_published_module_ref', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_slot_call_default_global_ref', (('self', 'pos', False), ('expr', 'pos', False)))


def _part_55(out):
    _append_method(out, '_emit_slot_call_module_value', (('self', 'pos', False), ('module_name', 'pos', False), ('attr_name', 'pos', False), ('span', 'pos', False), ('label', 'pos', False), ('name_expr', 'pos', True)))
    _append_method(out, '_emit_slot_call_conditional', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_slot_call_short_circuit', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False), ('need_truth', 'pos', True)))
    _append_method(out, '_take_slot_call_root', (('self', 'pos', False), ('slot', 'pos', False), ('source_expr', 'pos', True)))
    _append_method(out, '_slot_call_runtime_call', (('self', 'pos', False), ('runtime_name', 'pos', False), ('roots', 'pos', False), ('', 'kw_only', False), ('result_slot', 'kw_only', True), ('suffix_args', 'kw_only', True), ('argument_order', 'kw_only', True), ('span', 'kw_only', True), ('exception_slot', 'kw_only', True)))
    _append_method(out, '_emit_slot_call_sequence', (('self', 'pos', False), ('elems', 'pos', False), ('label', 'pos', False), ('tuple_result', 'pos', False)))
    _append_method(out, '_emit_slot_call_args_tuple', (('self', 'pos', False), ('args', 'pos', False), ('label', 'pos', True), ('display', 'pos', True)))
    _append_method(out, '_slot_call_deferred_star', (('self', 'pos', False), ('args', 'pos', False)))


def _part_56(out):
    _append_method(out, '_finish_slot_call_deferred_star', (('self', 'pos', False), ('args_root', 'pos', False), ('span', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_slot_call_set', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_slot_call_split_operands', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_slot_call_object', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', True), ('module_name', 'pos', True), ('attr_name', 'pos', True), ('receiver_slot', 'pos', True), ('result_slot', 'pos', True), ('', 'kw_only', False), ('loaded_positional_method', 'kw_only', True), ('callee', 'kw_only', True)))
    _append_method(out, '_emit_slot_call_static_import', (('self', 'pos', False), ('expr', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_emit_slot_call_guarded_native', (('self', 'pos', False), ('expr', 'pos', False), ('name', 'pos', False), ('fn', 'pos', False), ('fd', 'pos', False), ('adapter_name', 'pos', False)))
    _append_method(out, '_emit_static_user_function_call', (('self', 'pos', False), ('expr', 'pos', False), ('name', 'pos', False), ('fn', 'pos', False), ('ast_func_def', 'pos', True)))
    _append_method(out, '_native_module_alias_export_info', (('self', 'pos', False), ('alias_name', 'pos', False), ('attr_name', 'pos', False), ('for_guard', 'pos', True)))


def _part_57(out):
    _append_method(out, '_native_builtin_compiled_export_info', (('self', 'pos', False), ('alias_name', 'pos', False), ('attr_name', 'pos', False)))
    _append_method(out, '_dynamic_export_call_value', (('self', 'pos', False), ('expr', 'pos', False), ('result', 'pos', False)))
    _append_method(out, '_emit_slot_call_from_roots', (('self', 'pos', False), ('callable_root', 'pos', False), ('positional_roots', 'pos', False), ('keyword_roots', 'pos', False), ('output', 'pos', False), ('held_roots', 'pos', False), ('target', 'pos', False), ('span', 'pos', False), ('label', 'pos', False), ('deferred', 'pos', True)))
    _append_method(out, '_static_import_call_abi', (('self', 'pos', False), ('fn', 'pos', False)))
    _append_method(out, '_emit_slot_call_dict', (('self', 'pos', False), ('pairs', 'pos', False), ('span', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_slot_call_subscript', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_slot_call_int_constructor', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_owned_text_conversion', (('self', 'pos', False), ('expr', 'pos', False), ('runtime_name', 'pos', False)))


def _part_58(out):
    _append_method(out, '_emit_owned_unary_runtime_call', (('self', 'pos', False), ('expr', 'pos', False), ('runtime_name', 'pos', False), ('receiver_tags', 'pos', True)))
    _append_method(out, '_emit_owned_descriptor_constructor', (('self', 'pos', False), ('expr', 'pos', False), ('runtime_name', 'pos', False), ('arity', 'pos', False)))
    _append_method(out, '_emit_owned_object_constructor', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_owned_set_constructor', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_set_pop_call', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_dict_get_uses_owned_slots', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_rooted_dict_get', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_owned_os_getenv_call', (('self', 'pos', False), ('expr', 'pos', False)))


def _part_59(out):
    _append_method(out, '_emit_owned_dyn_list_count', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_owned_list_pop', (('self', 'pos', False), ('expr', 'pos', False), ('list_ty', 'pos', True)))
    _append_method(out, '_maybe_emit_owned_str_result', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_owned_bytes_decode', (('self', 'pos', False), ('expr', 'pos', False), ('dynamic', 'pos', False)))
    _append_method(out, '_emit_owned_decode', (('self', 'pos', False), ('expr', 'pos', False), ('receiver_expr', 'pos', False), ('operands', 'pos', False), ('dynamic', 'pos', False)))
    _append_method(out, '_emit_owned_complex_constant', (('self', 'pos', False), ('expr', 'pos', False), ('real', 'pos', False), ('imag', 'pos', False)))
    _append_method(out, '_emit_owned_os_runtime_call', (('self', 'pos', False), ('expr', 'pos', False), ('runtime_name', 'pos', False), ('arguments', 'pos', True), ('sequence', 'pos', True), ('field_index', 'pos', True), ('scalar', 'pos', True)))
    _append_method(out, '_emit_os_path_slot_operand', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))


def _part_60(out):
    _append_method(out, '_native_os_uname_attr_index', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_slot_call_os_uname_attr', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_native_namespace_projection', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_native_sys_attribute_projection', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_sys_attribute_lives_on_module', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_inplace_binop_code', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_object_binop_call', (('self', 'pos', False), ('runtime_fn', 'pos', False), ('lhs_obj', 'pos', False), ('rhs_obj', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_slot_call_namespace_attribute', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))


def _part_61(out):
    _append_method(out, '_emit_slot_call_namespace_value', (('self', 'pos', False), ('projection', 'pos', False), ('name', 'pos', False), ('span', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_native_sys_import_from', (('self', 'pos', False), ('stmt', 'pos', False), ('names', 'pos', False)))
    _append_method(out, '_emit_owned_native_join_call', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_owned_format_call', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_slot_call_binary_runtime', (('self', 'pos', False), ('expr', 'pos', False), ('object_boundary', 'pos', True)))
    _append_method(out, '_emit_slot_call_binary', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False), ('runtime_name', 'pos', False)))
    _append_method(out, '_emit_slot_call_attribute', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_slot_attribute_projection', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))


def _part_62(out):
    _append_method(out, '_slot_attribute_runtime_name', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_slot_call_method_target', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_slot_call_kwargs_object', (('self', 'pos', False), ('kwargs', 'pos', False), ('kwargs_expr', 'pos', False), ('span', 'pos', False), ('label', 'pos', True), ('callable_root', 'pos', True)))
    _append_method(out, '_emit_class_cell_root', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_defining_class_into', (('self', 'pos', False), ('origin', 'pos', False), ('from_class', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_foreign_super_initializer_base', (('self', 'pos', False), ('info', 'pos', False)))
    _append_method(out, '_slot_call_literal_integer_kind', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_slot_call_literal_integer', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))


def _part_63(out):
    _append_method(out, '_emit_rooted_native_callable', (('self', 'pos', False), ('adapter', 'pos', False), ('original_args', 'pos', False), ('capture_exprs', 'pos', False), ('display_name_ptr', 'pos', False), ('qualname', 'pos', False), ('captured', 'pos', False), ('fd', 'pos', False), ('label', 'pos', False), ('cache_gv', 'pos', True), ('enclosing_capture_names', 'pos', True), ('nested_scope', 'pos', True), ('bridge_capture', 'pos', True)))
    _append_method(out, '_emit_native_func_default_root', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_class_namespace_name_root', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_slot_call_valueclass_field_source', (('self', 'pos', False), ('payload_slot', 'pos', False), ('path', 'pos', False), ('module_source', 'pos', False)))
    _append_method(out, '_emit_slot_call_valueclass_field', (('self', 'pos', False), ('payload_slot', 'pos', False), ('path', 'pos', False), ('field_ty', 'pos', False), ('module_source', 'pos', False), ('label', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_emit_slot_call_valueclass_name', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_slot_call_valueclass_attribute', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_emit_lambda_adapter_name_root', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))


def _part_64(out):
    _append_method(out, '_slot_call_unary_runtime', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_slot_call_unary', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False), ('runtime_name', 'pos', False)))
    _append_method(out, '_set_call_operands', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_set_algebra_call', (('self', 'pos', False), ('expr', 'pos', False), ('dynamic', 'pos', True), ('', 'kw_only', False), ('receiver_slot', 'kw_only', True), ('output_slot', 'kw_only', True), ('algebra_method', 'kw_only', True)))
    _append_method(out, '_emit_for_unpack_assign', (('self', 'pos', False), ('stmt', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_emit_generator_yield_value', (('self', 'pos', False), ('value', 'pos', False), ('', 'kw_only', False), ('resume_err_target', 'kw_only', True), ('resume_args_target', 'kw_only', True), ('result_slot', 'kw_only', True), ('delegate_slot', 'kw_only', True), ('source_yield', 'kw_only', True), ('yield_layout', 'kw_only', True), ('passed_target', 'kw_only', True)))
    _append_method(out, '_emit_generator_take_send', (('self', 'pos', False),))
    _append_method(out, '_generator_frame_helper', (('self', 'pos', False), ('operation', 'pos', False)))


def _part_65(out):
    _append_method(out, '_generator_frame_take', (('self', 'pos', False), ('frame', 'pos', False), ('index', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_generator_current_object', (('self', 'pos', False), ('ctx', 'pos', False)))
    _append_method(out, '_generator_current_frame', (('self', 'pos', False), ('ctx', 'pos', False)))
    _append_method(out, '_iterator_builtin_is_shadowed', (('self', 'pos', False), ('name', 'pos', False)))
    _append_method(out, '_emit_iterator_callable_operand', (('self', 'pos', False), ('expr', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_iterator_install_cleanup', (('self', 'pos', False), ('roots', 'pos', False), ('target', 'pos', False)))
    _append_method(out, '_emit_next_owned_step', (('self', 'pos', False), ('iterator', 'pos', False), ('output', 'pos', False), ('pending', 'pos', False), ('stop_class', 'pos', False), ('default', 'pos', False), ('span', 'pos', False), ('found', 'pos', False), ('exhausted', 'pos', False), ('allow_exhaustion', 'pos', False)))
    _append_method(out, '_emit_next_pending_or_default', (('self', 'pos', False), ('output', 'pos', False), ('pending', 'pos', False), ('stop_class', 'pos', False), ('default', 'pos', False), ('span', 'pos', False), ('exhausted', 'pos', False), ('allow_exhaustion', 'pos', False)))


def _part_66(out):
    _append_method(out, '_emit_next_filter_truth', (('self', 'pos', False), ('output', 'pos', False), ('predicate', 'pos', False), ('call_args', 'pos', False), ('pred_result', 'pos', False), ('none_obj', 'pos', False), ('span', 'pos', False)))
    _append_method(out, '_emit_owned_padding_method', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_owned_strip_method', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_ellipsis_literal', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_continuation_slot', (('self', 'pos', False), ('output', 'pos', False), ('arguments', 'pos', False), ('resume', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_generator_slot', (('self', 'pos', False), ('output', 'pos', False), ('fn', 'pos', False), ('formals', 'pos', False), ('arguments', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_spawn_allocation_check', (('self', 'pos', False), ('output', 'pos', False)))
    _append_method(out, '_emit_virtual_thread_owned_spawn', (('self', 'pos', False), ('name', 'pos', False), ('fn', 'pos', False), ('ast_func_def', 'pos', False), ('value_args', 'pos', False), ('runtime_formals', 'pos', False), ('call_expr', 'pos', False), ('generator', 'pos', False)))


def _part_67(out):
    _append_method(out, '_clear_owned_valueclass_payload', (('self', 'pos', False), ('slot', 'pos', False)))
    _append_method(out, '_copy_valueclass_payload', (('self', 'pos', False), ('destination', 'pos', False), ('value', 'pos', False), ('ty', 'pos', False), ('module_destination', 'pos', True)))
    _append_method(out, '_copy_valueclass_payload_fields', (('self', 'pos', False), ('destination', 'pos', False), ('destination_path', 'pos', False), ('value', 'pos', False), ('ty', 'pos', False), ('module_destination', 'pos', True)))
    _append_method(out, '_emit_owned_valueclass_cleanup', (('self', 'pos', False), ('skip_payload', 'pos', True)))
    _append_method(out, '_emit_valueclass_return', (('self', 'pos', False), ('value', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_load_valueclass_payload', (('self', 'pos', False), ('slot', 'pos', False), ('ty', 'pos', False), ('path', 'pos', True), ('module_source', 'pos', True)))
    _append_method(out, '_new_owned_valueclass_payload', (('self', 'pos', False), ('ty', 'pos', False), ('label', 'pos', False)))
    _append_method(out, '_statement_uses_managed_valueclass', (('self', 'pos', False), ('stmt', 'pos', False)))


def _part_68(out):
    _append_method(out, '_valueclass_payload_owned_roots', (('self', 'pos', False), ('slot', 'pos', False)))
    _append_method(out, '_valueclass_payload_source', (('self', 'pos', False), ('value', 'pos', False)))
    _append_method(out, '_ensure_valueclass_error_owner', (('self', 'pos', False),))
    _append_method(out, '_emit_valueclass_payload_expr', (('self', 'pos', False), ('expr', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_emit_valueclass_payload_from_root', (('self', 'pos', False), ('source', 'pos', False), ('ty', 'pos', False)))
    _append_method(out, '_emit_native_adapter_scalar_from_root', (('self', 'pos', False), ('source_root', 'pos', False), ('target_ty', 'pos', False)))
    _append_method(out, '_emit_native_aggregate_adapter_body', (('self', 'pos', False), ('adapter_ir', 'pos', False), ('full_fn', 'pos', False), ('original_args', 'pos', False), ('free_names', 'pos', False), ('return_ty', 'pos', False), ('adapter_fd', 'pos', False)))
    _append_method(out, '_valueclass_indexed_element_type', (('self', 'pos', False), ('ty', 'pos', False)))


def _part_69(out):
    _append_method(out, '_emit_rooted_valueclass_indexed_loop', (('self', 'pos', False), ('iterable', 'pos', False), ('target', 'pos', False), ('statement', 'pos', True), ('comprehension', 'pos', True)))
    _append_method(out, '_emit_direct_method_receiver', (('self', 'pos', False), ('expression', 'pos', False), ('info', 'pos', False), ('method_name', 'pos', False)))
    _append_method(out, '_slot_call_status_report_helper', (('self', 'pos', False),))
    _append_method(out, '_shared_return_pinned_cleanup', (('self', 'pos', False), ('slots', 'pos', False), ('target', 'pos', False)))
    _append_method(out, '_has_one_exit', (('self', 'pos', False),))
    _append_method(out, '_one_exit', (('self', 'pos', False),))
    _append_method(out, '_return_by_one_exit', (('self', 'pos', False), ('value', 'pos', False), ('skip_name', 'pos', False)))
    _append_method(out, '_emit_frame_rooted_object_compare', (('self', 'pos', False), ('expr', 'pos', False)))


def _part_70(out):
    _append_method(out, '_frame_root_slot_for_operand', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_emit_frame_rooted_membership', (('self', 'pos', False), ('expr', 'pos', False), ('runtime_name', 'pos', False)))
    _append_method(out, '_try_inline_error_edge', (('self', 'pos', False), ('condition', 'pos', False), ('target', 'pos', False), ('span', 'pos', False), ('payload', 'pos', False)))
    _append_method(out, '_failure_report_helper', (('self', 'pos', False), ('attribute', 'pos', False)))
    _append_method(out, '_emit_failure_report', (('self', 'pos', False), ('text', 'pos', False), ('span', 'pos', False), ('attribute', 'pos', False)))
    _append_method(out, '_emit_attribute_failure', (('self', 'pos', False), ('failed', 'pos', False), ('attr_name', 'pos', False), ('span', 'pos', False), ('setting', 'pos', False), ('release_on_error', 'pos', True), ('module_name', 'pos', True)))
    _append_method(out, '_emit_error_releases', (('self', 'pos', False), ('values', 'pos', False)))
    _append_method(out, '_branch_with_exception', (('self', 'pos', False), ('span', 'pos', False)))


def _part_71(out):
    _append_method(out, '_fn_err_exit_empties_operands', (('self', 'pos', False), ('target', 'pos', False)))
    _append_method(out, '_fn_err_exit_empty_operand', (('self', 'pos', False), ('slot', 'pos', False)))
    _append_method(out, '_call_is_int_builtin', (('self', 'pos', False), ('expr', 'pos', False)))
    _append_method(out, '_stands_for_c_code', (('self', 'pos', False),))
    _append_method(out, '_module_source_filename', (('self', 'pos', False),))


def _build_static_methods():
    out = []
    _part_0(out)
    _part_1(out)
    _part_2(out)
    _part_3(out)
    _part_4(out)
    _part_5(out)
    _part_6(out)
    _part_7(out)
    _part_8(out)
    _part_9(out)
    _part_10(out)
    _part_11(out)
    _part_12(out)
    _part_13(out)
    _part_14(out)
    _part_15(out)
    _part_16(out)
    _part_17(out)
    _part_18(out)
    _part_19(out)
    _part_20(out)
    _part_21(out)
    _part_22(out)
    _part_23(out)
    _part_24(out)
    _part_25(out)
    _part_26(out)
    _part_27(out)
    _part_28(out)
    _part_29(out)
    _part_30(out)
    _part_31(out)
    _part_32(out)
    _part_33(out)
    _part_34(out)
    _part_35(out)
    _part_36(out)
    _part_37(out)
    _part_38(out)
    _part_39(out)
    _part_40(out)
    _part_41(out)
    _part_42(out)
    _part_43(out)
    _part_44(out)
    _part_45(out)
    _part_46(out)
    _part_47(out)
    _part_48(out)
    _part_49(out)
    _part_50(out)
    _part_51(out)
    _part_52(out)
    _part_53(out)
    _part_54(out)
    _part_55(out)
    _part_56(out)
    _part_57(out)
    _part_58(out)
    _part_59(out)
    _part_60(out)
    _part_61(out)
    _part_62(out)
    _part_63(out)
    _part_64(out)
    _part_65(out)
    _part_66(out)
    _part_67(out)
    _part_68(out)
    _part_69(out)
    _part_70(out)
    _part_71(out)
    return tuple(out)

L1_CODEGEN_STATIC_METHODS = _build_static_methods()
