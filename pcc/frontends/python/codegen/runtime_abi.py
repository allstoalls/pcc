"""Runtime-lib ABI declarations for pcc_py codegen.

Mirrors the C signatures in ``pcc/runtime/include/py_runtime.h``
(Section 3 of docs/plans/python-frontend-interfaces.md). Every function
declared here is a placeholder ``llvmlite.ir.Function`` with external
linkage — the definition lives in ``py_runtime.a`` and is linked in at
exe-build time.

Usage::

    from pcc.frontends.python.codegen.runtime_abi import declare_runtime
    module = ir.Module(name="my_module")
    rt = declare_runtime(module)
    builder.call(rt["py_print"], [obj])

Every entry in ``RUNTIME_SIGNATURES`` corresponds 1:1 with a prototype
in py_runtime.h. Changes to the C header MUST be reflected here (and
vice-versa) — the contract doc is the single source of truth.
"""

from __future__ import annotations

from pcc.analysis.ownership.runtime_calls import RUNTIME_FUNCTION_ATTRS
from pcc.backend.self_backend_target_match import is_aarch64_darwin_triple
from pcc.ir.compat import ir

# -- Canonical LLVM IR types used in the runtime ABI -------------------------

_VOID = ir.VoidType()
_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_DOUBLE = ir.DoubleType()
# Opaque pointer. llvmlite emits typed pointers, but we use i8* as the
# generic ptr everywhere the ABI takes/returns a PyObject*. Subsequent
# opt passes ignore the pointee type for opaque-pointer LLVM versions.
_PTR = _I8.as_pointer()
_I32_PTR = _I32.as_pointer()
_CSTR = _I8.as_pointer()  # const char*
_CSTR_PTR = _CSTR.as_pointer()  # const char**

# ``PyObject*`` is spelled ``_PTR`` at the LLVM-IR level.
_PYOBJ = _PTR


# Table of (return_type, [param_types], var_arg). The names and
# signatures mirror py_runtime.h line-for-line. Whenever adding a new
# runtime function, add the C prototype there first, then mirror here.
# Group related signatures for readability. Preserve aggregate entry order
# and duplicate semantics when moving declarations between helpers. The
# compiler is tested with large ABI-shaped dictionary literals directly.
def _runtime_signatures_part_0():
    return {
    # ---- GC interface ----------------------------------------------
    "pcc_gc_alloc": (_PYOBJ, [_I64, _I32, _I32], False),
    "pcc_gc_pointer_is_managed": (_I64, [_PYOBJ], False),
    "pcc_gc_pointer_register": (_I64, [_PYOBJ], False),
    "pcc_gc_pointer_register_static_literal": (_I64, [_PYOBJ], False),
    "pcc_gc_pointer_unregister": (_I64, [_PYOBJ], False),
    "pcc_gc_retain": (_PYOBJ, [_PYOBJ], False),
    "pcc_gc_release": (_VOID, [_PYOBJ], False),
    "pcc_gc_retain_known": (_PYOBJ, [_PYOBJ], False),
    "pcc_gc_release_known": (_VOID, [_PYOBJ], False),
    "pcc_gc_set_known_ref_checks": (_VOID, [_I64], False),
    "pcc_debug_check_release": (_VOID, [_CSTR, _PYOBJ], False),
    "pcc_gc_load_ptr": (_PYOBJ, [_PYOBJ, _PTR], False),
    "pcc_gc_load_borrowed_ptr": (_PYOBJ, [_PYOBJ, _PTR], False),
    "pcc_gc_resolve_owned_ptr": (_PYOBJ, [_PYOBJ], False),
    "pcc_gc_store_ptr": (_VOID, [_PYOBJ, _PTR, _PYOBJ], False),
    "pcc_gc_store_root": (_VOID, [_PTR, _PYOBJ], False),
    "pcc_gc_clear_root": (_VOID, [_PTR], False),
    "pcc_gc_clear_owned_root": (_VOID, [_PTR, _I64], False),
    "pcc_gc_note_write_barrier": (_VOID, [_PYOBJ, _PYOBJ], False),
    "pcc_gc_note_slot_write_barrier": (_VOID, [_PYOBJ, _PTR, _PYOBJ], False),
    "pcc_gc_scheduler_root_register_handle": (_PTR, [_PTR], False),
    "pcc_gc_scheduler_root_unregister_handle": (_VOID, [_PTR], False),
    "pcc_gc_scheduler_root_register": (_VOID, [_PTR], False),
    "pcc_gc_scheduler_root_unregister": (_VOID, [_PTR], False),
    "pcc_gc_register_continuation_root": (_VOID, [_PTR, _PTR], False),
    "pcc_gc_register_continuation_root_node": (_PTR, [_PTR, _PTR], False),
    "pcc_gc_unregister_continuation_root_node": (_VOID, [_PTR], False),
    "pcc_gc_unregister_continuation_root": (_VOID, [_PTR], False),
    "pcc_gc_trace_continuation_roots": (_I64, [], False),
    "pcc_gc_scheduler_queue_push": (_I64, [_PTR, _PYOBJ], False),
    "pcc_gc_scheduler_queue_pop_into": (_I64, [_PTR, _PTR], False),
    "pcc_gc_frame_enter": (_VOID, [_PTR, _PTR], False),
    "pcc_gc_frame_leave": (_VOID, [_PTR], False),
    "pcc_gc_frame_enter_lifo": (_VOID, [_PTR, _PTR], False),
    "pcc_gc_frame_leave_lifo": (_VOID, [_PTR], False),
    "pcc_gc_consume_precise_stackmap": (
        _I64, [_PTR, _I64, _I64, _PTR, _I64, _I64], False,
    ),
    "pcc_gc_register_precise_stackmap_table": (_VOID, [_PTR], False),
    "pcc_gc_safepoint": (_VOID, [], False),
    "py_signal_poll": (_I64, [], False),
    "pcc_gc_collect": (_I64, [_I32], False),
    "pcc_gc_pin": (_VOID, [_PYOBJ], False),
    "pcc_gc_unpin": (_VOID, [_PYOBJ], False),
    "pcc_gc_foreign_lease_acquire": (_I64, [_PTR], False),
    "pcc_gc_borrowed_lease_acquire": (_I64, [_PTR], False),
    "pcc_gc_foreign_lease_release": (_I64, [_PTR, _I64], False),
    "pcc_gc_publish_owned_root": (_I64, [_PTR], False),
    "py_cleanup_one_root_preserving_exception": (_VOID, [_PTR], False),
    "py_cleanup_one_lease_preserving_exception": (_VOID, [_PTR, _I64], False),
    "pcc_gc_root_copy_lease": (_I64, [_PTR, _PTR], False),
    }


def _runtime_signatures_part_1():
    return {
    # A shared return slot: a root, uncounted on GC0 (return_lowering).
    "pcc_gc_store_return_root": (_VOID, [_PTR, _PYOBJ], False),
    "pcc_gc_store_root_known": (_VOID, [_PTR, _PYOBJ], False),
    "pcc_gc_store_root_take_known": (_VOID, [_PTR, _PYOBJ], False),
    "pcc_gc_root_move": (_I64, [_PTR, _PTR], False),
    "pcc_gc_root_copy_borrowed_lease": (_I64, [_PTR, _PTR], False),
    "pcc_gc_root_copy_local": (_I64, [_PTR, _PTR, _I64], False),
    # The one collector's root copies: a status, no lease token.
    "pcc_gc_root_copy": (_I64, [_PTR, _PTR], False),
    "pcc_gc_root_copy_borrowed": (_I64, [_PTR, _PTR], False),
    "pcc_gc_root_copy_prepare_locked": (_I64, [_PTR, _PTR, _I64, _PTR], False),
    "pcc_gc_root_copy_lease_prepare_locked": (_I64, [_PTR, _PTR, _I64, _PTR], False),
    "pcc_gc_root_copy_lease_finish": (_VOID, [_PTR], False),
    "pcc_gc_object_is_address_pinned": (_I64, [_PYOBJ], False),
    "pcc_gc_take_slot": (_PYOBJ, [_PTR], False),
    "pcc_gc_immortalize": (_VOID, [_PYOBJ], False),
    "py_obj_id": (_I64, [_PYOBJ], False),
    "py_sys_stream_object": (_PYOBJ, [_I64], False),
    "py_sys_stream_set": (_VOID, [_I64, _PYOBJ], False),
    "py_print_to_file": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_call_merge_kwargs_unique": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_call_merge_kwargs_for_call": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_call_require_star_iterable": (_I64, [_PYOBJ], False),
    "py_exc_handle_uncaught": (_I64, [_PYOBJ], False),
    "py_obj_truthy_rooted": (_I64, [_PTR], False),
    "py_bytes_split_full": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _I64], False),
    }


def _runtime_signatures_part_2():
    return {
    "pcc_gc_backend": (_I64, [], False),
    "pcc_py_gc_minor_graph_lock": (_VOID, [], False),
    "pcc_py_gc_minor_graph_unlock": (_VOID, [], False),
    "py_obj_truthy": (_I64, [_PYOBJ], False),
    "py_obj_type_tag": (_I64, [_PYOBJ], False),
    "py_param_annotation_check": (_PYOBJ, [_PYOBJ, _I64, _I64, _CSTR, _CSTR], False),
    "py_str_check": (_I64, [_PYOBJ], False),
    "py_tuple_check": (_I64, [_PYOBJ], False),
    "py_super_new_lookup_slots": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_eq": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_eq_value": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_ne_value": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_int_compare": (_I64, [_PYOBJ, _PYOBJ, _I64], False),
    "py_obj_compare_builtin_rooted": (_I64, [_PTR, _PTR, _I64], False),
    "py_obj_contains_builtin_rooted": (_I64, [_PTR, _PTR], False),
    "py_obj_lt": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_le": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_gt": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_ge": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_richcompare": (_PYOBJ, [_PYOBJ, _PYOBJ, _I64], False),
    # int <op> float by exact value: -1 / 0 / 1, or 2 when the float is NaN.
    "py_int_f64_cmp": (_I64, [_PYOBJ, _DOUBLE], False),
    "py_obj_hash": (_I64, [_PYOBJ], False),
    "py_instance_set_field": (_VOID, [_PYOBJ, _I32, _PYOBJ], False),
    "py_instance_assign_field": (_I64, [_PYOBJ, _I32, _PYOBJ], False),
    "py_instance_set_field_named": (_I64, [_PYOBJ, _I32, _PYOBJ, _CSTR], False),
    "py_instance_assign_field_named": (_I64, [_PYOBJ, _I32, _PYOBJ, _CSTR], False),
    "pcc_gc_telemetry": (_I64, [_I64], False),
    }


def _runtime_signatures_part_3():
    return {
    # Additional managed signatures.
    "pcc_py_gc_minor_graph_lock_for": (_VOID, [_I64], False),
    "py_obj_ternary_pow": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_builtin_round": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_builtin_round1": (_PYOBJ, [_PYOBJ], False),
    "py_builtin_sum": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_builtin_sum1": (_PYOBJ, [_PYOBJ], False),
    "py_builtin_ord": (_I64, [_PYOBJ], False),
    "py_builtin_ord_at": (_I64, [_PYOBJ, _I64], False),
    "py_builtin_len": (_I64, [_PYOBJ], False),
    "py_user_len_result": (_I64, [_PYOBJ], False),
    "py_builtin_function_publish": (_PYOBJ, [_PYOBJ, _CSTR], False),
    "py_builtin_function_publish_in": (_PYOBJ, [_PYOBJ, _CSTR, _CSTR, _CSTR], False),
    "py_builtin_any_all": (_I64, [_PYOBJ, _I64], False),
    "py_obj_raise_not_iterable": (_VOID, [_PYOBJ], False),
    "py_builtin_format": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_builtin_hasattr": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_builtin_attr_name_text": (_CSTR, [_PYOBJ], False),
    }


def _runtime_signatures_part_4():
    return {
    "pcc_gc_backend4_zpage_unregister_owner_payload_span": (
        _I64,
        [_PYOBJ, _PTR],
        False,
    ),
    "pcc_gc_backend4_zpage_retarget_owner_payload_span": (
        _I64,
        [_PYOBJ, _PTR, _PTR, _I64],
        False,
    ),
    }


def _runtime_signatures_part_5():
    return {
    "pcc_gc_scheduler_root_count": (_I64, [], False),
    "pcc_gc_frame_root_slot_count": (_I64, [], False),
    "pcc_gc_continuation_root_slot_count": (_I64, [], False),
    "pcc_gc_coroutine_root_score": (_I64, [], False),
    "pcc_gc_default_unlink_tracked_node": (_VOID, [_PTR], False),
    "pcc_gc_tracked_node_pool_cached_count": (_I64, [], False),
    "pcc_gc_tracked_node_pool_drain": (_VOID, [], False),
    "py_gc_index_insert": (_I64, [_PTR, _PTR], False),
    "py_gc_index_remove": (_PTR, [_PTR], False),
    "py_gc_callbacks_list": (_PYOBJ, [], False),
    "py_gc_callbacks_append": (_VOID, [_PYOBJ], False),
    "py_gc_callbacks_remove": (_VOID, [_PYOBJ], False),
    # ---- Runtime threading substrate -------------------------------
    "pcc_threads_enabled": (_I64, [], False),
    "pcc_current_thread_id": (_I64, [], False),
    "pcc_current_native_thread_token": (_PTR, [], False),
    "pcc_refcount_strategy": (_I64, [], False),
    "pcc_thread_safepoint": (_VOID, [], False),
    }


def _runtime_signatures_part_6():
    return {
    "pcc_thread_stop_requested_acquire": (_I64, [], False),
    "pcc_thread_scheduler_lock_acquired": (_VOID, [], False),
    "pcc_thread_scheduler_lock_released": (_VOID, [], False),
    "pcc_thread_no_park_enter": (_VOID, [], False),
    "pcc_thread_no_park_exit": (_VOID, [], False),
    "pcc_thread_no_park_depth": (_I64, [], False),
    "pcc_thread_owns_stopped_world": (_I64, [], False),
    "pcc_thread_registration_waiter_count": (_I64, [], False),
    "pcc_thread_unregister_current": (_VOID, [], False),
    "pcc_stop_the_world": (_I64, [], False),
    "pcc_resume_world": (_I64, [], False),
    # ---- Native threading module ---------------------------------
    "py_threading_get_ident": (_I64, [], False),
    "py_threading_current_thread": (_PYOBJ, [], False),
    "py_threading_lock_new": (_PYOBJ, [], False),
    "py_threading_lock_acquire": (_I64, [_PYOBJ], False),
    "py_threading_lock_acquire_vthread": (_I64, [_PYOBJ], False),
    "py_threading_lock_release": (_I64, [_PYOBJ], False),
    "py_threading_rlock_new": (_PYOBJ, [], False),
    "py_threading_rlock_acquire": (_I64, [_PYOBJ], False),
    "py_threading_rlock_release": (_I64, [_PYOBJ], False),
    "py_threading_event_new": (_PYOBJ, [], False),
    "py_threading_event_set": (_I64, [_PYOBJ], False),
    "py_threading_event_clear": (_I64, [_PYOBJ], False),
    "py_threading_event_is_set": (_I64, [_PYOBJ], False),
    "py_threading_event_wait": (_I64, [_PYOBJ], False),
    "py_threading_event_wait_vthread": (_I64, [_PYOBJ], False),
    "py_threading_condition_new": (_PYOBJ, [_PYOBJ], False),
    "py_threading_condition_acquire": (_I64, [_PYOBJ], False),
    "py_threading_condition_release": (_I64, [_PYOBJ], False),
    "py_threading_condition_wait": (_I64, [_PYOBJ], False),
    "py_threading_condition_wait_vthread": (_I64, [_PYOBJ], False),
    "py_threading_condition_wait_timeout": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_threading_condition_wait_vthread_timeout": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_threading_condition_wait_resume": (_I64, [_PYOBJ], False),
    "py_threading_condition_wait_cancel": (_I64, [_PYOBJ], False),
    "py_threading_acquire_wait_cancel": (_I64, [_PYOBJ], False),
    "py_threading_condition_acquire_args": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_threading_condition_locked": (_I64, [_PYOBJ], False),
    "py_threading_condition_wait_for": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_threading_condition_notify": (_I64, [_PYOBJ], False),
    "py_threading_condition_notify_args": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_threading_condition_notify_all": (_I64, [_PYOBJ], False),
    "py_threading_semaphore_new": (_PYOBJ, [_I64], False),
    "py_threading_semaphore_acquire": (_I64, [_PYOBJ], False),
    "py_threading_semaphore_acquire_vthread": (_I64, [_PYOBJ], False),
    "py_threading_semaphore_release": (_I64, [_PYOBJ], False),
    "py_threading_thread_new": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_threading_thread_start": (_I64, [_PYOBJ], False),
    "py_threading_thread_join": (_I64, [_PYOBJ], False),
    "py_bytes_join": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    }


def _runtime_signatures_part_7():
    return {
    "pcc_gc_store_root_take": (_VOID, [_PTR, _PYOBJ], False),
    "py_threading_thread_is_alive": (_I64, [_PYOBJ], False),
    # ---- refcount --------------------------------------------------
    "py_incref": (_VOID, [_PYOBJ], False),
    "py_decref": (_VOID, [_PYOBJ], False),
    "pcc_py_type_of": (_I64, [_PYOBJ], False),
    "pcc_thread_safepoint_gate": (_VOID, [], False),
    "pcc_gc_frame_enter_mapped": (_VOID, [_PTR, _PTR], False),
    "pcc_gc_frame_leave_mapped": (_VOID, [_PTR], False),
    "pcc_gc_frame_enter_lifo_mapped": (_VOID, [_PTR, _PTR], False),
    "pcc_gc_frame_leave_lifo_mapped": (_VOID, [_PTR], False),
    # A container literal's own fresh container, rooted while it is filled.
    "pcc_gc_temp_root_enter_fresh": (_VOID, [_PTR, _PYOBJ], False),
    "pcc_gc_temp_root_leave_fresh": (_VOID, [_PTR], False),
    # ---- Bool ------------------------------------------------------
    "py_bool_from_bit": (_PYOBJ, [_I32], False),
    # ---- Int (tagged + bignum) ------------------------------------
    "py_int_from_i64": (_PYOBJ, [_I64], False),
    }


def _runtime_signatures_part_8():
    return {
    "py_int_value_i64": (_I64, [_PYOBJ], False),
    "py_int_from_cstr": (_PYOBJ, [_CSTR, _I32], False),
    "py_int_from_cstr_or_raise": (_PYOBJ, [_CSTR, _I32], False),
    "py_obj_as_int_object": (_PYOBJ, [_PYOBJ, _I32], False),
    "py_obj_as_int_object_args": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_to_i64": (_I64, [_PYOBJ, _I32_PTR], False),
    "py_int_to_i64_lane": (_I64, [_PYOBJ, _I32_PTR], False),
    "py_int_to_i64_checked": (_I64, [_PYOBJ, _I32_PTR], False),
    "py_int_bit_length": (_I64, [_PYOBJ], False),
    "py_int_bit_count": (_I64, [_PYOBJ], False),
    "py_int_add": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_sub": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_mul": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_floordiv": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_truediv": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_ratio": (_DOUBLE, [_PYOBJ, _PYOBJ], False),
    "py_int_mod": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_pow": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_pow_mod": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_int_isqrt": (_PYOBJ, [_PYOBJ], False),
    "py_obj_min_max": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_tuple_count": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_tuple_index": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_tuple_index_range": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_int_neg": (_PYOBJ, [_PYOBJ], False),
    "py_obj_neg": (_PYOBJ, [_PYOBJ], False),
    "py_obj_pos": (_PYOBJ, [_PYOBJ], False),
    "py_obj_invert": (_PYOBJ, [_PYOBJ], False),
    "py_int_and": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_or": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_xor": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_shl": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_shr": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_cmp": (_I32, [_PYOBJ, _PYOBJ], False),
    "py_int_format_hex": (_PYOBJ, [_PYOBJ, _I64, _I64], False),
    "py_int_format_decimal": (_PYOBJ, [_PYOBJ, _I64, _I64, _I64], False),
    "py_obj_abs": (_PYOBJ, [_PYOBJ], False),
    "py_builtin_bin": (_PYOBJ, [_PYOBJ], False),
    "py_builtin_hex": (_PYOBJ, [_PYOBJ], False),
    "py_builtin_oct": (_PYOBJ, [_PYOBJ], False),
    "py_builtin_callable": (_PYOBJ, [_PYOBJ], False),
    # ---- Float -----------------------------------------------------
    "py_float_from_f64": (_PYOBJ, [_DOUBLE], False),
    "py_float_pow_double": (_DOUBLE, [_DOUBLE, _DOUBLE], False),
    "py_int_from_f64_exact": (_PYOBJ, [_DOUBLE], False),
    "py_float_to_i64_checked": (_I64, [_DOUBLE], False),
    "py_time_sleep": (_PYOBJ, [_PYOBJ], False),
    "py_float_to_f64": (_DOUBLE, [_PYOBJ], False),
    "py_float_to_f64_checked": (_DOUBLE, [_PYOBJ], False),
    "py_float_value_of": (_DOUBLE, [_PYOBJ], False),
    "py_float_is_integer": (_I64, [_PYOBJ], False),
    # float.fromhex(str) -> float; may raise ValueError / OverflowError.
    }


def _runtime_signatures_part_9():
    return {
    "py_float_fromhex": (_PYOBJ, [_PYOBJ], False),
    "py_float_add": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_float_round_ndigits": (_PYOBJ, [_DOUBLE, _I64], False),
    "py_float_format_fixed": (_PYOBJ, [_PYOBJ, _I64], False),
    # math.sqrt's ValueError "<prefix><repr(value)>"; returns NULL.
    "py_raise_value_error_float": (_PYOBJ, [_CSTR, _DOUBLE], False),
    # ---- threading arguments (CPython conversion in the runtime) ----
    "py_threading_lock_acquire_args": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_threading_rlock_acquire_vthread": (_I64, [_PYOBJ], False),
    "py_threading_lock_locked": (_I64, [_PYOBJ], False),
    "py_threading_event_wait_args": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_threading_semaphore_new_args": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_threading_semaphore_acquire_args": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_threading_semaphore_release_args": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_threading_thread_join_args": (_I64, [_PYOBJ, _PYOBJ], False),
    # ---- Complex ---------------------------------------------------
    "py_complex_new": (_PYOBJ, [_DOUBLE, _DOUBLE], False),
    # complex(x) and complex(real, imag); NULL is an omitted argument.
    "py_complex_from_object": (_PYOBJ, [_PYOBJ], False),
    "py_complex_from_parts": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    }


def _runtime_signatures_part_10():
    return {
    "py_complex_real": (_PYOBJ, [_PYOBJ], False),
    "py_complex_imag": (_PYOBJ, [_PYOBJ], False),
    "py_complex_add": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_complex_sub": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_complex_mul": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_complex_div": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    # ``base ** exp`` for complex operands; may raise ZeroDivisionError.
    "py_complex_pow": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_complex_neg": (_PYOBJ, [_PYOBJ], False),
    "py_complex_conjugate": (_PYOBJ, [_PYOBJ], False),
    "py_complex_abs": (_PYOBJ, [_PYOBJ], False),
    # ---- Bytes / bytearray / memoryview ----------------------------
    "py_bytes_new": (_PYOBJ, [_CSTR, _I64], False),
    "py_bytearray_from_obj": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_from_obj": (_PYOBJ, [_PYOBJ], False),
    "py_memoryview_new": (_PYOBJ, [_PYOBJ], False),
    "py_text_codec_id": (_I64, [_PYOBJ], False),
    "py_text_error_id": (_I64, [_PYOBJ], False),
    "py_text_encode_ids": (_PYOBJ, [_PYOBJ, _I64, _I64], False),
    "py_text_decode": (_PYOBJ, [_CSTR, _I64, _I64, _I64], False),
    "py_text_decode_buffer": (_I64, [_CSTR, _I64, _I64, _I64, _I64, _CSTR], False),
    "py_text_decode_buffer_spans": (_I64, [_CSTR, _I64, _I64, _I64, _I64, _CSTR, _CSTR], False),
    "py_bytes_decode": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_decode_utf8_ignore": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_decode_utf8_surrogateescape": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_decode_with_encoding": (
        _PYOBJ,
        [_PYOBJ, _PYOBJ, _PYOBJ],
        False,
    ),
    "py_bytes_hex": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_upper": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_lower": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_strip": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_lstrip": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_rstrip": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_ljust": (_PYOBJ, [_PYOBJ, _I64, _PYOBJ], False),
    "py_bytes_rjust": (_PYOBJ, [_PYOBJ, _I64, _PYOBJ], False),
    "py_bytes_strip_chars": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytes_lstrip_chars": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytes_rstrip_chars": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytes_getitem": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytes_slice": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_bytes_concat": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytes_repeat": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_bytes_maketrans": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytes_translate": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytes_fromhex": (_PYOBJ, [_PYOBJ], False),
    "py_bytes_replace": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_bytes_len": (_I64, [_PYOBJ], False),
    "py_bytes_data_ptr": (_CSTR, [_PYOBJ], False),
    "py_sha256_bytes_digest": (_PYOBJ, [_PYOBJ], False),
    "py_sha256_state_new": (_PYOBJ, [], False),
    "py_sha256_state_update": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_sha256_state_digest": (_PYOBJ, [_PYOBJ], False),
    "py_md5_bytes_digest": (_PYOBJ, [_PYOBJ], False),
    }


def _runtime_signatures_part_11():
    return {
    "py_md5_state_new": (_PYOBJ, [], False),
    "py_md5_state_update": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_md5_state_digest": (_PYOBJ, [_PYOBJ], False),
    "py_hash_blocks": (_PYOBJ, [_I64, _PYOBJ, _PYOBJ, _I64], False),
    "py_hash_hmac_iterations": (_PYOBJ, [_I64, _PYOBJ, _PYOBJ, _PYOBJ, _I64], False),
    "py_hash_scrypt_mix": (_PYOBJ, [_PYOBJ, _I64, _I64], False),
    "py_i64_buffer_new": (_PYOBJ, [_I64], False),
    "py_i64_buffer_set_item": (_I64, [_PYOBJ, _I64, _PYOBJ], False),
    "py_i64_buffer_get_item": (_PYOBJ, [_PYOBJ, _I64], False),
    }


def _runtime_signatures_part_12():
    return {
    "py_i64_buffer_data": (_CSTR, [_PYOBJ], False),
    "py_i64_buffer_layout_version": (_I64, [_PYOBJ], False),
    "py_i64_buffer_version": (_I64, [_PYOBJ], False),
    "py_i64_buffer_dot_scalar": (_PYOBJ, [_PYOBJ, _PYOBJ, _I64], False),
    "py_guarded_loop_counter_add": (_I64, [_I64, _I64], False),
    "py_guarded_loop_counter_get": (_I64, [_I64], False),
    "py_bytes_find": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_bytes_find_from": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_bytes_find_range": (_I64, [_PYOBJ, _PYOBJ, _I64, _I64], False),
    "py_slice_index_i64": (_I64, [_PYOBJ, _I64], False),
    "py_bytes_rfind": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_bytes_count": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_bytes_split": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytes_split_max": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_bytes_partition": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytearray_extend": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytearray_append": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytearray_insert": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_bytearray_pop": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_bytearray_clear": (_VOID, [_PYOBJ], False),
    "py_bytearray_reverse": (_VOID, [_PYOBJ], False),
    "py_bytearray_setitem": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_bytearray_del_slice": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_bytearray_set_slice": (
        _I64,
        [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ],
        False,
    ),
    # ---- Str -------------------------------------------------------
    "py_str_new": (_PYOBJ, [_CSTR, _I64], False),
    "py_str_len": (_I64, [_PYOBJ], False),
    "py_str_byte_len": (_I64, [_PYOBJ], False),
    "py_str_utf8": (_CSTR, [_PYOBJ], False),
    "PyContextVar_New": (_PYOBJ, [_CSTR, _PYOBJ], False),
    "py_str_ord": (_I64, [_PYOBJ], False),
    "py_str_ord_at_i64": (_I64, [_PYOBJ, _I64], False),
    "py_str_byte_at_i64": (_I64, [_PYOBJ, _I64], False),
    "py_str_ascii_encode": (_PYOBJ, [_PYOBJ], False),
    "py_str_latin1_encode": (_PYOBJ, [_PYOBJ], False),
    "py_str_utf8_encode": (_PYOBJ, [_PYOBJ], False),
    "py_str_encode_with_encoding": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_str_byte_slice_i64": (_PYOBJ, [_PYOBJ, _I64, _I64], False),
    "py_str_concat": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_concat_parts": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_str_repeat": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_slice": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_str_index": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_char_at_byte": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_str_codepoint_byte_len": (_I64, [_PYOBJ, _I64], False),
    "py_str_loop_source": (_PYOBJ, [_PYOBJ], False),
    "py_str_loop_next": (_PYOBJ, [_PYOBJ, _PTR], False),
    "py_str_codepoint_at": (_I64, [_PYOBJ, _I64], False),
    "py_str_contains_codepoint": (_I64, [_PYOBJ, _I64], False),
    "py_str_eq": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_str_contains": (_I64, [_PYOBJ, _PYOBJ], False),
    }


def _runtime_signatures_part_13():
    return {
    "py_str_contains_item": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_str_find": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_str_rfind": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_str_find_range": (_I64, [_PYOBJ, _PYOBJ, _I64, _I64], False),
    "py_str_rfind_range": (_I64, [_PYOBJ, _PYOBJ, _I64, _I64], False),
    "py_str_upper": (_PYOBJ, [_PYOBJ], False),
    "py_str_lower": (_PYOBJ, [_PYOBJ], False),
    "py_str_capitalize": (_PYOBJ, [_PYOBJ], False),
    "py_str_swapcase": (_PYOBJ, [_PYOBJ], False),
    "py_str_title": (_PYOBJ, [_PYOBJ], False),
    "py_str_casefold": (_PYOBJ, [_PYOBJ], False),
    "py_textwrap_dedent": (_PYOBJ, [_PYOBJ], False),
    "py_str_strip": (_PYOBJ, [_PYOBJ], False),
    "py_str_split": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_partition": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_rpartition": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_translate": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_maketrans": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    }


def _runtime_signatures_part_14():
    return {
    "py_str_maketrans1": (_PYOBJ, [_PYOBJ], False),
    "py_str_maketrans3": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_str_removeprefix": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_removesuffix": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_rjust": (_PYOBJ, [_PYOBJ, _I64, _PYOBJ], False),
    "py_str_ljust": (_PYOBJ, [_PYOBJ, _I64, _PYOBJ], False),
    "py_str_center": (_PYOBJ, [_PYOBJ, _I64, _PYOBJ], False),
    "py_str_zfill": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_str_expandtabs": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_str_rsplit_maxsplit": (_PYOBJ, [_PYOBJ, _PYOBJ, _I64], False),
    "py_str_split_maxsplit": (_PYOBJ, [_PYOBJ, _PYOBJ, _I64], False),
    "py_str_splitlines": (_PYOBJ, [_PYOBJ], False),
    "py_str_splitlines_keepends": (_PYOBJ, [_PYOBJ, _I32], False),
    "py_str_lstrip": (_PYOBJ, [_PYOBJ], False),
    "py_str_rstrip": (_PYOBJ, [_PYOBJ], False),
    "py_str_strip_chars": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_lstrip_chars": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_rstrip_chars": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_count": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_str_count_range": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_str_isdigit": (_I64, [_PYOBJ], False),
    "py_str_isalpha": (_I64, [_PYOBJ], False),
    "py_str_isspace": (_I64, [_PYOBJ], False),
    "py_str_isalnum": (_I64, [_PYOBJ], False),
    "py_str_isupper": (_I64, [_PYOBJ], False),
    "py_str_islower": (_I64, [_PYOBJ], False),
    "py_str_isascii": (_I64, [_PYOBJ], False),
    "py_str_isidentifier": (_I64, [_PYOBJ], False),
    "py_str_isprintable": (_I64, [_PYOBJ], False),
    "py_str_isnumeric": (_I64, [_PYOBJ], False),
    "py_str_isdecimal": (_I64, [_PYOBJ], False),
    "py_str_istitle": (_I64, [_PYOBJ], False),
    "py_str_index_of": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_str_rindex_of": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_str_index_of_range": (_I64, [_PYOBJ, _PYOBJ, _I64, _I64], False),
    "py_str_rindex_of_range": (_I64, [_PYOBJ, _PYOBJ, _I64, _I64], False),
    "py_str_join": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_replace": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_str_replace_count": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _I64], False),
    "py_str_startswith": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_str_endswith": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_str_tailmatch_range": (_I64, [_PYOBJ, _PYOBJ, _I64, _I64, _I64], False),
    }


def _runtime_signatures_part_15():
    return {
    "py_dict_take": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_append_local": (_I64, [_PYOBJ, _PYOBJ, _I64], False),
    "py_chr_from_i64": (_PYOBJ, [_I64], False),
    "py_copy_copy": (_PYOBJ, [_PYOBJ], False),
    "py_copy_deepcopy": (_PYOBJ, [_PYOBJ], False),
    "py_copy_deepcopy_memo": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_os_urandom": (_PYOBJ, [_PYOBJ], False),
    # ---- List ------------------------------------------------------
    "py_list_new": (_PYOBJ, [_I64], False),
    "py_list_append": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_list_append_from_slots": (_VOID, [_PTR, _PTR, _I64], False),
    "py_list_get": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_list_getitem": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_list_loop_source": (_PYOBJ, [_PYOBJ], False),
    "py_list_loop_item": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_list_loop_i64": (_I64, [_PYOBJ, _I64, _PTR], False),
    "py_list_items_source": (_PYOBJ, [_PYOBJ], False),
    "py_dict_loop_source": (_PYOBJ, [_PYOBJ], False),
    "py_dict_loop_keys": (_PYOBJ, [_PYOBJ], False),
    "py_list_get_i64": (_I64, [_PYOBJ, _I64], False),
    "py_list_get_i64_nonnegative": (_I64, [_PYOBJ, _I64], False),
    "py_list_set": (_VOID, [_PYOBJ, _I64, _PYOBJ], False),
    "py_list_set_from_owned_root": (_VOID, [_PYOBJ, _I64, _PTR, _PTR], False),
    "py_list_get_for_frame": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_list_setitem": (_I64, [_PYOBJ, _I64, _PYOBJ], False),
    "py_list_len": (_I64, [_PYOBJ], False),
    "py_list_slice": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_list_set_slice": (
        _I64,
        [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ],
        False,
    ),
    "py_list_del_slice": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_list_concat": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_list_copy": (_PYOBJ, [_PYOBJ], False),
    "py_list_repeat": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_list_extend": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_list_extend_items": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_list_insert": (_VOID, [_PYOBJ, _I64, _PYOBJ], False),
    "py_list_pop": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_list_remove": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_list_clear": (_VOID, [_PYOBJ], False),
    "py_obj_clear": (_VOID, [_PYOBJ], False),
    "py_list_contains": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_list_contains_member": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_list_index": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_list_index_range": (_I64, [_PYOBJ, _PYOBJ, _I64, _I64], False),
    "py_list_count": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_list_reverse": (_VOID, [_PYOBJ], False),
    # ---- Dict ------------------------------------------------------
    "py_dict_new": (_PYOBJ, [], False),
    "py_dict_new_presized": (_PYOBJ, [_I64], False),
    "py_dict_set": (_VOID, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    # Constant module-level table: a static [k0, v0, k1, v1, ...] array
    # and one call, in place of one py_dict_set per pair wrapped in the
    # rooted-temporary protocol (measured 18 emitted calls per entry).
    "py_dict_from_static_pairs": (_PYOBJ, [_CSTR, _I64], False),
    "py_tuple_from_static_items": (_PYOBJ, [_CSTR, _I64], False),
    }


def _runtime_signatures_part_16():
    return {
    "py_dict_pop": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_dict_popitem": (_PYOBJ, [_PYOBJ], False),
    "py_dict_contains": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_dict_del": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_dict_clear": (_VOID, [_PYOBJ], False),
    "py_dict_len": (_I64, [_PYOBJ], False),
    "py_dict_entries_used": (_I64, [_PYOBJ], False),
    "py_dict_watch_check": (_I64, [_PYOBJ, _I64], False),
    "py_dict_entry_key_at": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_dict_entry_value_at": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_dict_view_new": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_dict_walk": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_dict_keys": (_PYOBJ, [_PYOBJ], False),
    "py_dict_values": (_PYOBJ, [_PYOBJ], False),
    "py_dict_items": (_PYOBJ, [_PYOBJ], False),
    "py_dict_update": (_VOID, [_PYOBJ, _PYOBJ], False),
    # ---- Tuple -----------------------------------------------------
    "py_tuple_new": (_PYOBJ, [_I64], False),
    "py_tuple_from_list": (_PYOBJ, [_PYOBJ], False),
    "py_tuple_from_object": (_PYOBJ, [_PYOBJ], False),
    "py_tuple_from_splat": (_PYOBJ, [_PYOBJ], False),
    "py_tuple_loop_source": (_PYOBJ, [_PYOBJ], False),
    "py_tuple_set_item": (_VOID, [_PYOBJ, _I64, _PYOBJ], False),
    "py_tuple_get": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_tuple_get_known": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_tuple_getitem": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_tuple_len": (_I64, [_PYOBJ], False),
    "py_tuple_concat": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_tuple_repeat": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_tuple_slice": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    # ---- Descriptor wrappers --------------------------------------
    "py_property_new": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_property_keep_doc": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_classmethod_new": (_PYOBJ, [_PYOBJ], False),
    "py_staticmethod_new": (_PYOBJ, [_PYOBJ], False),
    "py_slice_new": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_slice_type": (_PYOBJ, [], False),
    # ---- Set -------------------------------------------------------
    "py_set_new": (_PYOBJ, [], False),
    "py_set_from_iterable": (_PYOBJ, [_PYOBJ], False),
    "py_set_is_frozen": (_I64, [_PYOBJ], False),
    "py_frozenset_new": (_PYOBJ, [], False),
    "py_frozenset_from_iterable": (_PYOBJ, [_PYOBJ], False),
    "py_set_union": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_set_add": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_set_update": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_set_call_method_slots": (_I64, [_PTR, _I64, _PTR, _PTR, _PTR], False),
    "py_set_intersection": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_set_difference": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_set_symmetric_difference": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_set_intersection_update": (_VOID, [_PYOBJ, _PYOBJ], False),
    }


def _runtime_signatures_part_17():
    return {
    "py_unpack_into_roots": (_I64, [_PYOBJ, _PTR, _I64, _I64], False),
    "py_unpack_any_into_roots": (_I64, [_PYOBJ, _PTR, _I64], False),
    "py_set_from_static_items": (_PYOBJ, [_CSTR, _I64], False),
    "py_static_set_contains": (_I64, [_CSTR, _I64, _PYOBJ], False),
    "pcc_process_alone": (_VOID, [], False),
    "pcc_process_foreign": (_VOID, [], False),
    "py_set_difference_update": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_set_symmetric_difference_update": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_set_issubset": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_set_issuperset": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_set_isdisjoint": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_set_pop": (_PYOBJ, [_PYOBJ], False),
    "py_set_clear": (_VOID, [_PYOBJ], False),
    "py_set_contains": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_set_remove": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_set_remove_key": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_set_len": (_I64, [_PYOBJ], False),
    # ---- Generic object ops ---------------------------------------
    "py_obj_call": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_call_default": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_call_default_sync": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_call_sync": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    # for k, v in x.items(): the dict whose entries the loop walks, or NULL.
    "py_dict_items_loop_source": (_PYOBJ, [_PYOBJ], False),
    # iter(x) for ``a, b = x``: a non-iterable type raises CPython's
    # "cannot unpack non-iterable int object".
    "py_obj_unpack_iter": (_PYOBJ, [_PYOBJ], False),
    # a, *b, c = x: [leading..., list of the middle, trailing...] (UNPACK_EX).
    "py_obj_unpack_ex": (_PYOBJ, [_PYOBJ, _I64, _I64], False),
    "py_obj_call_context_is_deferred": (_I64, [], False),
    "py_obj_call_deferred": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_call_method_deferred": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_call_forward": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_func_call_bound_forward": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_call_method1": (_PYOBJ, [_PYOBJ, _CSTR, _PYOBJ], False),
    # a <op> b on user-class operands: a.__op__(b), then b.__rop__(a) on
    # absence or NotImplemented, else TypeError(message).
    }


def _runtime_signatures_part_18():
    return {
    "py_user_binop_dispatch": (
        _PYOBJ,
        [_PYOBJ, _PYOBJ, _CSTR, _CSTR, _CSTR],
        False,
    ),
    # self.foo(a, b) where a subclass overrides foo: the receiver class is
    # the only dynamic part, so the caller hands over a complete argument
    # tuple (receiver at index 0) and this resolves and calls in one step,
    # instead of getattr + bound method + a second tuple + py_obj_call.
    "py_instance_method_call_direct": (_PYOBJ, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_obj_add": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_sub": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_mul": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    # Registered owning operands; distinct empty output receives NEW on success.
    "py_obj_mul_slots": (_I64, [_PTR, _PTR, _PTR], False),
    "py_obj_and": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_or": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_xor": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_lshift": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_rshift": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_truediv": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_mod": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_str_mod": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_weakref_new": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_weakref_call": (_PYOBJ, [_PYOBJ], False),
    "py_weakref_invalidate": (_VOID, [_PYOBJ], False),
    "py_obj_getattr": (_PYOBJ, [_PYOBJ, _CSTR], False),
    "py_obj_getattr_at": (_PYOBJ, [_PYOBJ, _CSTR, _PTR], False),
    "py_obj_getattr_with_default": (_PYOBJ, [_PYOBJ, _PYOBJ, _CSTR], False),
    "py_obj_load_method": (_PYOBJ, [_PYOBJ, _CSTR, _CSTR_PTR], False),
    "py_obj_load_method_at": (_PYOBJ, [_PYOBJ, _CSTR, _CSTR_PTR, _PTR], False),
    "py_obj_load_method_snapshot": (_PYOBJ, [_PYOBJ, _CSTR, _CSTR_PTR, _CSTR], False),
    "py_obj_call_method_snapshot": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_call_method": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_call_loaded_method": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _I64], False),
    "py_obj_call_method_kwargs": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_getattr_default": (_PYOBJ, [_PYOBJ, _CSTR], False),
    "py_obj_getattr_maybe": (_PYOBJ, [_PYOBJ, _CSTR], False),
    "py_obj_vars": (_PYOBJ, [_PYOBJ], False),
    "py_obj_dir_slots": (_I64, [_PTR, _PTR], False),
    "py_obj_setattr": (_I64, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_obj_setattr_at": (_I64, [_PYOBJ, _CSTR, _PYOBJ, _PTR], False),
    "py_obj_get_declared_field": (_PYOBJ, [_PYOBJ, _CSTR], False),
    "py_obj_set_declared_field": (_I64, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_obj_generic_set_declared_field": (_I64, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_obj_delattr": (_I64, [_PYOBJ, _CSTR], False),
    "py_obj_getitem": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_getitem_i64": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_obj_subscript": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_subscript_i64": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_obj_slice": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_set_slice": (
        _I64,
        [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ],
        False,
    ),
    "py_obj_del_slice": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_setitem": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_setitem_i64": (_I64, [_PYOBJ, _I64, _PYOBJ], False),
    }


def _runtime_signatures_part_19():
    return {
    "py_obj_delitem": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_assign_subscript": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_len": (_I64, [_PYOBJ], False),
    "py_obj_contains": (_I64, [_PYOBJ, _PYOBJ], False),
    # ``literal in parameter``: the container's borrowed slot, a permanent needle.
    "py_obj_contains_borrowed": (_I64, [_PTR, _PYOBJ], False),
    "py_obj_sorted": (_PYOBJ, [_PYOBJ], False),
    "py_obj_sorted_slots": (_I64, [_PTR, _PTR, _PTR, _I64, _PTR], False),
    "py_obj_sorted_reverse_slots": (_I64, [_PTR, _PTR, _PTR, _PTR, _PTR], False),
    # In-place list.sort with a key callable over leased slots; 0 or -1.
    "py_list_sort_keyed": (_I64, [_PYOBJ, _PYOBJ, _I64], False),
    "py_list_sort_by_keys": (_I64, [_PYOBJ, _PYOBJ, _I64], False),
    "py_obj_index_i64": (_I64, [_PYOBJ], False),
    "py_obj_index": (_PYOBJ, [_PYOBJ], False),
    "py_obj_index_slots": (_I64, [_PTR, _PTR], False),
    "py_obj_index_i64_slots": (_I64, [_PTR], False),
    "py_index_i64_checked_slots": (_I64, [_PTR], False),
    "py_index_i64_saturated_slots": (_I64, [_PTR], False),
    }


def _runtime_signatures_part_20():
    return {
    "py_recursion_enter": (_I64, [_PTR, _PTR], False),
    "py_recursion_leave": (_VOID, [_PTR, _I64], False),
    "py_frame_push": (_VOID, [_PTR, _PTR], False),
    "py_frame_pop": (_VOID, [_PTR], False),
    "py_sys_getframe": (_PYOBJ, [_I64], False),
    "py_sys_getrecursionlimit": (_I64, [], False),
    "py_exc_handled_current": (_PYOBJ, [], False),
    "py_sys_exc_info": (_PYOBJ, [], False),
    "py_recursion_depth": (_I64, [], False),
    "py_sys_setrecursionlimit": (_I64, [_I64], False),
    "py_index_i64_checked": (_I64, [_PYOBJ], False),
    "py_chr_codepoint": (_I64, [_PYOBJ], False),
    "py_obj_repr": (_PYOBJ, [_PYOBJ], False),
    "py_obj_ascii": (_PYOBJ, [_PYOBJ], False),
    "py_obj_str": (_PYOBJ, [_PYOBJ], False),
    "py_obj_isinstance": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_isinstance_any": (_I64, [_PYOBJ, _PTR, _I64], False),
    "py_obj_issubclass": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_is_slice": (_I64, [_PYOBJ], False),
    "py_obj_iter": (_PYOBJ, [_PYOBJ], False),
    "py_obj_private_for_begin": (_PYOBJ, [_PYOBJ, _PTR], False),
    "py_obj_private_for_next": (_PYOBJ, [_PTR, _PTR], False),
    "py_obj_private_for_unpack": (_I64, [_PTR, _PTR, _PTR, _I64, _I64], False),
    "py_obj_next": (_PYOBJ, [_PYOBJ], False),
    "py_obj_iter_next": (_PYOBJ, [_PYOBJ], False),
    "py_range_iter_next": (_PYOBJ, [_PYOBJ], False),
    "py_obj_next_step": (_PYOBJ, [_PYOBJ, _I64, _PTR], False),
    "py_iter_callable_new": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_user_str_dispatch": (_PYOBJ, [_PYOBJ], False),
    "py_user_repr_dispatch": (_PYOBJ, [_PYOBJ], False),
    "py_user_hash_dispatch": (_I64, [_PYOBJ, _PTR], False),
    "py_user_iter_dispatch": (_PYOBJ, [_PYOBJ], False),
    "py_user_next_dispatch": (_PYOBJ, [_PYOBJ], False),
    "py_user_matmul_dispatch": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_call_merge_posargs": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_call_merge_kwargs": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_zip_star": (_PYOBJ, [_PYOBJ], False),
    "py_obj_call_splat": (
        _PYOBJ,
        [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ],
        False,
    ),
    "py_module_attrs_dict": (_PYOBJ, [_CSTR, _I64], False),
    "py_sys_modules": (_PYOBJ, [], False),
    "py_sys_modules_find": (_PYOBJ, [_CSTR], False),
    "py_module_attr_set": (_I64, [_CSTR, _CSTR, _PYOBJ], False),
    "py_module_attr_get": (_PYOBJ, [_CSTR, _CSTR], False),
    "py_module_attr_get_site_indexed": (_PYOBJ, [_PTR, _CSTR, _CSTR], False),
    "py_module_import_star": (_I64, [_CSTR, _PYOBJ], False),
    "py_compiled_module_register_init": (_I64, [_CSTR, _PTR], False),
    "py_compiled_module_register_component": (_I64, [_CSTR, _PTR], False),
    "py_compiled_module_runs_again": (_I64, [_CSTR], False),
    "py_compiled_module_note_file": (_VOID, [_CSTR, _CSTR], False),
    }


def _runtime_signatures_part_21():
    return {
    "py_main_module_publish": (_I64, [_CSTR], False),
    "py_main_module": (_PYOBJ, [], False),
    "py_main_module_register": (_VOID, [_CSTR, _CSTR, _PTR], False),
    "py_main_module_start": (_I64, [], False),
    "py_main_module_name": (_PYOBJ, [], False),
    "py_main_module_package": (_PYOBJ, [], False),
    "py_main_module_describe": (_VOID, [_CSTR], False),
    "py_main_module_relative_import": (_I64, [_I64], False),
    "py_compiled_module_import_by_name": (_PYOBJ, [_CSTR], False),
    "py_linked_module_import": (_PYOBJ, [_CSTR], False),
    "py_import_from_error": (_VOID, [_PYOBJ, _CSTR, _CSTR], False),
    # ModuleNotFoundError for a module, whose parent may be no package.
    "py_raise_module_not_found": (_VOID, [_CSTR, _CSTR], False),
    "py_import_error_name": (_VOID, [_CSTR], False),
    "py_builtin_import": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_builtin_import_call": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    # Import statements: a replaced builtins.__import__, a module that only the
    # running program finds, and what a from-import binds.
    "py_import_replaced": (_PYOBJ, [_CSTR, _CSTR, _CSTR, _I64], False),
    "py_import_unlinked": (_PYOBJ, [_CSTR, _CSTR, _CSTR, _CSTR, _I64, _I64], False),
    "py_import_member": (_PYOBJ, [_PYOBJ, _CSTR], False),
    # The same for a module that is how pcc compiles something: no import in
    # CPython, and none that a replaced __import__ sees.
    "PyImport_ImportModule": (_PYOBJ, [_CSTR], False),
    # A module's own __spec__ or __loader__, which the import system gives it.
    "py_module_import_attribute": (_PYOBJ, [_CSTR, _CSTR], False),
    "py_module_attr_value_or_default": (_PYOBJ, [_CSTR_PTR, _PYOBJ], False),
    "py_module_attr_del": (_I64, [_CSTR, _CSTR], False),
    "py_module_attr_len": (_I64, [_CSTR], False),
    "py_native_extension_import": (_PYOBJ, [_CSTR, _CSTR], False),
    "py_native_extension_import_by_name": (_PYOBJ, [_CSTR], False),
    # ---- Native function objects -----------------------------------
    "py_func_new": (_PYOBJ, [_PTR, _PYOBJ], False),
    "py_func_slot_has_native_entry": (_I64, [_PTR, _PTR], False),
    "py_obj_method_has_native_entry": (_I64, [_PYOBJ, _CSTR, _PTR], False),
    "py_obj_method_has_native_entry_at": (_I64, [_PYOBJ, _CSTR, _PTR, _PTR], False),
    "py_obj_property_has_native_getter": (_I64, [_PYOBJ, _CSTR, _PTR], False),
    "py_func_new_named": (_PYOBJ, [_PTR, _PYOBJ, _CSTR], False),
    "py_func_new_signature_slots": (_I64, [_PTR, _PTR, _PTR, _CSTR, _PTR], False),
    "py_func_init_metadata_slots": (_I64, [_PTR, _CSTR], False),
    "py_func_new_static_def": (
        _I64, [_PTR, _CSTR, _CSTR, _CSTR, _PYOBJ, _I64, _PTR, _PTR], False,
    ),
    "py_func_set_vector_entry": (_VOID, [_PYOBJ, _PTR], False),
    "py_func_vector_tuple_entry": (_PYOBJ, [_PTR, _PYOBJ, _PYOBJ, _I64], False),
    "py_builtin_function_value": (_PYOBJ, [_PTR, _CSTR], False),
    "py_builtin_abs_entry": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_func_new_bound": (_PYOBJ, [_PTR, _PYOBJ, _CSTR, _PYOBJ], False),
    "py_func_call": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_func_call_kwargs": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_functools_update_wrapper": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    # ---- Native generator objects ----------------------------------
    "py_gen_frame_new": (_PYOBJ, [_I64], False),
    "py_gen_inline_frame_new": (_PYOBJ, [_I64], False),
    "py_gen_inline_frame_new_sized": (_PYOBJ, [_I64, _I64], False),
    "py_gen_from_inline_frame": (_PYOBJ, [_PTR, _PYOBJ], False),
    "py_gen_frame_len": (_I64, [_PYOBJ], False),
    }


def _runtime_signatures_part_22():
    return {
    "py_gen_frame_get": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_gen_frame_set": (_VOID, [_PYOBJ, _I64, _PYOBJ], False),
    "py_gen_frame_save": (_I64, [_PYOBJ, _PTR, _I64], False),
    "py_gen_new": (_PYOBJ, [_PTR, _PYOBJ], False),
    "py_gen_completed": (_PYOBJ, [_PYOBJ], False),
    "py_gen_take_completed": (_PYOBJ, [_PYOBJ], False),
    "py_gen_run_may_park_sync": (_PYOBJ, [_PYOBJ], False),
    "py_gen_set_may_park": (_VOID, [_PYOBJ], False),
    "py_gen_set_code": (_VOID, [_PYOBJ, _PTR], False),
    "py_gen_is_may_park": (_I64, [_PYOBJ], False),
    "py_gen_is_continuation": (_I64, [_PYOBJ], False),
    "py_gen_next": (_PYOBJ, [_PYOBJ], False),
    "py_gen_send": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_gen_throw": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_gen_close": (_PYOBJ, [_PYOBJ], False),
    "py_gen_close_preserving_exception": (_I64, [_PYOBJ], False),
    "py_gen_unwind_child": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_gen_take_send": (_PYOBJ, [_PYOBJ], False),
    "py_coroutine_has_throw_arguments": (_I64, [_PYOBJ], False),
    "py_coroutine_take_throw_arguments": (_PYOBJ, [_PYOBJ], False),
    "py_await_throw_arguments": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_gen_state": (_I64, [_PYOBJ], False),
    "py_gen_set_state": (_VOID, [_PYOBJ, _I64], False),
    "py_gen_set_done": (_VOID, [_PYOBJ], False),
    "py_gen_convert_stop": (_VOID, [_I64], False),
    "py_gen_is_done": (_I64, [_PYOBJ], False),
    "py_gen_finish": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    # ---- Native coroutine shell objects ----------------------------
    "py_coroutine_bound_method": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_coroutine_new": (_PYOBJ, [_CSTR], False),
    "py_coroutine_new_native": (_PYOBJ, [_CSTR, _PTR, _PYOBJ, _PYOBJ], False),
    "py_coroutine_new_resumable": (_PYOBJ, [_CSTR, _PTR, _PYOBJ, _PYOBJ], False),
    "py_coroutine_send": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_await_iterator": (_PYOBJ, [_PYOBJ], False),
    "py_await_step": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_await_step_direct": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PTR], False),
    "py_yield_from_step": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PTR], False),
    "py_coroutine_run": (_PYOBJ, [_PYOBJ], False),
    "py_coroutine_close": (_PYOBJ, [_PYOBJ], False),
    "py_coroutine_class": (_PYOBJ, [], False),
    "py_coroutine_is_done": (_I64, [_PYOBJ], False),
    "py_coroutine_get_result": (_PYOBJ, [_PYOBJ], False),
    "py_await": (_PYOBJ, [_PYOBJ], False),
    "py_obj_async_iter": (_PYOBJ, [_PYOBJ], False),
    "py_obj_async_next": (_PYOBJ, [_PYOBJ], False),
    "py_builtin_anext": (_PYOBJ, [_PYOBJ], False),
    "py_asyncio_sleep": (_PYOBJ, [_PYOBJ], False),
    }


def _runtime_signatures_part_23():
    return {
    "py_continuation_class": (_PYOBJ, [], False),
    "py_continuation_new": (_PYOBJ, [_PTR, _PTR, _PTR], False),
    "py_continuation_new_typed": (_PYOBJ, [_PTR, _PTR, _PTR], False),
    "py_continuation_mount": (_I64, [_PYOBJ, _PTR], False),
    "py_continuation_unmount": (_I64, [_PYOBJ, _PTR, _PTR], False),
    "py_continuation_is_mounted": (_I64, [_PYOBJ], False),
    "py_continuation_resume_pc": (_PTR, [_PYOBJ], False),
    "py_continuation_resume_abi": (_I64, [_PYOBJ], False),
    "py_continuation_slot_count": (_I64, [_PYOBJ], False),
    "py_continuation_get_slot": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_continuation_set_slot": (_I64, [_PYOBJ, _I64, _PYOBJ], False),
    "py_virtual_thread_current": (_PYOBJ, [], False),
    "py_gen_frame_take": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_gen_frame_move": (_VOID, [_PYOBJ, _I64, _PYOBJ, _I64], False),
    "py_gen_frame_take_group": (_I64, [_PYOBJ, _I64, _I64, _PYOBJ], False),
    "py_gen_frame_clear_group": (_I64, [_PYOBJ, _I64, _I64], False),
    "py_gen_frame_empty_from": (_VOID, [_PYOBJ, _I64], False),
    # py_gen_next whose driver consumes the return: (generator, i64 *returned).
    "py_gen_next_direct": (_PYOBJ, [_PYOBJ, _PTR], False),
    "py_virtual_thread_resume_generator": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_virtual_thread_new": (_PYOBJ, [_PYOBJ], False),
    "py_virtual_thread_start": (_I64, [_PYOBJ], False),
    "py_virtual_thread_park": (_I64, [_PYOBJ], False),
    "py_virtual_thread_wait_on_fd": (_I64, [_PYOBJ, _I64, _I64, _I64], False),
    }


def _runtime_signatures_part_24():
    return {
    "py_virtual_thread_unpark": (_I64, [_PYOBJ], False),
    "py_virtual_thread_sleep": (_I64, [_PYOBJ, _I64], False),
    "py_virtual_thread_cancel": (_I64, [_PYOBJ], False),
    "py_virtual_thread_cancel_requested": (_I64, [_PYOBJ], False),
    "py_virtual_thread_cancel_complete": (_I64, [_PYOBJ], False),
    "py_virtual_thread_cancel_timer": (_I64, [_PYOBJ], False),
    "py_virtual_thread_poll_timers": (_I64, [], False),
    "py_virtual_thread_timer_count": (_I64, [], False),
    "py_virtual_thread_block_on_fd": (_I64, [_PYOBJ, _I64, _I64, _I64], False),
    "py_virtual_thread_poll_io": (_I64, [_I64], False),
    "py_virtual_thread_io_wait_count": (_I64, [], False),
    "py_virtual_thread_io_wait_active": (_I64, [], False),
    "py_virtual_thread_io_resource_register": (_I64, [_I64], False),
    "py_virtual_thread_io_resource_generation": (_I64, [_I64], False),
    "py_virtual_thread_io_resource_operation_begin": (
        _I64,
        [_I64, _I64],
        False,
    ),
    "py_virtual_thread_io_resource_operation_end": (_VOID, [], False),
    "py_virtual_thread_io_resource_close_begin": (_I64, [_I64], False),
    "py_virtual_thread_block_on_fd_generation": (
        _I64,
        [_PYOBJ, _I64, _I64, _I64, _I64],
        False,
    ),
    "py_virtual_thread_tcp_listen": (_I64, [_PYOBJ, _PYOBJ, _I64], False),
    "py_virtual_thread_tcp_accept_observe": (
        _I64,
        [_I64, _I64, _PTR],
        False,
    ),
    "py_virtual_thread_tcp_register_accepted": (_I64, [_I64], False),
    "py_virtual_thread_tcp_connect_start": (
        _I64,
        [_PYOBJ, _PYOBJ, _PTR],
        False,
    ),
    "py_virtual_thread_tcp_connect_observe": (_I64, [_I64, _I64], False),
    "py_virtual_thread_tcp_recv_observe": (
        _PYOBJ,
        [_I64, _I64, _I64, _PTR],
        False,
    ),
    "py_virtual_thread_tcp_send_observe": (
        _I64,
        [_I64, _I64, _PYOBJ, _I64, _PTR],
        False,
    ),
    "py_virtual_thread_tcp_close": (_I64, [_I64], False),
    "py_virtual_thread_tcp_close_quiet": (_I64, [_I64], False),
    "py_virtual_thread_tcp_deadline": (_I64, [_I64], False),
    "py_virtual_thread_tcp_remaining": (_I64, [_I64], False),
    "py_virtual_thread_tcp_raise_timeout": (_I64, [], False),
    "py_virtual_thread_io_backend": (_I64, [], False),
    "py_virtual_thread_pin_enter": (_I64, [_PYOBJ, _CSTR], False),
    "py_virtual_thread_pin_leave": (_I64, [_PYOBJ], False),
    "py_virtual_thread_pin_count": (_I64, [_PYOBJ], False),
    "py_virtual_thread_pinned_count": (_I64, [], False),
    "py_virtual_thread_pin_event_count": (_I64, [], False),
    "py_virtual_thread_poll_ready": (_PYOBJ, [], False),
    "py_virtual_thread_ready_count": (_I64, [], False),
    "py_virtual_thread_node_pool_stat": (_I64, [_I64, _I64], False),
    "py_virtual_thread_effect_reset": (_I64, [], False),
    "py_virtual_thread_effect_count": (_I64, [], False),
    "py_virtual_thread_effect_dropped": (_I64, [], False),
    "py_virtual_thread_effect_kind_at": (_I64, [_I64], False),
    "py_virtual_thread_effect_detail_at": (_I64, [_I64], False),
    "py_virtual_thread_effect_root_delta_at": (_I64, [_I64], False),
    "py_virtual_thread_effect_state_at": (_I64, [_I64], False),
    "py_virtual_thread_carrier_count": (_I64, [], False),
    "py_virtual_thread_carrier_steal_count": (_I64, [], False),
    "py_virtual_thread_run_once": (_I64, [], False),
    "py_virtual_thread_run_until_idle": (_I64, [_I64], False),
    }


def _runtime_signatures_part_25():
    return {
    "py_virtual_thread_run_carrier_pool": (_I64, [_I64, _I64], False),
    "py_virtual_thread_carrier_pool_start": (_I64, [_I64], False),
    "py_virtual_thread_carrier_pool_stop": (_I64, [], False),
    "py_virtual_thread_state": (_I64, [_PYOBJ], False),
    "py_virtual_thread_complete": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_virtual_thread_fail": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_virtual_thread_join_ready": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_virtual_thread_join": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_virtual_thread_join_result": (_PYOBJ, [_PYOBJ], False),
    "py_virtual_thread_channel_mpsc": (_PYOBJ, [_I64], False),
    "py_virtual_thread_channel_oneshot": (_PYOBJ, [], False),
    "py_virtual_thread_channel_sender_clone": (_PYOBJ, [_PYOBJ], False),
    "py_virtual_thread_channel_send_begin": (
        _I64,
        [_PYOBJ, _PYOBJ, _PYOBJ],
        False,
    ),
    "py_virtual_thread_channel_send_result": (_I64, [_PYOBJ], False),
    "py_virtual_thread_channel_recv_begin": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_virtual_thread_channel_recv_result": (_PYOBJ, [_PYOBJ], False),
    "py_virtual_thread_channel_close_sender": (_I64, [_PYOBJ], False),
    "py_virtual_thread_channel_close_receiver": (_I64, [_PYOBJ], False),
    "py_virtual_thread_channel_select2_begin": (
        _I64,
        [_PYOBJ, _PYOBJ, _PYOBJ],
        False,
    ),
    "py_virtual_thread_channel_select2_result": (_PYOBJ, [_PYOBJ], False),
    "py_virtual_thread_result": (_PYOBJ, [_PYOBJ], False),
    "py_virtual_thread_exception": (_PYOBJ, [_PYOBJ], False),
    "py_virtual_thread_outcome": (_I64, [_PYOBJ], False),
    "py_task_new": (_PYOBJ, [_PYOBJ], False),
    "py_task_step": (_PYOBJ, [_PYOBJ], False),
    "py_task_is_done": (_I64, [_PYOBJ], False),
    "py_task_set_result": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_task_set_waiter": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_task_get_coro": (_PYOBJ, [_PYOBJ], False),
    "py_task_get_result": (_PYOBJ, [_PYOBJ], False),
    "py_task_get_waiter": (_PYOBJ, [_PYOBJ], False),
    "py_context_check": (_I64, [_PYOBJ], False),
    "py_context_enter": (_PYOBJ, [_PYOBJ], False),
    "py_context_exit": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_format": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    # ---- File I/O --------------------------------------------------
    "py_file_open": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_file_open_parameters": (_PYOBJ, [_PYOBJ], False),
    "py_file_open_options": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_file_read_all": (_PYOBJ, [_PYOBJ], False),
    "py_file_read": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_file_write": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_file_close": (_VOID, [_PYOBJ], False),
    "py_file_readline": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_file_seek": (_PYOBJ, [_PYOBJ, _I64, _I64], False),
    "py_file_tell": (_PYOBJ, [_PYOBJ], False),
    "py_file_flush": (_PYOBJ, [_PYOBJ], False),
    "py_file_fileno": (_PYOBJ, [_PYOBJ], False),
    "py_fileinput_new": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_fileinput_readline": (_PYOBJ, [_PYOBJ], False),
    "py_fileinput_filename": (_PYOBJ, [_PYOBJ], False),
    }


def _runtime_signatures_part_26():
    return {
    "py_fileinput_lineno": (_PYOBJ, [_PYOBJ], False),
    "py_fileinput_filelineno": (_PYOBJ, [_PYOBJ], False),
    "py_fileinput_isfirstline": (_PYOBJ, [_PYOBJ], False),
    "py_fileinput_close": (_PYOBJ, [_PYOBJ], False),
    # ---- Printing --------------------------------------------------
    }


def _runtime_signatures_part_27():
    return {
    "py_print": (_VOID, [_PYOBJ], False),
    "py_print_many": (_VOID, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_sys_stdout_write": (_PYOBJ, [_PYOBJ], False),
    "py_sys_stderr_write": (_PYOBJ, [_PYOBJ], False),
    "py_sys_stdout_flush": (_PYOBJ, [], False),
    "py_sys_stderr_flush": (_PYOBJ, [], False),
    # ---- Process startup -------------------------------------------
    "py_set_program_args": (_VOID, [_I32, _CSTR_PTR], False),
    "py_program_argc": (_I64, [], False),
    "py_program_argv": (_CSTR, [_I64], False),
    "py_program_executable": (_CSTR, [], False),
    "py_program_mode": (_I32, [], False),
    "py_process_exit": (_VOID, [_I64], False),
    "py_sys_executable_str": (_PYOBJ, [], False),
    "py_sys_prefix_str": (_PYOBJ, [_I64], False),
    "py_os_getpid": (_PYOBJ, [], False),
    "py_msvcrt_locking": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_os_kill": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_os_listdir": (_PYOBJ, [_PYOBJ], False),
    "py_shlex_split": (_PYOBJ, [_PYOBJ], False),
    "py_file_fdopen_function": (_PYOBJ, [], False),
    "py_file_fdopen_options": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _I64, _I64], False),
    "py_file_close_checked": (_VOID, [_PYOBJ], False),
    "py_file_fspath": (_PYOBJ, [_PYOBJ], False),
    "py_os_open_function": (_PYOBJ, [], False),
    "py_os_close_function": (_PYOBJ, [], False),
    "py_os_pwrite_function": (_PYOBJ, [], False),
    "py_os_ftruncate_function": (_PYOBJ, [], False),
    "py_os_mkdir_function": (_PYOBJ, [], False),
    }


def _runtime_signatures_part_28():
    return {
    "py_time_monotonic": (_PYOBJ, [], False),
    "py_time_perf_counter": (_PYOBJ, [], False),
    "py_time_perf_counter_ns": (_PYOBJ, [], False),
    "py_time_monotonic_ns": (_PYOBJ, [], False),
    "py_time_time_ns": (_PYOBJ, [], False),
    "py_time_time": (_PYOBJ, [], False),
    "py_time_strftime": (_PYOBJ, [_PYOBJ], False),
    "py_sys_stdin_readline": (_PYOBJ, [], False),
    # ---- Narrow os.path subset ------------------------------------
    # Borrowed, address-stable key/default; NEW result on hit and miss, NULL on error.
    "py_os_getenv": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_os_putenv": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_os_unsetenv": (_PYOBJ, [_PYOBJ], False),
    }


def _runtime_signatures_part_29():
    return {
    "py_os_environ_getitem": (_PYOBJ, [_PYOBJ], False),
    # dict(os.environ) / os.environ.items() / keys() / values() /
    # iteration: os.environ is a codegen special form with no object
    # behind it, so everything beyond getitem/setitem/get/contains had
    # no lowering and fell through to CPython.
    "py_os_environ_snapshot": (_PYOBJ, [], False),
    "py_os_environ_setitem": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_os_environ_contains": (_I32, [_PYOBJ], False),
    "py_os_path_join": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_basename": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_dirname": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_split": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_splitext": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_normcase": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_normpath": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_splitdrive": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_exists": (_I32, [_PYOBJ], False),
    "py_os_path_isabs": (_I32, [_PYOBJ], False),
    "py_os_path_isfile": (_I32, [_PYOBJ], False),
    "py_os_path_isdir": (_I32, [_PYOBJ], False),
    "py_os_path_islink": (_I32, [_PYOBJ], False),
    "py_os_path_getsize": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_getmtime": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_abspath": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_expanduser": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_realpath": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_commonpath": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_expandvars": (_PYOBJ, [_PYOBJ], False),
    "py_os_path_relpath": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_os_path_commonprefix": (_PYOBJ, [_PYOBJ], False),
    "py_os_getcwd_str": (_PYOBJ, [], False),
    "py_os_makedirs": (_PYOBJ, [_PYOBJ, _I64, _I32], False),
    "py_os_unlink": (_PYOBJ, [_PYOBJ], False),
    "py_os_rmdir": (_PYOBJ, [_PYOBJ], False),
    "py_os_replace": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_os_rename": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_os_chmod": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_os_fsync": (_PYOBJ, [_I64], False),
    "py_os_access": (_I32, [_PYOBJ, _I32], False),
    "py_os_write": (_I32, [_I32, _PYOBJ], False),
    "py_http_download_to_file": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_sha256_file_hex": (_PYOBJ, [_PYOBJ], False),
    "py_sha256_file_hex_bounded": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_os_cpu_count": (_PYOBJ, [], False),
    "py_os_uname": (_PYOBJ, [], False),
    "py_sys_platform_str": (_PYOBJ, [], False),
    "py_sys_argv_list": (_PYOBJ, [], False),
    "py_sys_argv_set": (_VOID, [_PYOBJ], False),
    "py_sys_path_list": (_PYOBJ, [], False),
    "py_sys_path_set": (_VOID, [_PYOBJ], False),
    "py_platform_machine_str": (_PYOBJ, [], False),
    "py_platform_release_str": (_PYOBJ, [], False),
    # ---- Exceptions (Phase 3) -------------------------------------
    "py_raise": (_VOID, [_PYOBJ], False),
    }


def _runtime_signatures_part_30():
    return {
    "py_raise_from": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_handled_context_push": (_VOID, [_PTR, _PTR], False),
    "py_handled_context_pop": (_I64, [_PTR], False),
    "py_handled_context_enter": (_I64, [_PTR, _PTR], False),
    "py_handled_context_leave": (_VOID, [_PTR, _I64], False),
    "py_handled_exception_slot": (_PTR, [], False),
    "py_handled_context_head": (_PTR, [], False),
    "py_handled_context_set": (_VOID, [_PTR], False),
    "py_handled_context_retire": (_VOID, [], False),
    "py_handled_context_swap": (_PTR, [_PTR], False),
    # Additional OS signatures.
    "py_os_path_lexists": (_I32, [_PYOBJ], False),
    "py_current_exception": (_PYOBJ, [], False),
    "py_clear_exception": (_VOID, [], False),
    "py_exc_new": (_PYOBJ, [_I64, _CSTR], False),
    "py_exc_new_with_value": (_PYOBJ, [_I64, _PYOBJ], False),
    "py_unicode_decode_error_from_buffer": (_VOID, [_CSTR, _I64, _CSTR, _I64, _I64, _CSTR], False),
    "py_unicode_decode_error_new": (_PYOBJ, [_PYOBJ], False),
    "py_unicode_decode_error_normalize": (_PYOBJ, [_PYOBJ], False),
    "py_unicode_encode_error": (_VOID, [_PYOBJ, _CSTR, _I64, _I64, _CSTR], False),
    "py_unicode_encode_error_new": (_PYOBJ, [_PYOBJ], False),
    "py_unicode_encode_error_normalize": (_PYOBJ, [_PYOBJ], False),
    "py_unicode_error_get_field": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_unicode_error_set_field": (_I64, [_PYOBJ, _I64, _PYOBJ], False),
    "py_unicode_error_format": (_PYOBJ, [_PYOBJ, _I64], False),
    "py_class_mark_open_fields": (_VOID, [_PYOBJ], False),
    }


def _runtime_signatures_part_31():
    return {
    "py_exc_new_with_class": (_PYOBJ, [_PYOBJ, _CSTR], False),
    # py_exc_builtin_class(tag) -> PyClassObject* for a builtin class tag.
    # i64 to match the pcc-Python port's default int lowering.
    "py_exc_builtin_class": (_PYOBJ, [_I64], False),
    # Address of the authoritative mapped cache slot, not a managed value.
    "py_subs_exc_cache_slot": (_PTR, [_I64], False),
    # py_exc_matches(exc, class) -> 0/1 (walks MRO). i64 to match the
    # pcc-Python port's default `int` lowering.
    "py_exc_matches": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_exc_match_handler": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_exc_set_cause": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_exc_set_context": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_exc_set_implicit_context_slots": (_VOID, [_PTR, _PTR], False),
    "py_exc_append_frame": (_VOID, [_PYOBJ, _CSTR, _CSTR, _I32], False),
    "py_exc_append_frame_source": (
        _VOID,
        [_PYOBJ, _CSTR, _CSTR, _CSTR, _I32],
        False,
    ),
    "py_exc_append_current_frame": (_VOID, [_PTR, _I32], False),
    "py_exc_append_frame_carets": (
        _VOID,
        [_PYOBJ, _CSTR, _CSTR, _CSTR, _I32, _I64],
        False,
    ),
    "py_attribute_error_if_unset": (_VOID, [_CSTR], False),
    "py_runtime_error_if_unset": (_PYOBJ, [_CSTR, _CSTR], False),
    "py_exc_print_unhandled": (_VOID, [_PYOBJ], False),
    # The text of an uncaught exception, for library modules that do not
    # import traceback.
    "py_exc_traceback_format_exc": (_PYOBJ, [_PYOBJ], False),
    "py_exc_get_message": (_PYOBJ, [_PYOBJ], False),
    "py_stop_iteration_value": (_PYOBJ, [_PYOBJ], False),
    "py_exc_get_cause": (_PYOBJ, [_PYOBJ], False),
    "py_exc_get_context": (_PYOBJ, [_PYOBJ], False),
    "py_exc_traceback_len": (_I64, [_PYOBJ], False),
    # Return-code exception check (post-call branch target). i64 to
    # match the pcc-Python port's default `int` lowering.
    "py_err_occurred": (_I64, [], False),
    # ---- Classes / Instances (Phase 3) ----------------------------
    # py_class_new(name: const char*,
    #              bases: PyClassObject**, n_bases: i32,
    #              field_names: const char**, n_fields: i32)
    #   -> PyClassObject*
    "py_class_new": (_PYOBJ, [_CSTR, _PTR, _I32, _PTR, _I32], False),
    "py_class_abort_definition_slots": (_VOID, [_PTR], False),
    "py_class_new_from_objects": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_type_new_from_objects": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_type_new_from_call": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_class_resolve_bases": (_PYOBJ, [_PYOBJ], False),
    "py_class_record_orig_bases": (_I64, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_metaclass_for_bases": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_metaclass_prepare": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_metaclass_call": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_class_mark_slots_only": (_VOID, [_PYOBJ], False),
    "py_class_body_namespace": (_PYOBJ, [_PYOBJ], False),
    "py_class_mark_dict_subclass": (_VOID, [_PYOBJ], False),
    "py_class_mark_valueclass": (_VOID, [_PYOBJ], False),
    "py_class_mark_exception_subclass": (_VOID, [_PYOBJ], False),
    "py_class_freeze_fields": (_I64, [_PYOBJ, _CSTR], False),
    "py_class_add_method": (_VOID, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_class_set_metaclass": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_class_lookup": (_PYOBJ, [_PYOBJ, _CSTR], False),
    "py_func_get_defaults_metadata": (_PYOBJ, [_PYOBJ], False),
    "py_func_redefine": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_func_copy_signature_defaults_slots": (_I64, [_PTR, _PTR], False),
    "py_func_copy_default_slots": (_I64, [_PTR, _I64, _PTR], False),
    "py_func_release_default_snapshot": (_VOID, [_PYOBJ], False),
    "py_class_getattr": (_PYOBJ, [_PYOBJ, _CSTR], False),
    "py_class_read_namespace_slots": (_I64, [_PTR, _CSTR, _PTR], False),
    "py_class_write_namespace_slots": (_I64, [_PTR, _CSTR, _PTR, _I64], False),
    }


def _runtime_signatures_part_32():
    return {
    "py_class_metaclass_call": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_special_call_slots": (_I64, [_PTR, _CSTR, _PTR, _PTR, _PTR, _PTR], False),
    "py_obj_call_slots": (_I64, [_PTR, _PTR, _PTR, _PTR], False),
    "py_obj_call_slots_sync": (_I64, [_PTR, _PTR, _PTR, _PTR], False),
    "py_builtin_super_validate_slots": (_I64, [_PTR, _PTR], False),
    "py_dict_subclass_init_slots": (_I64, [_PTR, _PTR, _PTR, _PTR], False),
    "py_exception_subclass_init_slots": (_I64, [_PTR, _PTR, _PTR, _PTR], False),
    "py_dict_set_slots": (_I64, [_PTR, _PTR, _PTR], False),
    "py_dict_update_slots": (_I64, [_PTR, _PTR], False),
    "py_dict_merge_mapping_slots": (_I64, [_PTR, _PTR], False),
    "py_dict_setdefault_slots": (_I64, [_PTR, _PTR, _PTR, _PTR], False),
    "py_dict_get_default_slots": (_I64, [_PTR, _PTR, _PTR, _PTR], False),
    "py_class_setattr": (_I64, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_class_setattr_raw": (_I64, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_class_bind_body_attr": (_I64, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_class_apply_namespace_dict": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_obj_call_value_roots": (_I64, [_PTR, _PTR, _I64, _PTR], False),
    "py_obj_call_loaded_method_owned_roots": (_I64, [_PTR, _PTR, _PTR, _I64, _PTR], False),
    "py_obj_call_vector_borrowed_roots": (_I64, [_PTR, _PTR, _PTR, _I64, _PTR, _I64], False),
    "py_obj_call_keywords_borrowed_roots": (_I64, [_PTR, _PTR, _PTR, _I64, _PTR, _PTR], False),
    "py_class_new_builtin": (_PYOBJ, [_CSTR, _PTR, _I32, _PTR, _I32], False),
    "py_class_delattr": (_I64, [_PYOBJ, _CSTR], False),
    "py_valuebox_new": (_PYOBJ, [_PYOBJ], False),
    "py_valuebox_get_field": (_PYOBJ, [_PYOBJ, _I32], False),
    "py_valuebox_set_field": (_VOID, [_PYOBJ, _I32, _PYOBJ], False),
    "py_instance_new": (_PYOBJ, [_PYOBJ], False),
    "py_object_new": (_PYOBJ, [_PYOBJ], False),
    "py_instance_get_field": (_PYOBJ, [_PYOBJ, _I32], False),
    "py_instance_get_field_named": (_PYOBJ, [_PYOBJ, _I32, _CSTR], False),
    "py_instance_getattr": (_PYOBJ, [_PYOBJ, _CSTR], False),
    "py_instance_getattr_default": (_PYOBJ, [_PYOBJ, _CSTR], False),
    "py_instance_setattr": (_I64, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_dataclass_replace": (_PYOBJ, [_PYOBJ, _I64, _PTR, _PTR], False),
    "py_dataclass_repr": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_dataclass_replace_from_dict": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_isinstance": (_I64, [_PYOBJ, _PYOBJ], False),
    # py_super_method(from_cls, receiver, name, code, out_self): NULL without
    # an exception when the search ends at the method compiled as ``code``.
    "py_super_method": (_PYOBJ, [_PYOBJ, _PYOBJ, _CSTR, _PTR, _PTR], False),
    # ---- GC --------------------------------------------------------
    "py_gc_init": (_VOID, [], False),
    "py_gc_collect": (_I64, [], False),
    "py_gc_track": (_VOID, [_PYOBJ], False),
    "py_gc_untrack": (_VOID, [_PYOBJ], False),
    "py_gc_enable": (_VOID, [], False),
    "py_gc_disable": (_VOID, [], False),
    "py_gc_is_enabled": (_I64, [], False),
    "py_gc_is_tracked": (_I64, [_PYOBJ], False),
    "py_gc_is_finalized": (_I64, [_PYOBJ], False),
    }


def _runtime_signatures_part_33():
    return {
    "py_gc_get_count": (_I64, [_I32], False),
    "py_gc_get_stat": (_I64, [_I64, _I64], False),
    "py_gc_get_threshold": (_I64, [_I32], False),
    "py_gc_set_threshold": (_VOID, [_I32, _I32, _I32], False),
    "py_gc_freeze": (_VOID, [], False),
    "py_gc_unfreeze": (_VOID, [], False),
    "py_gc_get_freeze_count": (_I64, [], False),
    "py_gc_get_objects": (_PYOBJ, [], False),
    "py_gc_get_referents": (_PYOBJ, [_PYOBJ], False),
    "py_gc_get_referrers": (_PYOBJ, [_PYOBJ], False),
    # ---- Phase 4: CPython C-API fallback ---------------------------
    # All CPython pointers show as ``i8*`` at the IR boundary; the
    # distinction from pcc ``PyObject*`` is tracked type-side only.
    "py_cpy_ensure_init": (_VOID, [], False),
    "py_cpy_import": (_PTR, [_CSTR], False),
    "py_cpy_getattr": (_PTR, [_PTR, _CSTR], False),
    "py_cpy_binop": (_PTR, [_I64, _PTR, _PTR], False),
    "py_cpy_setattr": (_I32, [_PTR, _CSTR, _PTR], False),
    "py_cpy_main_exitcode": (_I32, [], False),
    "py_cpy_call_noargs": (_PTR, [_PTR], False),
    "py_cpy_call1": (_PTR, [_PTR, _PTR], False),
    "py_cpy_call2": (_PTR, [_PTR, _PTR, _PTR], False),
    "py_cpy_call3": (_PTR, [_PTR, _PTR, _PTR, _PTR], False),
    # (callable, n, argv[]) — PyTuple_SetItem steals each ref in argv.
    "py_cpy_call_argv": (_PTR, [_PTR, _I64, _PTR], False),
    # (callable, n_pos, argv[], n_kw, kw_names[], kw_vals[]) — pos
    # refs stolen; kw refs borrowed. kw_names are C strings.
    "py_cpy_call_kw": (
        _PTR,
        [_PTR, _I64, _PTR, _I64, _PTR, _PTR],
        False,
    ),
    # (callable, n_pos, argv[], kwargs_dict) — pos refs stolen into the
    # tuple; kwargs_dict is borrowed and passed through to PyObject_Call.
    "py_cpy_call_kwdict": (_PTR, [_PTR, _I64, _PTR, _PTR], False),
    # Like py_cpy_call_kwdict, but merges explicit kw pairs into the
    # borrowed kwargs_dict before the call.
    "py_cpy_call_kwdict_plus": (
        _PTR,
        [_PTR, _I64, _PTR, _I64, _PTR, _PTR, _PTR],
        False,
    ),
    # (callable, args_pcc_list) — convert pcc list/tuple to CPython tuple
    # then PyObject_Call. Used for ``fn(*args)`` unpack at call sites.
    "py_cpy_call_list": (_PTR, [_PTR, _PYOBJ], False),
    # Like py_cpy_call_list, but forwards a borrowed CPython kwargs
    # mapping to PyObject_Call as well.
    "py_cpy_call_list_kwdict": (_PTR, [_PTR, _PYOBJ, _PTR], False),
    # (fn_ptr) — wrap a pcc user FuncDef (DynType-in / DynType-out) as
    # a CPython callable via PyCapsule + PyCFunction. Used when a
    # lambda or nested def is passed as a value to a CPython API
    # (``sorted(xs, key=<fn>)``, ``re.sub(pat, <repl>, text)``, etc.).
    "py_cpy_wrap_pcc_0arg": (_PTR, [_PTR], False),
    "py_cpy_wrap_pcc_1arg": (_PTR, [_PTR], False),
    "py_cpy_wrap_pcc_2arg": (_PTR, [_PTR], False),
    "py_cpy_wrap_pcc_3arg": (_PTR, [_PTR], False),
    "py_cpy_wrap_pcc_4arg": (_PTR, [_PTR], False),
    "py_cpy_wrap_pcc_5arg": (_PTR, [_PTR], False),
    "py_cpy_wrap_pcc_6arg": (_PTR, [_PTR], False),
    "py_cpy_wrap_pcc_7arg": (_PTR, [_PTR], False),
    "py_cpy_wrap_pcc_8arg": (_PTR, [_PTR], False),
    "py_cpy_wrap_pcc_9arg": (_PTR, [_PTR], False),
    "pcc_capi_str_utf8_pinned": (_CSTR, [_PYOBJ], False),
    "py_cpy_len": (_I64, [_PTR], False),
    "py_cpy_getitem": (_PTR, [_PTR, _PTR], False),
    "py_cpy_setitem": (_I32, [_PTR, _PTR, _PTR], False),
    "py_cpy_truthy": (_I32, [_PTR], False),
    "py_cpy_iter": (_PTR, [_PTR], False),
    "py_cpy_handle_new": (_PTR, [_PTR], False),
    "py_obj_floordiv": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_divmod": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_obj_inplace_op": (_PYOBJ, [_PYOBJ, _PYOBJ, _I64], False),
    "pcc_os_current_rss_bytes": (_I64, [], False),
    "pcc_os_peak_rss_bytes": (_I64, [], False),
    "pcc_worker_process_start": (_I64, [_PYOBJ, _I64], False),
    "pcc_worker_process_poll": (_I64, [_I64], False),
    }


def _runtime_signatures_part_34():
    return {
    "pcc_worker_process_stop": (_I64, [_I64], False),
    "pcc_worker_resource_replace": (_I64, [_CSTR, _CSTR], False),
    "pcc_worker_resource_replace_detailed": (_I64, [_CSTR, _CSTR, _I64], False),
    "pcc_os_heap_in_use_bytes": (_I64, [], False),
    "pcc_os_heap_capacity_bytes": (_I64, [], False),
    "py_enumerate_list": (_PYOBJ, [_PYOBJ, _I64], False),
    # py_class_new_runtime_layout(name, bases, n_bases): a class whose
    # bases are run-time values takes its instance layout from them.
    "py_class_new_runtime_layout": (_PYOBJ, [_CSTR, _PTR, _I32], False),
    # py_class_finish_native_bases(cls) -> NEW owner of the class the
    # statement binds: cls, or the C heap type made when a base is a C
    # extension type.
    "py_class_finish_native_bases": (_PYOBJ, [_PYOBJ], False),
    # py_class_new_runtime_slots_layout(name, bases, n_bases, slot_names,
    # n_slots, keep_dict): the same for a class declaring ``__slots__``.
    "py_class_new_runtime_slots_layout": (
        _PYOBJ, [_CSTR, _PTR, _I32, _PTR, _I32, _I32], False,
    ),
    # py_super_getattr(start_cls, from_cls, receiver, name) -> NEW bound
    # attribute of ``super(from_cls, receiver)`` (descriptor protocol).
    "py_super_getattr": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _CSTR], False),
    "py_super_new": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    # py_obj_pow(a, b) -> NEW: ``a ** b`` by actual operand types.
    "py_obj_pow": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    # Canonical immortal classes for both abc import spellings.
    "py_abc_class": (_PYOBJ, [], False),
    # Match patterns (py_match_runtime.py): tests answer 1 or 0, the others a
    # NEW object. All of them may raise.
    "py_match_sequence": (_I64, [_PYOBJ, _I64, _I64], False),
    "py_match_mapping": (_I64, [_PYOBJ, _I64], False),
    "py_match_type": (_I64, [_PYOBJ], False),
    "py_match_unpack": (_PYOBJ, [_PYOBJ, _I64, _I64], False),
    "py_match_keys": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_match_rest": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_match_class": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_abc_metaclass": (_PYOBJ, [], False),
    "py_abc_module": (_PYOBJ, [], False),
    "py_abc_member": (_PYOBJ, [_CSTR], False),
    # py_class_init_abc(cls, names, n_names, metaclass_is_abcmeta): marks
    # the class body's abstract methods (``names`` is a C-string array) and
    # computes ``__abstractmethods__`` for an ABCMeta-managed class; -1 on
    # error.
    "py_class_init_abc": (_I64, [_PYOBJ, _PTR, _I64, _I64], False),
    "py_abc_mark_abstract": (_I64, [_PYOBJ], False),
    # py_class_set_names(cls): calls __set_name__ of each attribute value of a
    # class just created; -1 with the hook's exception.
    "py_class_set_names": (_I64, [_PYOBJ], False),
    # py_class_init_subclass(cls, keywords): calls the parent's
    # __init_subclass__ on a class just created; -1 with its exception.
    "py_class_init_subclass": (_I64, [_PYOBJ, _PYOBJ], False),
    # py_typing_attr(name) -> NEW: typing's run-time ``name`` (Generic,
    # Protocol, TypeVar) from the owned _typing module; NULL with the
    # import's exception when the program lacks it.
    "py_typing_attr": (_PYOBJ, [_CSTR], False),
    # py_typing_base(name) -> BORROWED typing.Generic or typing.Protocol for
    # a class statement's base array; the _typing module keeps it.
    "py_typing_base": (_PYOBJ, [_CSTR], False),
    }


def _runtime_signatures_part_35():
    return {
    "py_obj_delete_subscript": (_I64, [_PYOBJ, _PYOBJ], False),
    "py_cleanup_two_roots_preserving_exception": (_VOID, [_PTR, _PTR], False),
    "py_int_to_bytes": (_PYOBJ, [_PYOBJ, _I64, _PYOBJ], False),
    "py_int_to_bytes_args": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_int_from_bytes": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_int_from_bytes_signed": (_PYOBJ, [_PYOBJ, _PYOBJ, _I64], False),
    "py_cpy_handle_get": (_PTR, [_PTR], False),
    "py_cpy_iter_next": (_PTR, [_PTR], False),
    "py_cpy_to_pcc_str": (_PYOBJ, [_PTR], False),
    "py_cpy_to_pcc_obj": (_PYOBJ, [_PTR], False),
    "py_cpy_decref": (_VOID, [_PTR], False),
    "py_cpy_incref": (_VOID, [_PTR], False),
    "py_cpy_from_i64": (_PTR, [_I64], False),
    "py_cpy_to_i64": (_I64, [_PTR], False),
    "py_cpy_from_f64": (_PTR, [_DOUBLE], False),
    "py_cpy_to_f64": (_DOUBLE, [_PTR], False),
    "py_cpy_from_pccstr": (_PTR, [_PYOBJ], False),
    "py_cpy_from_pcc_obj": (_PTR, [_PYOBJ], False),
    "py_list_append_fresh_native_instance": (_VOID, [_PYOBJ, _PYOBJ], False),
    "py_tuple_from_owned_roots": (_I64, [_PTR, _I64, _PTR], False),
    # Stack-region sharded pin balance and allocation count.
    "pcc_gc_metric_shard": (_I64, [], False),
    "pcc_gc_metric_pin_balance": (_I64, [], False),
    "pcc_gc_metric_allocation_count": (_I64, [], False),
    "pcc_gc_metric_store_count": (_I64, [], False),
    }




def _runtime_signatures_part_36():
    return {
    'pcc_gc_frame_enter_local': (_VOID, [_PTR, _PTR], False),
    'pcc_gc_frame_leave_local': (_VOID, [_PTR], False),
    'pcc_gc_frame_enter_local_mapped': (_VOID, [_PTR, _PTR], False),
    'pcc_gc_frame_leave_local_mapped': (_VOID, [_PTR], False),
    'pcc_gc_frame_enter_lifo_local': (_VOID, [_PTR, _PTR], False),
    'pcc_gc_frame_leave_lifo_local': (_VOID, [_PTR], False),
    'pcc_gc_frame_enter_lifo_local_mapped': (_VOID, [_PTR, _PTR], False),
    'pcc_gc_frame_leave_lifo_local_mapped': (_VOID, [_PTR], False),
    'py_class_mark_builtin_container_subclass': (_VOID, [_PYOBJ], False),
    # ---- Iterator and range objects ---------------------------------
    "py_iter_adapter_type": (_PYOBJ, [_I64], False),
    "py_enumerate_of": (_PYOBJ, [_PYOBJ], False),
    "py_obj_reversed": (_PYOBJ, [_PYOBJ], False),
    "py_zip_of_two": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_map_of": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_filter_of": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_range_to": (_PYOBJ, [_PYOBJ], False),
    "py_range_between": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_range_stepping": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_range_bound_i64": (_I64, [_PYOBJ], False),
    "py_range_check_step": (_I64, [_I64], False),
    "py_gen_make": (_PYOBJ, [_PTR, _I64, _PTR, _PTR, _I64], False),
    "py_float_store_local": (_I64, [_PTR, _I64, _DOUBLE], False),
    "py_float_update_local": (_I64, [_PTR, _I64, _PYOBJ, _I64], False),
    "py_obj_min_max_slots": (_PYOBJ, [_PTR, _I64, _I64], False),
    }


def _runtime_signatures_part_37():
    return {
    "py_list_from_static_items": (_PYOBJ, [_CSTR, _I64], False),
    "py_list_from_owned_roots": (_I64, [_PTR, _I64, _PTR], False),
    # Nested constant table from a static descriptor; see
    # py_static_aggregate_build in pcc/runtime/py/py_dict.py.
    "py_static_aggregate_build": (_PYOBJ, [_CSTR], False),
    "py_dict_get": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_dict_getitem": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_dict_fromkeys": (_PYOBJ, [_PYOBJ, _PYOBJ], False),
    "py_dict_get_default": (_PYOBJ, [_PYOBJ, _PYOBJ, _PYOBJ], False),
    "py_obj_generic_setattr": (_I64, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_obj_generic_delattr": (_I64, [_PYOBJ, _CSTR], False),
    "py_type_generic_setattr": (_I64, [_PYOBJ, _CSTR, _PYOBJ], False),
    "py_type_generic_delattr": (_I64, [_PYOBJ, _CSTR], False),
    "py_obj_type_dunder_name": (_PYOBJ, [_PYOBJ], False),
    "py_type_builtin": (_PYOBJ, [_PYOBJ], False),
    "py_builtin_type_for_tag": (_PYOBJ, [_I64], False),
    "py_class_metaclass_init": (_I64, [_PYOBJ, _I64], False),
    }


RUNTIME_SIGNATURES: dict[str, tuple[ir.Type, list[ir.Type], bool]] = (
    _runtime_signatures_part_0()
)
RUNTIME_SIGNATURES.update(_runtime_signatures_part_1())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_2())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_3())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_4())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_5())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_6())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_7())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_8())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_9())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_10())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_11())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_12())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_13())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_14())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_15())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_16())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_17())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_18())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_19())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_20())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_21())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_22())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_23())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_24())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_25())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_26())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_27())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_28())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_29())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_30())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_31())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_32())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_33())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_34())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_35())

RUNTIME_SIGNATURES.update(_runtime_signatures_part_36())
RUNTIME_SIGNATURES.update(_runtime_signatures_part_37())


# Global constants (extern) from py_runtime.h:
#   extern PyObject *const py_None;
#   extern PyObject *const py_True;
#   extern PyObject *const py_False;
RUNTIME_GLOBALS: dict[str, ir.Type] = {
    "py_None": _PYOBJ,
    "py_NotImplemented": _PYOBJ,
    "py_Ellipsis": _PYOBJ,
    "py_True": _PYOBJ,
    "py_False": _PYOBJ,
    "py_func_code_class_cache": _PYOBJ,
    "pcc_builtin_function_cache": _PYOBJ,
    "pcc_thread_stop_requested": _I32,
    "pcc_gc_gray_worklist_flush_requested": _I32,
    "pcc_object_type_epoch": _I64,
    "pcc_gc_backend4_auto_step_pending": _I32,
    "pcc_gc_list_container_mode": _I32,
}

# Raw five-GC storage is consumed only through pcc.unsafe.  Keep its
# finite validator registry string-only: these symbols are not managed
# globals for declare_runtime_global, and pcc1 must not materialize 130
# extra live LLVM type objects while importing this module.
FREESTANDING_GC_I32_GLOBALS: frozenset[str] = frozenset(
    {
        "pcc_gc_deferred_drop_scope",
        "pcc_gc_deferred_free_active",
        "pcc_gc_pressure_active",
        'pcc_builtin_function_cache_registered',
        'pcc_gc_backend0_frame_roots_enabled',
        'pcc_gc_frame_registry_inactive',
        'pcc_gc_backend3_oldify_suspended',
        'pcc_gc_backend4_remap_owed',
        'pcc_gc_backend_selected',
        # PCC_GC_REFCOUNT_PROVENANCE_PROBE mode and its first-miss report flag
        # (py_runtime.h:117).  Written by pcc_gc_config_ensure and the
        # refcount-prepare mirrors, read by pcc_gc_telemetry.
        'pcc_allocator_double_free_reported',
        'pcc_allocator_double_free_audit',
        'pcc_gc_refcount_provenance_probe',
        'pcc_gc_refcount_provenance_probe_reported',
        # py_incref/py_decref's in-place update gate (backend 0, no probe,
        # single-threaded kernel), written with the backend and the probe.
        'pcc_gc_refcount_fast',
        'pcc_gc_refcount_atomic',
        # GC0's no-op pin gate, written with pcc_gc_refcount_atomic.
        'pcc_gc_pins_inert',
        # A thread's unpublished tracked-count changes.
        'pcc_tls_tracked_delta',
        # Slot calls' inline no-op lease gate (collectors 0-3, no probe).
        'pcc_gc_leases_inert',
        'pcc_gc_backend4_no_refcounts',
        'pcc_gc_cms_mutator_assists',
        'pcc_gc_cms_queue_pushes',
        'pcc_gc_cms_wb_flushes',
        'pcc_gc_cms_worker_drains',
        'pcc_gc_cms_worker_starts',
        'pcc_gc_cms_worker_stops',
        'pcc_gc_cms_worker_traces',
        'pcc_gc_config_initialized',
        'pcc_gc_backend_frozen',
        'pcc_gc_list_container_mode',
        'pcc_gc_free_watch_used',
        'pcc_gc_nonmoving_count_free',
        'pcc_gc_tracking_flag_mode',
        'pcc_gc_tracking_young_bit',
        'pcc_gc_tracking_young_view',
        'pcc_gc_backend0_young_collections',
        'pcc_gc_backend0_middle_collections',
        'pcc_gc_young_log_chunk_count',
        'pcc_gc_young_log_lost',
        'pcc_tls_young_log_chunk',
        'pcc_gc_full_phase',
        'pcc_gc_full_view_active',
        'pcc_gc_full_marking',
        'pcc_gc_full_slice_pending',
        'pcc_gc_full_concurrent',
        'pcc_gc_full_worker',
        'pcc_gc_full_worker_atexit',
        'pcc_gc_full_worker_lifecycle',
        'pcc_gc_full_worker_shutdown',
        'pcc_gc_full_finished',
        'pcc_gc_full_handover_active',
        'pcc_gc_tracking_materialized',
        'pcc_gc_cycle_requested',
        'pcc_gc_explicit_collect_active',
        'pcc_gc_forwarding_population',
        'pcc_gc_gray_count',
        'pcc_gc_gray_worklist_flush_requested',
        'pcc_gc_gray_worklist_fallback_required',
        'pcc_gc_alloc_stage_enabled',
        'pcc_gc_alloc_stage_draining',
        'pcc_gc_backend4_auto_step_pending',
        'pcc_gc_mark_active',
        'pcc_gc_callback_candidate_pin_dirty',
        'pcc_gc_metric_load',
        'pcc_gc_metric_pause_hist0',
        'pcc_gc_metric_pause_hist1',
        'pcc_gc_metric_pause_hist2',
        'pcc_gc_metric_pause_hist3',
        'pcc_gc_metric_safepoint',
        'pcc_gc_metric_store',
        'pcc_gc_minor_alloc_max',
        'pcc_gc_minor_allocations',
        'pcc_gc_minor_arena_bumps',
        'pcc_gc_minor_arena_fallbacks',
        'pcc_gc_minor_arena_refills',
        'pcc_gc_minor_bytes',
        'pcc_gc_minor_collections',
        'pcc_gc_minor_heap_size',
        'pcc_gc_object_node_free_count',
        'pcc_gc_pause',
        'pcc_gc_read_barrier_enabled',
        'pcc_gc_relocation_barrier_forwards',
        'pcc_gc_relocation_forwards',
        'pcc_gc_relocation_pin_rejects',
        'pcc_gc_root_count',
        'pcc_gc_stackmap_roots_setting',
        'pcc_gc_stackmap_walk_state',
        'pcc_gc_stepmul',
        'pcc_gc_tracked_node_pool_count',
        'py_class_attr_cache_epoch',
        'py_gc_callbacks_firing',
        'py_gc_collecting',
        'pcc_gc_backend0_subset_active',
        'py_gc_enabled',
        'py_gc_threshold0',
        'py_gc_threshold1',
        'py_gc_threshold2',
        'py_gc_tracked_count',
    }
)

FREESTANDING_GC_I64_GLOBALS: frozenset[str] = frozenset(
    {
        "pcc_gc_full_slice_us",
        "pcc_gc_full_cycles",
        "pcc_gc_full_slices",
        "pcc_gc_full_candidates_found",
        "pcc_gc_full_work_done",
        "pcc_gc_tracked_after_full",
        "pcc_gc_tracked_full_base",
        "pcc_gc_young_log_chunks",
        "pcc_gc_full_work_due",
        "pcc_gc_full_worker_batches",
        "pcc_gc_full_release_head",
        "pcc_gc_deferred_free_attempts",
        "pcc_gc_deferred_free_enqueued",
        "pcc_gc_deferred_free_drained",
        "pcc_gc_deferred_free_cap_fallbacks",
        "pcc_gc_deferred_free_peak_bytes",
        "pcc_gc_deferred_free_active_drainers",
        "pcc_gc_deferred_free_handed_off",
        "pcc_gc_deferred_free_worker_drained",
        "pcc_gc_deferred_free_local_drained",
        "pcc_gc_deferred_free_worker_thread",
        "pcc_gc_deferred_free_worker_count",
        "pcc_gc_deferred_free_worker_bytes",
        "pcc_gc_object_index_generation",
        "pcc_gc_pressure_publications",
        "pcc_gc_pressure_requests",
        "pcc_gc_pressure_serviced",
        "pcc_gc_pressure_completed",
        "pcc_gc_pressure_deferred",
        "pcc_gc_pressure_incomplete",
        'pcc_object_type_epoch',
        'pcc_gc_tracked_after_collect',
        'pcc_gc_backend0_subset_count',
        # Width must match freestanding_gc_state and all telemetry endpoints.
        'pcc_gc_metric_step',
        'pcc_gc_metric_max_pause_us',
        'pcc_gc_metric_pause_count',
        'pcc_gc_metric_pause_sum_us',
        'pcc_gc_metric_collection_stw_count',
        'pcc_gc_metric_collection_stw_sum_us',
        'pcc_gc_metric_collection_stw_max_us',
        'pcc_gc_metric_collection_stw_hist0',
        'pcc_gc_metric_collection_stw_hist1',
        'pcc_gc_metric_collection_stw_hist2',
        'pcc_gc_metric_collection_stw_hist3',
        'pcc_gc_metric_sweep_candidate_calls',
        'pcc_gc_metric_sweep_candidate_nodes',
        'pcc_gc_metric_sweep_candidate_work',
        'pcc_gc_metric_sweep_candidate_sum_us',
        'pcc_gc_metric_sweep_pass0_calls',
        'pcc_gc_metric_sweep_pass0_nodes',
        'pcc_gc_metric_sweep_pass0_work',
        'pcc_gc_metric_sweep_pass0_sum_us',
        'pcc_gc_metric_sweep_pass1_calls',
        'pcc_gc_metric_sweep_pass1_nodes',
        'pcc_gc_metric_sweep_pass1_work',
        'pcc_gc_metric_sweep_pass1_sum_us',
        'pcc_gc_metric_sweep_pass2_calls',
        'pcc_gc_metric_sweep_pass2_nodes',
        'pcc_gc_metric_sweep_pass2_work',
        'pcc_gc_metric_sweep_pass2_sum_us',
        'pcc_gc_metric_sweep_recheck_calls',
        'pcc_gc_metric_sweep_recheck_nodes',
        'pcc_gc_metric_sweep_recheck_work',
        'pcc_gc_metric_sweep_recheck_sum_us',
        'pcc_gc_metric_graph_wait_other_count',
        'pcc_gc_metric_graph_wait_other_sum_us',
        'pcc_gc_metric_graph_wait_other_max_us',
        'pcc_gc_metric_graph_wait_barrier_count',
        'pcc_gc_metric_graph_wait_barrier_sum_us',
        'pcc_gc_metric_graph_wait_barrier_max_us',
        'pcc_gc_metric_graph_wait_allocation_count',
        'pcc_gc_metric_graph_wait_allocation_sum_us',
        'pcc_gc_metric_graph_wait_allocation_max_us',
        'pcc_gc_metric_graph_wait_store_count',
        'pcc_gc_metric_graph_wait_store_sum_us',
        'pcc_gc_metric_graph_wait_store_max_us',
        'pcc_builtin_function_cache_mutex_bits',
        'pcc_gc_debt_bytes',
        'pcc_gc_live_bytes',
        'pcc_gc_debt_threshold_override',
        'pcc_gc_backend3_frame_root_scan_slot',
        'pcc_gc_backend3_scheduler_root_scan_slot',
        # PCC_GC_COUNTER_UNMANAGED_REFCOUNT_OPS (py_runtime.h:116).  Written
        # by both refcount-prepare mirrors, read by pcc_gc_telemetry.
        'pcc_allocator_double_frees',
        'pcc_gc_unmanaged_refcount_ops',
        'pcc_gc_table_lock_owner_token',
        'pcc_gc_table_lock_depth',
        'pcc_gc_user_finalizer_runs',
        'pcc_gc_object_list_revision',
        'pcc_gc_page_mark_epoch_word',
        'pcc_gc_root_registry_revision',
        'pcc_gc_stack_diff_capacity',
        'pcc_gc_stack_diff_count',
        'pcc_gc_stackmap_index_count',
        'pcc_gc_foreign_lease_active',
        'pcc_gc_static_literal_low',
        'pcc_gc_static_literal_high',
        'pcc_gc_gray_worklist_allocation_failures',
        'pcc_gc_alloc_stage_published',
        'pcc_gc_alloc_stage_full_drains',
    }
)

FREESTANDING_GC_PTR_GLOBALS: frozenset[str] = frozenset(
    {
        "pcc_gc_full_state",
        "pcc_gc_full_worker_handle",
        "pcc_gc_young_handover_blocks",
        "pcc_gc_middle_blocks",
        "pcc_gc_deferred_free_worker_head",
        "pcc_gc_deferred_free_head",
        "pcc_gc_deferred_free_tail",
        "pcc_gc_deferred_free_pending_count",
        "pcc_gc_deferred_free_pending_bytes",
        "pcc_gc_deferred_free_local_attempts",
        "pcc_gc_deferred_free_local_fallbacks",
        'pcc_builtin_function_cache',
        'pcc_gc_backend3_continuation_root_scan_cursor',
        'pcc_gc_backend3_frame_root_scan_cursor',
        'pcc_gc_backend3_promotion_head',
        'pcc_gc_backend3_promotion_tail',
        'pcc_gc_backend3_scheduler_root_scan_cursor',
        'pcc_gc_backend3_young_head',
        'pcc_gc_backend4_reset_object_cursor',
        'pcc_gc_continuation_root_head',
        'pcc_gc_deferred_node_free_head',
        'pcc_gc_frame_head',
        'pcc_gc_identity_head',
        'pcc_gc_last_alloc',
        'pcc_gc_object_head',
        'pcc_gc_object_node_free_head',
        'pcc_gc_tracked_node_pool',
        'pcc_gc_precise_stackmap_table',
        'pcc_gc_root_slots',
        'pcc_gc_scheduler_root_head',
        'pcc_gc_stack_diff_values',
        'pcc_gc_trace_cursor',
        'pcc_gc_gray_published_batches',
        'pcc_gc_gray_pending_batches',
        'pcc_gc_alloc_stage_rings',
        'py_gc_callbacks',
        'py_gc_head',
        'pcc_gc_backend0_subset_pairs',
        'py_set_dummy',
        'py_weakref_head',
        'py_weakref_late_head',
    }
)

FREESTANDING_GC_THREAD_LOCAL_GLOBALS: frozenset[str] = frozenset(
    {
        "pcc_process_main_anchor",
        "pcc_tls_young_log_unbuffered",
        "pcc_gc_deferred_drop_scope",
        "pcc_gc_deferred_free_active",
        "pcc_gc_deferred_free_head",
        "pcc_gc_deferred_free_tail",
        "pcc_gc_deferred_free_pending_count",
        "pcc_gc_deferred_free_pending_bytes",
        "pcc_gc_deferred_free_local_attempts",
        "pcc_gc_deferred_free_local_fallbacks",
        "pcc_gc_pressure_owner",
        "pcc_gc_pressure_image_depth",
        "pcc_gc_cms_worker_current",
        'pcc_gc_frame_node_pool_counts',
        'pcc_gc_frame_node_pool_heads',
        'pcc_gc_frame_node_pool_total',
        'pcc_gc_gray_local_batch',
        'pcc_gc_alloc_stage_local_ring',
        'pcc_gc_tls_alloc_debt',
        'pcc_gc_tls_live_bytes_delta',
        'pcc_gc_tls_alloc_pushes',
        'pcc_gc_scheduler_root_tls_cache',
        'pcc_gc_scheduler_root_tls_cache_count',
        'pcc_gc_continuation_root_tls_cache',
        'pcc_gc_continuation_root_tls_cache_count',
        'pcc_gc_backend0_young_request',
    }
)

# Opaque header storage defined by py_substrate. These are image-static
# objects, not movable pointer-valued runtime globals such as py_None. Raw
# address comparisons let the GC kernel recognize their fixed lifetimes.
FREESTANDING_GC_STATIC_GLOBALS: frozenset[str] = frozenset(
    {
        # Raw address-selected mode-guard counters owned by the GC kernel.
        "pcc_gc_mode_lease_shards",
        "pcc_gc_static_literal_keys",
        "pcc_gc_tracked_shards",
        # Stack-region sharded pin balance and allocation count.
        "pcc_gc_metric_shards",
        # gc.get_stats(): four words for each generation.
        "pcc_gc_generation_stats",
        "py_none_storage",
        "py_true_storage",
        "py_false_storage",
        "py_notimplemented_storage",
        "py_ellipsis_storage",
        # The immortal empty tuple, defined by py_tuple.
        "pcc_empty_tuple_storage",
    }
)

FREESTANDING_GC_RUNTIME_GLOBALS = (
    FREESTANDING_GC_I32_GLOBALS
    | FREESTANDING_GC_I64_GLOBALS
    | FREESTANDING_GC_PTR_GLOBALS
    | FREESTANDING_GC_THREAD_LOCAL_GLOBALS
    | FREESTANDING_GC_STATIC_GLOBALS
)


def is_freestanding_gc_runtime_global(symbol: str) -> bool:
    """Return whether an unsafe literal names registered raw GC storage."""
    return symbol in FREESTANDING_GC_RUNTIME_GLOBALS


# Exact read-only managed-runtime queries that strict GC objects may bind as
# raw externs.  Keep this finite: verified unsafe intrinsics own platform and
# runtime-control boundaries such as ``pcc_gc_backend``.
FREESTANDING_GC_READONLY_RUNTIME_IMPORTS = frozenset(
    {
    }
)


def is_freestanding_gc_readonly_runtime_import(symbol: str) -> bool:
    """Return whether a raw extern is an admitted read-only GC query."""
    if symbol not in FREESTANDING_GC_READONLY_RUNTIME_IMPORTS:
        return False
    signature = RUNTIME_SIGNATURES.get(symbol)
    if signature is None:
        return False
    return_type, parameter_types, var_arg = signature
    return str(return_type) == "i64" and not parameter_types and not var_arg

# Exact source-level extern shapes admitted across strict freestanding GC
# objects.  This is deliberately smaller than RUNTIME_SIGNATURES: adding a
# managed runtime ABI to the general registry must never make it an implicit
# freestanding escape.  Keeping raw-only object seams out of
# ``RUNTIME_SIGNATURES`` also prevents their declarations from perturbing the
# IR and self-object cache key of every unrelated Python module.
def _cross_object_signatures_part_0():
    return {
    "pcc_current_thread_id": ((), "c_int64"),
    "pcc_thread_safepoint": ((), "c_void"),
    "pcc_thread_safepoint_gate": ((), "c_void"),
    "pcc_thread_stop_requested_acquire": ((), "c_int64"),
    "pcc_thread_scheduler_lock_acquired": ((), "c_void"),
    "pcc_thread_scheduler_lock_released": ((), "c_void"),
    "pcc_thread_no_park_enter": ((), "c_void"),
    "pcc_thread_no_park_exit": ((), "c_void"),
    "pcc_thread_no_park_depth": ((), "c_int64"),
    "pcc_py_gc_minor_graph_lock_depth": ((), "c_int64"),
    "pcc_thread_owns_stopped_world": ((), "c_int64"),
    "pcc_thread_registration_waiter_count": ((), "c_int64"),
    "pcc_thread_unregister_current": ((), "c_void"),
    "atexit": (("c_ptr",), "c_int32"),
    "pcc_thread_start": (("c_ptr", "c_ptr", "c_ptr"), "c_int64"),
    "pcc_thread_join": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_platform_sleep_ns": (("c_int64",), "c_int64"),
    "pcc_platform_write": (("c_int64", "c_ptr", "c_int64"), "c_int64"),
    "pcc_platform_abort": ((), "c_void"),
    "pcc_threads_enabled": ((), "c_int64"),
    "pcc_platform_getenv": (("c_ptr",), "c_ptr"),
    "pcc_platform_monotonic_us": ((), "c_int64"),
    "pcc_current_native_thread_token": ((), "c_ptr"),
    "pcc_py_gc_minor_graph_lock": ((), "c_void"),
    "pcc_py_gc_minor_graph_unlock": ((), "c_void"),
    "pcc_dealloc_cascade_active": ((), "c_int64"),
    "pcc_gc_root_slot_count_from_map": (("c_ptr",), "c_int64"),
    "pcc_gc_root_map_is_borrowed": (("c_ptr",), "c_int64"),
    "pcc_gc_store_root_plan_init": (
        ("c_ptr", "c_int64"),
        "c_void",
    ),
    "pcc_gc_store_root_plan_commit_locked": (
        ("c_ptr", "c_ptr", "c_ptr"),
        "c_int64",
    ),
    "pcc_gc_store_root_plan_finish": (("c_ptr",), "c_void"),
    "pcc_gc_store_ptr_plan_commit_locked": (
        ("c_ptr", "c_ptr", "c_ptr", "c_ptr"),
        "c_int64",
    ),
    "pcc_gc_store_ptr_plan_finish": (("c_ptr",), "c_void"),
    "pcc_gc_retain_plan_prepare_locked": (
        ("c_ptr", "c_ptr"),
        "c_ptr",
    ),
    "pcc_gc_retain_plan_finish": (("c_ptr",), "c_void"),
    "pcc_gc_scheduler_root_link_locked": (("c_ptr",), "c_void"),
    "pcc_gc_scheduler_root_unlink_locked": (("c_ptr",), "c_int64"),
    "pcc_gc_scheduler_root_count": ((), "c_int64"),
    "pcc_gc_frame_root_slot_count": ((), "c_int64"),
    "pcc_gc_coroutine_root_score": ((), "c_int64"),
    "pcc_gc_cycle_requested_store_release": (("c_int64",), "c_void"),
    "pcc_gc_frame_index_find": (("c_ptr",), "c_ptr"),
    "pcc_gc_frame_index_insert": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_gc_frame_index_plan_capacity": (("c_int64",), "c_int64"),
    "pcc_gc_frame_index_plan_commit": (
        ("c_ptr", "c_int64", "c_int64"),
        "c_int64",
    ),
    "pcc_gc_frame_index_replace": (("c_ptr", "c_ptr"), "c_ptr"),
    "pcc_gc_frame_index_replace_preallocated": (
        ("c_ptr", "c_ptr"),
        "c_ptr",
    ),
    "pcc_gc_frame_index_remove": (("c_ptr",), "c_ptr"),
    "pcc_gc_frame_node_tls_pool_drain": ((), "c_void"),
    "pcc_gc_forwarding_index_find": (("c_ptr",), "c_ptr"),
    }


def _cross_object_signatures_part_1():
    return {
    "pcc_gc_scheduler_root_list_acquire": ((), "c_void"),
    "pcc_gc_scheduler_root_list_release": ((), "c_void"),
    "pcc_thread_graph_lock_acquire": (("c_ptr",), "c_void"),
    "pcc_thread_graph_lock_release": (("c_ptr",), "c_int64"),
    "pcc_thread_graph_lock_depth": ((), "c_int64"),
    "pcc_thread_note_deferred_tripwire": ((), "c_void"),
    "pcc_thread_world_stop_epoch_held": ((), "c_int64"),
    "pcc_gc_stackmap_roots_mode": ((), "c_int64"),
    "pcc_gc_backend0_mark_root_slot": (("c_ptr", "c_int64"), "c_void"),
    "pcc_thread_stack_high": ((), "c_int64"),
    "pcc_thread_live_count": ((), "c_int64"),
    "pcc_thread_all_stopped_at_gates": ((), "c_int64"),
    "pcc_list_native_prepare_root": (("c_ptr", "c_ptr", "c_int64"), "c_int64"),
    "pcc_list_body_pcc_list_grow_for_mutation": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_list_body_py_list_new": (("c_int64",), "c_ptr"),
    "pcc_list_body_py_list_from_static_items": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_list_body_py_list_from_owned_roots": (("c_ptr", "c_int64", "c_ptr"), "c_int64"),
    "pcc_list_body_py_list_append_from_slots": (("c_ptr", "c_ptr", "c_int64"), "c_void"),
    "pcc_list_body_py_list_append": (("c_ptr",), "c_void"),
    "pcc_list_body_py_list_append_fresh_native_instance": (("c_ptr",), "c_void"),
    "pcc_list_body_py_list_get": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_list_body_py_list_getitem": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_list_body_py_list_get_i64": (("c_ptr", "c_int64"), "c_int64"),
    "pcc_list_body_py_list_get_i64_nonnegative": (("c_ptr", "c_int64"), "c_int64"),
    "pcc_list_body_py_list_set": (("c_ptr", "c_int64"), "c_void"),
    "pcc_list_body_py_list_get_for_frame": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_list_body_py_list_set_from_owned_root": (("c_ptr", "c_int64", "c_ptr", "c_ptr"), "c_void"),
    "pcc_list_body_py_list_setitem": (("c_ptr", "c_int64"), "c_int64"),
    "pcc_list_body_py_list_len": (("c_ptr",), "c_int64"),
    "pcc_list_body_py_list_concat": (("c_ptr",), "c_ptr"),
    "pcc_list_body_py_list_copy": (("c_ptr",), "c_ptr"),
    "pcc_list_body_py_list_repeat": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_list_body_py_list_contains": (("c_ptr",), "c_int64"),
    "pcc_list_body_py_list_slice": (("c_ptr",), "c_ptr"),
    "pcc_list_body_py_list_del_slice": (("c_ptr",), "c_int64"),
    "pcc_list_body_py_list_extend": (("c_ptr",), "c_void"),
    "pcc_list_body_py_list_insert": (("c_ptr", "c_int64"), "c_void"),
    "pcc_list_body_py_list_pop": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_list_body_py_list_remove": (("c_ptr",), "c_void"),
    "pcc_list_body_py_list_clear": (("c_ptr",), "c_void"),
    "pcc_list_body_py_list_index": (("c_ptr",), "c_int64"),
    "pcc_list_body_py_list_index_range": (("c_ptr", "c_int64", "c_int64"), "c_int64"),
    "pcc_list_body_py_list_count": (("c_ptr",), "c_int64"),
    "pcc_list_body_py_list_reverse": (("c_ptr",), "c_void"),
    }


def _cross_object_signatures_part_2():
    return {
    "pcc_gc_native_frame_bind_map": (("c_ptr", "c_ptr"), "c_void"),
    "pcc_gc_native_frame_unbind_map": (("c_ptr",), "c_void"),
    "pcc_gc_native_frame_enter": (("c_ptr", "c_ptr", "c_int64"), "c_int64"),
    "pcc_gc_native_frame_leave": (("c_ptr",), "c_int64"),
    "pcc_gc_native_root_bind_range": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_gc_native_root_unbind": (("c_ptr",), "c_void"),
    "pcc_gc_native_root_unbind_slots": (("c_ptr",), "c_void"),
    "pcc_thread_native_root_contains": (("c_ptr",), "c_int64"),
    "pcc_thread_visit_native_root_frames": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_gc_resolve_root_slot_mode": (("c_ptr", "c_int64", "c_int64"), "c_ptr"),
    "pcc_gc_resolve_borrowed_root_slot_unlocked": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_gc_visit_native_root_frames": (("c_int64", "c_int64"), "c_int64"),
    "pcc_gc_visit_one_native_root_frame": (("c_ptr", "c_ptr"), "c_void"),
    "pcc_thread_collect_stopped_frames": (("c_ptr", "c_int64"), "c_int64"),
    "pcc_thread_enable_conservative_roots": ((), "c_void"),
    "pcc_gc_static_literal_contains": (("c_ptr",), "c_int64"),
    "pcc_gc_pressure_note_publication": ((), "c_void"),
    "pcc_gc_pressure_image_enter": ((), "c_void"),
    "pcc_gc_pressure_image_leave": ((), "c_void"),
    "pcc_gc_pressure_poll": ((), "c_int64"),
    "pcc_gc_pressure_collection_completed": ((), "c_void"),
    "pcc_gc_pressure_counter": (("c_int64",), "c_int64"),
    "pcc_thread_gc_pressure_safe": ((), "c_int64"),
    "pcc_gc_collect": (("c_int32",), "c_int64"),
    "pcc_thread_blocking_enter": (("c_ptr",), "c_int64"),
    "pcc_thread_blocking_leave": (("c_int64",), "c_void"),
    "pcc_thread_blocking_interrupt": ((), "c_ptr"),
    "pcc_dealloc_trash_pending": ((), "c_int64"),
    "pcc_gc_forwarding_target_index_find": (("c_ptr",), "c_ptr"),
    }


def _cross_object_signatures_part_3():
    return {
    "pcc_list_grow_for_mutation": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_gc_publish_initialized": (("c_ptr",), "c_void"),
    "pcc_gc_store_ptr_plan_init": (
        ("c_ptr", "c_ptr", "c_int64"),
        "c_void",
    ),
    "pcc_gc_identity_index_find": (("c_ptr",), "c_ptr"),
    "pcc_gc_identity_index_insert": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_gc_identity_index_remove": (("c_ptr",), "c_ptr"),
    "pcc_gc_identity_index_clear": ((), "c_void"),
    "pcc_gc_zpage_owner_index_find": (("c_ptr",), "c_ptr"),
    "pcc_gc_config_ensure": ((), "c_int64"),
    "pcc_gc_backend": ((), "c_int64"),
    "pcc_gc_alloc": (("c_int64", "c_int32", "c_int32"), "c_ptr"),
    "pcc_gc_pointer_is_managed": (("c_ptr",), "c_int64"),
    "pcc_gc_foreign_lease_acquire": (("c_ptr",), "c_int64"),
    "pcc_gc_borrowed_lease_acquire": (("c_ptr",), "c_int64"),
    "pcc_gc_foreign_lease_release": (("c_ptr", "c_int64"), "c_int64"),
    "pcc_gc_publish_owned_root": (("c_ptr",), "c_int64"),
    "py_cleanup_one_root_preserving_exception": (("c_ptr",), "c_void"),
    "py_cleanup_one_lease_preserving_exception": (("c_ptr", "c_int64"), "c_void"),
    "pcc_gc_root_copy_lease": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_gc_root_move": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_gc_root_copy_borrowed_lease": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_gc_root_copy": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_gc_root_copy_borrowed": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_gc_root_copy_prepare_locked": (("c_ptr", "c_ptr", "c_int64", "c_ptr"), "c_int64"),
    "pcc_gc_root_copy_lease_prepare_locked": (("c_ptr", "c_ptr", "c_int64", "c_ptr"), "c_int64"),
    "pcc_gc_root_copy_lease_finish": (("c_ptr",), "c_void"),
    "pcc_gc_object_is_address_pinned": (("c_ptr",), "c_int64"),
    "pcc_gc_pointer_register": (("c_ptr",), "c_int64"),
    "pcc_gc_pointer_register_static_literal": (("c_ptr",), "c_int64"),
    "pcc_gc_pointer_unregister": (("c_ptr",), "c_int64"),
    "pcc_capi_is_type_object_value": (("c_ptr",), "c_int64"),
    "py_incref": (("c_ptr",), "c_void"),
    "py_decref": (("c_ptr",), "c_void"),
    "pcc_gc_object_set_list_head": (("c_ptr",), "c_void"),
    "pcc_gc_trace_cursor_load": ((), "c_ptr"),
    "pcc_gc_trace_cursor_store": (("c_ptr",), "c_void"),
    "pcc_gc_backend3_young_list_head": ((), "c_ptr"),
    "pcc_gc_backend3_young_set_head": (("c_ptr",), "c_void"),
    "pcc_gc_object_node_size": (("c_ptr",), "c_int64"),
    "pcc_gc_object_node_next": (("c_ptr",), "c_ptr"),
    "pcc_gc_object_node_set_next": (("c_ptr", "c_ptr"), "c_void"),
    }


def _cross_object_signatures_part_4():
    return {
    "pcc_gc_object_list_revision_bump": ((), "c_void"),
    "pcc_gc_object_node_freeing": (("c_ptr",), "c_int64"),
    "pcc_gc_object_node_set_freeing": (("c_ptr", "c_int64"), "c_void"),
    "pcc_gc_object_node_prev": (("c_ptr",), "c_ptr"),
    "pcc_gc_object_node_set_prev": (("c_ptr", "c_ptr"), "c_void"),
    "pcc_gc_object_node_zpage": (("c_ptr",), "c_ptr"),
    "pcc_gc_object_node_young_next": (("c_ptr",), "c_ptr"),
    "pcc_gc_object_node_set_young_next": (("c_ptr", "c_ptr"), "c_void"),
    "pcc_gc_object_node_young_prev": (("c_ptr",), "c_ptr"),
    "pcc_gc_object_node_set_young_prev": (("c_ptr", "c_ptr"), "c_void"),
    "pcc_gc_object_node_clear_promotion_state": (("c_ptr",), "c_void"),
    "pcc_gc_continuation_root_list_acquire": ((), "c_void"),
    "pcc_gc_continuation_root_list_release": ((), "c_void"),
    }


def _cross_object_signatures_part_5():
    return {
    "pcc_gc_backend3_promotion_unlink": (("c_ptr",), "c_void"),
    "pcc_gc_object_node_is_record": (("c_ptr",), "c_int64"),
    "pcc_gc_object_index_record_find": (("c_ptr", "c_ptr"), "c_ptr"),
    "pcc_allocator_object_node_record_find": (("c_ptr",), "c_ptr"),
    "pcc_gc_object_node_release": (("c_ptr",), "c_void"),
    "pcc_gc_object_node_unlink": (("c_ptr",), "c_void"),
    "pcc_gc_backend3_young_unlink": (("c_ptr",), "c_void"),
    "pcc_gc_live_bytes_subtract": (("c_int64",), "c_void"),
    "pcc_gc_forwarding_find": (("c_ptr",), "c_ptr"),
    "pcc_gc_forwarding_target_exists": (("c_ptr",), "c_int64"),
    "pcc_gc_identity_detach": (("c_ptr",), "c_ptr"),
    "pcc_gc_identity_finish_detached": (("c_ptr",), "c_void"),
    "pcc_gc_identity_remove": (("c_ptr",), "c_void"),
    "pcc_capi_visit_extension_module_state_roots": (
        ("c_ptr", "c_ptr"),
        "c_void",
    ),
    "pcc_cpy_handle_move_owned_ref": (("c_ptr", "c_ptr"), "c_void"),
    "pcc_gc_generational_oldify_copy": (("c_ptr",), "c_ptr"),
    }


def _cross_object_signatures_part_6():
    return {
    "pcc_gc_trace_referents_for_promotion": (("c_ptr",), "c_void"),
    "pcc_gc_managed_pointer_index_seen": (("c_ptr",), "c_int64"),
    "pcc_gc_object_index_seen": (("c_ptr",), "c_int64"),
    "pcc_gc_index_reclaim_retired": ((), "c_int64"),
    "pcc_gc_reclaim_retired_index_tables": ((), "c_int64"),
    "pcc_gc_described_visit_slots_slice": (("c_ptr", "c_int64", "c_int64", "c_ptr", "c_ptr", "c_ptr"), "c_int64"),
    "pcc_gc_visit_object_slots_slice": (
        ("c_ptr", "c_int64", "c_int64", "c_ptr", "c_ptr", "c_ptr"),
        "c_int64",
    ),
    }


def _cross_object_signatures_part_7():
    return {
    "pcc_gc_generational_promote_young_if_known": (("c_ptr",), "c_void"),
    "pcc_gc_generational_retain_closed_young": (("c_ptr",), "c_void"),
    "pcc_gc_generational_promote_owned_slot_mode": (
        ("c_ptr", "c_int64", "c_int64"),
        "c_void",
    ),
    "pcc_gc_generational_promote_borrowed_slot_mode": (
        ("c_ptr", "c_int64", "c_int64"),
        "c_void",
    ),
    "pcc_gc_trace_referents_for_promotion_mode": (
        ("c_ptr", "c_int64"),
        "c_void",
    ),
    "pcc_gc_tracing_record_pause": (
        ("c_int64", "c_int64"),
        "c_void",
    ),
    "pcc_gc_record_collection_stw_pause": (
        ("c_int64", "c_int64"),
        "c_void",
    ),
    "pcc_gc_note_generation": (
        ("c_int64", "c_int64", "c_int64", "c_int64", "c_int64"),
        "c_void",
    ),
    }


def _cross_object_signatures_part_8():
    return {
    "pcc_gc_backend4_zpage_find": (("c_ptr",), "c_ptr"),
    "pcc_gc_backend4_zpage_remove_payload_span_base": (
        ("c_ptr", "c_ptr"),
        "c_int64",
    ),
    }


def _cross_object_signatures_part_9():
    return {
    "py_mem_free": (("c_ptr",), "c_void"),
    "py_tls_exc_get": ((), "c_ptr"),
    "py_tls_exc_set": (("c_ptr",), "c_void"),
    "pcc_gc_object_index_find": (("c_ptr",), "c_ptr"),
    "pcc_gc_object_index_find_stable": (("c_ptr",), "c_ptr"),
    "pcc_gc_index_slot_size": ((), "c_int64"),
    "pcc_gc_object_index_remove": (("c_ptr",), "c_ptr"),
    "pcc_gc_managed_pointer_index_contains": (("c_ptr",), "c_int64"),
    "pcc_gc_managed_pointer_index_insert": (("c_ptr",), "c_int64"),
    "pcc_gc_managed_pointer_index_remove": (("c_ptr",), "c_int64"),
    "pcc_gc_granule_is_object_start": (("c_ptr",), "c_int64"),
    "pcc_gc_granule_object_retire": (("c_ptr",), "c_int64"),
    "pcc_runtime_tripwire_fail": (
        ("c_ptr", "c_ptr", "c_int32"),
        "c_void",
    ),
    "pcc_py_gc_defer_tripwire": (
        ("c_ptr", "c_ptr", "c_int32"),
        "c_void",
    ),
    "pcc_gc_tripwire_defer_or_fail": (
        ("c_ptr", "c_ptr", "c_int32"),
        "c_int32",
    ),
    "pcc_gc_object_is_known_no_lock": (("c_ptr",), "c_int64"),
    "pcc_gc_object_is_known_stable": (("c_ptr",), "c_int64"),
    "pcc_gc_mark_root_gray_if_known": (("c_ptr",), "c_void"),
    "pcc_gc_gray_count_increment_acq_rel": ((), "c_void"),
    "pcc_gc_gray_count_decrement_acq_rel": ((), "c_void"),
    "pcc_gc_visit_object_slots": (
        ("c_ptr", "c_ptr", "c_ptr"),
        "c_int64",
    ),
    "pcc_gc_memoryview_initialize_owned_buffer": (
        ("c_ptr", "c_ptr"),
        "c_int64",
    ),
    "pcc_gc_memoryview_refresh_owned_buffer": (("c_ptr",), "c_int64"),
    "pcc_memoryview_free_owned_buffer": (("c_ptr",), "c_void"),
    "pcc_errno_location": ((), "c_ptr"),
    "pcc_errno_get": ((), "c_int32"),
    }


def _cross_object_signatures_part_10():
    return {
    "pcc_errno_linux_c_locale_message": (("c_int32",), "c_ptr"),
    "pcc_errno_public": (("c_int64",), "c_int64"),
    "pcc_errno_windows_message": (("c_int64",), "c_ptr"),
    "pcc_errno_message_into": (
        ("c_int32", "c_ptr", "c_int64"),
        "c_int32",
    ),
    "pcc_gc_load_ptr": (("c_ptr", "c_ptr"), "c_ptr"),
    "pcc_gc_note_object_freeing": (("c_ptr",), "c_void"),
    "pcc_gc_trace_continuation_roots": ((), "c_int64"),
    "pcc_stop_the_world": ((), "c_int64"),
    "pcc_resume_world": ((), "c_int64"),
    "pcc_capi_is_cext_type_tag": (("c_int64",), "c_int64"),
    "pcc_capi_dealloc_cext_object": (
        ("c_ptr", "c_int64"),
        "c_int64",
    ),
    "pcc_capi_visit_cext_object_slots_i64": (
        ("c_ptr", "c_ptr", "c_ptr"),
        "c_int32",
    ),
    "pcc_capi_visit_cext_object_edges": (("c_ptr", "c_ptr", "c_ptr"), "c_int32"),
    "pcc_gc_visit_object_readonly_edges": (
        ("c_ptr", "c_ptr", "c_ptr", "c_ptr"), "c_int64",
    ),

    "pcc_gc_promote_cached_frame_slot": (
        ("c_ptr", "c_int64", "c_ptr", "c_int64"),
        "c_void",
    ),
    "pcc_gc_resolve_root_slot_unlocked": (
        ("c_ptr", "c_int64"),
        "c_ptr",
    ),
    "pcc_gc_visit_mapped_root_slot": (
        (
            "c_ptr",
            "c_int64",
            "c_ptr",
            "c_int64",
            "c_int64",
            "c_int64",
        ),
        "c_int64",
    ),
    "pcc_gc_root_registry_note_mutation_locked": ((), "c_void"),
    "py_decref": (("c_ptr",), "c_void"),
    "py_incref": (("c_ptr",), "c_void"),
    "py_subs_exc_cache_slot": (("c_int64",), "c_ptr"),
    "py_gc_index_insert": (("c_ptr", "c_ptr"), "c_int64"),
    "py_gc_index_find": (("c_ptr",), "c_ptr"),
    "py_gc_index_remove": (("c_ptr",), "c_ptr"),
    "pcc_gc_default_unlink_tracked_node": (("c_ptr",), "c_void"),
    "pcc_gc_default_drain_deferred_nodes": ((), "c_void"),
    "pcc_gc_defer_last_drop": (("c_ptr",), "c_int64"),
    "pcc_gc_backend0_direct_dispose_tag": (("c_int64",), "c_int64"),
    "pcc_thread_gc_release_hold": (("c_ptr",), "c_int64"),
    "pcc_capi_cext_release_hold": (("c_ptr",), "c_int64"),
    "pcc_gc_default_table_lock": ((), "c_void"),
    "pcc_gc_tracked_primary_index_cells": (("c_ptr",), "c_ptr"),
    "pcc_gc_default_table_unlock": ((), "c_void"),
    "pcc_gc_default_table_release_held": ((), "c_int64"),
    "pcc_gc_default_table_reacquire_held": (("c_int64",), "c_void"),
    "pcc_gc_tracked_node_pool_cached_count": ((), "c_int64"),
    "pcc_gc_tracked_node_pool_drain": ((), "c_void"),
    "pcc_gc_backend0_visit_subtract": (("c_ptr",), "c_void"),
    "pcc_gc_backend0_collect_candidates": (("c_ptr", "c_int64"), "c_int64"),
    "pcc_gc_backend0_is_unreachable": (("c_ptr",), "c_int64"),
    "pcc_gc_backend0_mark_reachable": (("c_ptr",), "c_void"),
    "pcc_gc_backend0_clear_referents": (("c_ptr",), "c_void"),
    "pcc_publish_counts_alone": ((), "c_void"),
    "pcc_gc_config_ensure": ((), "c_int64"),
    }


def _cross_object_signatures_part_11():
    return {
    "pcc_refcount_forget": (("c_ptr",), "c_void"),
    "py_gc_untrack": (("c_ptr",), "c_void"),
    "py_user_del_dispatch": (("c_ptr",), "c_void"),
    "py_weakref_invalidate": (("c_ptr",), "c_void"),
    "py_dealloc_float": (("c_ptr",), "c_void"),
    "py_dealloc_str": (("c_ptr",), "c_void"),
    "py_dealloc_bytearray": (("c_ptr",), "c_void"),
    "py_dealloc_list": (("c_ptr",), "c_void"),
    "py_dealloc_tuple": (("c_ptr",), "c_void"),
    "py_dealloc_described_layout": (("c_ptr",), "c_void"),
    "py_cleanup_two_roots_preserving_exception": (("c_ptr", "c_ptr"), "c_void"),
    "py_dealloc_dict": (("c_ptr",), "c_void"),
    "py_dealloc_set": (("c_ptr",), "c_void"),
    "py_dealloc_func": (("c_ptr",), "c_void"),
    "py_class_dealloc": (("c_ptr",), "c_void"),
    "py_instance_dealloc": (("c_ptr",), "c_void"),
    "py_descriptor_dealloc": (("c_ptr",), "c_void"),
    "py_dealloc_exc": (("c_ptr",), "c_void"),
    "py_dealloc_file": (("c_ptr",), "c_void"),
    "py_dealloc_iter": (("c_ptr",), "c_void"),
    "py_dealloc_gen": (("c_ptr",), "c_void"),
    "py_dealloc_coroutine": (("c_ptr",), "c_void"),
    "py_dealloc_continuation": (("c_ptr",), "c_void"),
    "py_dealloc_task": (("c_ptr",), "c_void"),
    "py_dealloc_virtual_thread": (("c_ptr",), "c_void"),
    "py_dealloc_vthread_channel": (("c_ptr",), "c_void"),
    "py_dealloc_memoryview": (("c_ptr",), "c_void"),
    "pcc_memoryview_gc_has_exports": (("c_ptr",), "c_int64"),
    "pcc_memoryview_gc_prepare_clear": (("c_ptr",), "c_void"),
    "pcc_memoryview_over_strided_items": (("c_ptr", "c_ptr", "c_ptr", "c_int64", "c_int64", "c_int64", "c_ptr", "c_ptr", "c_int64"), "c_ptr"),
    "py_dealloc_weakref": (("c_ptr",), "c_void"),
    "py_dealloc_thread_lock": (("c_ptr",), "c_void"),
    "py_dealloc_thread_rlock": (("c_ptr",), "c_void"),
    "py_dealloc_thread_event": (("c_ptr",), "c_void"),
    "py_dealloc_thread_condition": (("c_ptr",), "c_void"),
    "py_dealloc_thread_semaphore": (("c_ptr",), "c_void"),
    "py_dealloc_thread_thread": (("c_ptr",), "c_void"),
    "py_dealloc_generic": (("c_ptr",), "c_void"),
    # Allocator queries behind the primary tracked-object index.
    "pcc_allocator_object_side_slot": (("c_ptr", "c_int64"), "c_ptr"),
    "pcc_allocator_granule_object_slot": (("c_ptr",), "c_ptr"),
    "pcc_gc_free_watch_begin": (("c_ptr", "c_ptr"), "c_void"),
    "pcc_gc_free_watch_end": (("c_ptr",), "c_int64"),
    # Stack-region sharded hot statistics owned by root operations.
    "pcc_gc_metric_shard": ((), "c_int64"),
    "pcc_gc_metric_pin_balance": ((), "c_int64"),
    "pcc_gc_metric_allocation_count": ((), "c_int64"),
    "pcc_gc_granule_span": (("c_ptr",), "c_ptr"),
    # A list transaction's lock (py_list): its container lock on GC0.
    "pcc_list_lock": (("c_ptr",), "c_void"),
    "pcc_list_unlock": (("c_ptr",), "c_void"),
    }


def _cross_object_signatures_part_12():
    # Additional frame-registry and allocator ABIs.
    return {
    "malloc_usable_size": (("c_ptr",), "c_int64"),
    "pcc_gc_deferred_free_counter": (("c_int64",), "c_int64"),
    "pcc_gc_gray_worklist_unregister": ((), "c_void"),
    "pcc_thread_is_running": ((), "c_int64"),
    "pcc_gc_backend3_enqueue_promotion_owner": (("c_ptr",), "c_void"),
    "py_dealloc_int": (("c_ptr",), "c_void"),
    "pcc_gc_note_frame_enter_checked": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_allocator_object_cells_enumerate": (("c_ptr", "c_int64", "c_int64"), "c_int64"),
    "pcc_gc_managed_pointer_index_enumerate": (("c_ptr", "c_int64", "c_int64"), "c_int64"),
    "pcc_gc_tracked_materialize": ((), "c_int64"),
    "pcc_gc_tracked_dematerialize": (("c_int64",), "c_void"),
    "pcc_gc_tracking_enter_flag_mode": ((), "c_void"),
    "pcc_gc_tracked_count_flush": ((), "c_void"),
    "pcc_gc_fix_backend": ((), "c_void"),
    # Full collection of the fused collector in bounded stops.
    "pcc_allocator_object_cells_enumerate_slice": (
        ("c_ptr", "c_int64", "c_int64", "c_int64", "c_ptr", "c_int64"),
        "c_int64",
    ),
    "pcc_gc_managed_pointer_index_enumerate_slice": (
        ("c_ptr", "c_int64", "c_int64", "c_int64", "c_ptr", "c_int64"),
        "c_int64",
    ),
    "pcc_gc_backend0_full_abort": ((), "c_void"),
    "pcc_gc_middle_drop": ((), "c_void"),
    # The sieve before the verdict of a young collection.
    "pcc_gc_middle_note": (("c_ptr",), "c_void"),
    "pcc_gc_materialize_one": (("c_ptr",), "c_int64"),
    "pcc_gc_young_sieve": (("c_int64", "c_int64"), "c_int64"),
    "pcc_gc_backend0_full_mark": (("c_ptr",), "c_void"),
    "pcc_gc_backend0_mark_runtime_roots": ((), "c_void"),
    "pcc_gc_young_log_note": (("c_ptr",), "c_void"),
    "pcc_gc_young_log_thread_exit": ((), "c_void"),
    "pcc_gc_tracked_shard_index": (("c_ptr",), "c_int64"),
    "pcc_gc_tracked_shard_lock": (("c_int64",), "c_void"),
    "pcc_gc_tracked_shard_unlock": (("c_int64",), "c_void"),
    "pcc_allocator_lock_acquire": ((), "c_void"),
    "pcc_allocator_lock_release": ((), "c_void"),
    "pcc_thread_detach": (("c_ptr",), "c_void"),
    # Graph-wait signatures.
    "pcc_py_gc_minor_graph_lock_for": (("c_int64",), "c_void"),
    "pcc_gc_record_graph_lock_wait": (("c_int64", "c_int64", "c_int64"), "c_void"),
    "pcc_thread_graph_lock_acquire_for": (("c_ptr", "c_int64"), "c_void"),
    # Additional graph-wait signatures.
    }




def _cross_object_signatures_part_13():
    return {
        "py_weakref_invalidate_gc0_candidates": ((), "c_int64"),
        "py_weakref_clear_gc0_candidates": ((), "c_int64"),
        "py_weakref_clear_gc0_candidates_open": ((), "c_int64"),
        "pcc_gc_backend0_is_weak_candidate": (("c_ptr",), "c_int64"),
        'pcc_gc_shade_gray_atomic': (('c_ptr', 'c_int64'), 'c_void'),
        'pcc_container_lock': (('c_ptr',), 'c_void'),
        'pcc_container_unlock': (('c_ptr',), 'c_void'),
        'pcc_gc_object_index_write_begin': ((), 'c_int64'),
        'pcc_gc_object_index_write_end': (('c_int64',), 'c_void'),
        'pcc_gc_metric_store_count': ((), 'c_int64'),
        "pcc_gc_dealloc_typed": (("c_ptr", "c_int64"), "c_void"),
    'pcc_gc_note_frame_leave_local': (("c_ptr",), "c_void"),
    'pcc_thread_local_root_arena_get': ((), 'c_ptr'),
    'pcc_thread_local_root_arena_set': (('c_ptr',), 'c_void'),
    'pcc_thread_local_root_slots_stopped': ((), 'c_int64'),
    'pcc_gc_local_frame_find': (('c_ptr', 'c_ptr', 'c_int64'), 'c_ptr'),
    'pcc_gc_local_frame_take': (('c_ptr',), 'c_ptr'),
    'pcc_gc_local_frame_enter': (('c_ptr', 'c_ptr', 'c_int64', 'c_int64', 'c_int64'), 'c_int64'),
    'pcc_gc_local_frame_leave': (('c_ptr', 'c_int64'), 'c_int64'),
    'pcc_gc_local_frame_contains': (('c_ptr', 'c_ptr'), 'c_int64'),
    'pcc_gc_local_frame_visit_stopped': (('c_ptr', 'c_ptr', 'c_ptr', 'c_int64'), 'c_int64'),
    'pcc_gc_local_frame_slot_count': (('c_ptr',), 'c_int64'),
    'pcc_gc_local_frame_destroy': (('c_ptr',), 'c_void'),
    'pcc_gc_note_frame_enter_local_checked': (('c_ptr', 'c_ptr'), 'c_int64'),
    'pcc_gc_frame_enter_local_mode': (('c_ptr', 'c_ptr', 'c_int64'), 'c_void'),
    'pcc_gc_frame_leave_local_mode': (('c_ptr', 'c_int64'), 'c_void'),
    'pcc_gc_frame_enter_local': (('c_ptr', 'c_ptr'), 'c_void'),
    'pcc_gc_frame_leave_local': (('c_ptr',), 'c_void'),
    'pcc_gc_frame_enter_local_mapped': (('c_ptr', 'c_ptr'), 'c_void'),
    'pcc_gc_frame_leave_local_mapped': (('c_ptr',), 'c_void'),
    'pcc_gc_frame_enter_lifo_local': (('c_ptr', 'c_ptr'), 'c_void'),
    'pcc_gc_frame_leave_lifo_local': (('c_ptr',), 'c_void'),
    'pcc_gc_frame_enter_lifo_local_mapped': (('c_ptr', 'c_ptr'), 'c_void'),
    'pcc_gc_frame_leave_lifo_local_mapped': (('c_ptr',), 'c_void'),
    }


def _cross_object_signatures_part_14():
    return {
    "pcc_gc_page_mark_test": (("c_ptr",), "c_int64"),
    "pcc_gc_object_is_black": (("c_ptr", "c_int64"), "c_int64"),
    "pcc_gc_page_mark_set": (("c_ptr",), "c_int64"),
    "pcc_allocator_object_cell_span": (("c_ptr",), "c_ptr"),
    "pcc_allocator_object_cell_number": (("c_ptr", "c_ptr"), "c_int64"),
    "pcc_allocator_record_span_page": (("c_ptr",), "c_ptr"),
    "pcc_allocator_record_span_mark_words": (("c_ptr",), "c_int64"),
        "pcc_gc_alloc_stage_drain_locked": ((), "c_int64"),
        "pcc_gc_alloc_stage_thread_exit": ((), "c_void"),
    }


def _cross_object_signatures_part_15():
    return {
    "pcc_process_main_boundary": ((), "c_ptr"),
    "pcc_process_call_main": (("c_ptr", "c_int64", "c_ptr", "c_ptr", "c_ptr"), "c_int64"),
    # GC4 evacuates object slabs (freestanding_gc_relocation_selector).
    # Allocation debt is published per thread in batches.
    # Live bytes are published per thread in batches.
    "pcc_gc_live_bytes_note": (("c_int64",), "c_void"),
    "pcc_gc_live_bytes_flush": ((), "c_void"),
    # A started thread frees its attribute and method tables when it exits.
    "py_class_thread_exit": ((), "c_void"),
    "py_class_special_thread_exit": ((), "c_void"),
    # A registered thread keeps its exception root until it unregisters.
    "py_tls_exc_retire_root": ((), "c_void"),
    # A started thread keeps emptied scheduler-root nodes until it exits.
    "pcc_gc_scheduler_root_tls_cache_drain": ((), "c_void"),
    "pcc_thread_exit_unregisters": ((), "c_int64"),
    # A count-free mark's finish lists its candidates for the sweep.
    # Its sweep clears a candidate whose weak refs are already settled.
    # Collectors run finalizers and weak callbacks with the world running.
    "pcc_thread_world_release_held": ((), "c_int64"),
    "pcc_thread_world_reacquire_held": (("c_int64",), "c_void"),
    "py_user_del_pending": (("c_ptr",), "c_int64"),
    "py_gen_finalize_pending": (("c_ptr",), "c_int64"),
    # Extension objects' tp_finalize runs in that same window.
    "pcc_capi_cext_finalize_pending": (("c_ptr",), "c_int64"),
    "pcc_capi_cext_clear_pending": (("c_ptr",), "c_int64"),
    "pcc_capi_clear_cext_object": (("c_ptr",), "c_int64"),
    "pcc_gc_backend0_cext_edge_mode": (("c_int64",), "c_int64"),

    "pcc_capi_finalize_cext_object": (("c_ptr",), "c_int64"),
    "py_weakref_queue_gc0_batch": (("c_ptr", "c_ptr", "c_int64"), "c_int64"),
    "py_weakref_run_queued_callbacks": (("c_ptr", "c_int64"), "c_void"),
    # The concurrent sweep hands the graph lock to a queued mutator at once.
    # A mark's finish reads a walked record's bit through its span and cell.
    }


FREESTANDING_GC_CROSS_OBJECT_SIGNATURES: dict[
    str, tuple[tuple[str, ...], str]
] = _cross_object_signatures_part_0()
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_1())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_2())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_3())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_4())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_5())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_6())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_7())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_8())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_9())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_10())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_11())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_12())


FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_13())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_14())
FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.update(_cross_object_signatures_part_15())
def is_freestanding_gc_cross_object_runtime_import(
    symbol: str, parameters_source: str, return_source: str
) -> bool:
    """Validate one exact raw ABI call between freestanding GC objects."""
    source_signature = FREESTANDING_GC_CROSS_OBJECT_SIGNATURES.get(symbol)
    if source_signature is None:
        return False
    source_parameter_types, source_return_type = source_signature
    expected_parameters_source = "(" + ",".join(source_parameter_types)
    if len(source_parameter_types) == 1:
        expected_parameters_source += ","
    expected_parameters_source += ")"
    return (
        parameters_source == expected_parameters_source
        and return_source == source_return_type
    )


RUNTIME_MUTABLE_GLOBALS = frozenset(
    {
        "pcc_thread_stop_requested",
        "pcc_gc_gray_worklist_flush_requested",
        "pcc_gc_backend4_auto_step_pending",
        "pcc_gc_list_container_mode",
        "py_func_code_class_cache",
        "pcc_builtin_function_cache",
    }
)


# Entries whose whole effect the one collector fixes: reference counting with
# the cycle collector (docs/architecture/04-runtime-and-gc.md, "Selection").
# It moves nothing, has no store or load barrier, and finds an object a stack
# slot holds through the object's count, so it registers no frame. Direct call
# records publish the effect (pcc/ir/ir.py, DIRECT_ANSWER_*); the
# fused-protocol pass does the same for IR text.
_DIRECT_ANSWERS = (
    ("pcc_gc_frame_enter", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_enter_lifo", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_enter_local", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_enter_lifo_local", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_enter_mapped", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_enter_lifo_mapped", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_enter_local_mapped", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_enter_lifo_local_mapped", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_leave", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_leave_lifo", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_leave_local", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_leave_lifo_local", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_leave_mapped", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_leave_lifo_mapped", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_leave_local_mapped", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_frame_leave_lifo_local_mapped", ir.DIRECT_ANSWER_NOTHING),
    ("pcc_gc_resolve_owned_ptr", ir.DIRECT_ANSWER_ARGUMENT),
    ("pcc_gc_load_ptr", ir.DIRECT_ANSWER_LOAD_SLOT),
    ("pcc_gc_load_borrowed_ptr", ir.DIRECT_ANSWER_LOAD_SLOT),
    ("pcc_gc_store_return_root", ir.DIRECT_ANSWER_STORE_SLOT),
    ("pcc_gc_temp_root_enter_fresh", ir.DIRECT_ANSWER_STORE_SLOT),
    ("pcc_gc_temp_root_leave_fresh", ir.DIRECT_ANSWER_CLEAR_SLOT),
    ("pcc_gc_take_slot", ir.DIRECT_ANSWER_TAKE_SLOT),
)


def declare_runtime(module: ir.Module) -> dict[str, ir.Function]:
    """Declare all runtime library functions in ``module``.

    Returns a mapping ``name -> ir.Function`` for every entry in
    :data:`RUNTIME_SIGNATURES`. Declarations are idempotent: calling
    twice on the same module returns the same ``ir.Function`` objects.

    The returned dict intentionally only contains functions. To fetch a
    runtime global (``py_None`` etc.), call :func:`declare_runtime_global`.
    """
    # Explicit owned-runtime ABI opt-in. The self backend preserves the IR
    # root calls for precise maps, then may expand their proven short paths.
    # A standalone C declaration of a similarly named symbol has no such promise.
    marker_name = "__pcc_owned_gc_short_paths_v1"
    if module.globals.get(marker_name) is None:
        marker = ir.GlobalVariable(module, _I8, name=marker_name)
        marker.linkage = "internal"
        marker.global_constant = True
        marker.initializer = ir.Constant(_I8, 1)
    funcs: dict[str, ir.Function] = {}
    for item in RUNTIME_SIGNATURES.items():
        name = item[0]
        sig = item[1]
        ret_ty = sig[0]
        param_tys = sig[1]
        var_arg = sig[2]
        existing = module.globals.get(name)
        if existing is not None and isinstance(existing, ir.Function):
            funcs[name] = existing
            continue
        fnty = ir.FunctionType(ret_ty, param_tys, var_arg=var_arg)
        fn = ir.Function(module, fnty, name=name)
        fn.linkage = "external"
        _apply_runtime_function_attrs(fn, name)
        funcs[name] = fn
    for name, answer in _DIRECT_ANSWERS:
        funcs[name].direct_answer = answer
    for name in _SITE_KEEPERS:
        funcs[name].site_twin = funcs[name + "_at"]
    return funcs


def fit_runtime_calls(funcs: dict[str, ir.Function], triple: str) -> None:
    """Choose the calls that differ between targets, once the module has its own."""
    # AArch64 Darwin has the short ways of a root store at the call
    # (self_backend_aarch64_gc_calls.py), a store of NULL included.
    funcs["pcc_gc_store_root"].null_twin = None if is_aarch64_darwin_triple(triple) else funcs["pcc_gc_clear_root"]


# Entries for ``value.name`` that keep the record of the class at the call
# (pcc/runtime/py/py_class.py, "A site is a place"), as ``<entry>_at``.
_SITE_KEEPERS = (
    "py_obj_getattr", "py_obj_load_method", "py_obj_setattr", "py_obj_method_has_native_entry",
)


def _apply_runtime_function_attrs(fn: ir.Function, name: str) -> None:
    attr_set = RUNTIME_FUNCTION_ATTRS.get(name)
    if not attr_set:
        return
    fa = getattr(fn, "attributes", None)
    if fa is None:
        return
    # NOTE: avoid ``fa.add(attr)`` — pcc-py codegen mis-dispatches the
    # ``.add`` method as ``py_set_add`` regardless of receiver type,
    # which crashes against ``FunctionAttributes._attrs`` (a list).
    # See docs/investigations/pcc1-stage2-runtime-abi-set-segfault.md.
    bag = fa._attrs
    for attr in sorted(attr_set):
        try:
            if attr not in bag:
                bag.append(attr)
        except ValueError:
            # Two run modes for this code path:
            #
            # * Host CPython + llvmlite 0.46+: AttributeSet.add has a
            #   whitelist that lags LLVM upstream and rejects e.g.
            #   `willreturn`. The previous workaround was
            #   ``set.add(fn_attrs, attr)`` — an unbound-method-call
            #   that bypassed the wrapper via MRO. This pattern can't
            #   be lowered natively by pcc's codegen, so when pcc
            #   self-compiles runtime_abi.py the call site routes
            #   through libpython (py_cpy_*), which in turn fails the
            #   no-libpython detector and blocks the self-compile
            #   tests in tests/test_py_multi_file_bootstrap_shim.py.
            #
            # * pcc-compiled binary using pcc.ir.ir: the local
            #   FunctionAttributes.add (ir.py:972) has no whitelist
            #   and never raises, so this except branch is dead code
            #   — there is no whitelist to bypass.
            #
            # Trade-off: silently dropping the attribute under host
            # CPython loses a perf hint (e.g. willreturn → ADCE may
            # leave a few `py_err_occurred` checks in place that P-7
            # would have eliminated). Other attributes in the same
            # set (readnone, readonly, nounwind) are accepted by
            # llvmlite directly, so they still take effect. Net cost
            # is a small perf miss; net benefit is that pcc can
            # self-compile this module without a libpython link.
            pass


def declare_runtime_global(module: ir.Module, name: str) -> ir.GlobalVariable:
    """Declare (or fetch) one of the runtime's extern constant globals.

    Raises :class:`KeyError` if ``name`` is not a known runtime global.
    """
    if name not in RUNTIME_GLOBALS:
        raise KeyError(f"unknown runtime global: {name!r}")
    existing = module.globals.get(name)
    if existing is not None and isinstance(existing, ir.GlobalVariable):
        return existing
    gv = ir.GlobalVariable(module, RUNTIME_GLOBALS[name], name=name)
    gv.linkage = "external"
    gv.global_constant = name not in RUNTIME_MUTABLE_GLOBALS
    return gv


__all__ = [
    "FREESTANDING_GC_CROSS_OBJECT_SIGNATURES",
    "FREESTANDING_GC_I32_GLOBALS",
    "FREESTANDING_GC_I64_GLOBALS",
    "FREESTANDING_GC_PTR_GLOBALS",
    "FREESTANDING_GC_RUNTIME_GLOBALS",
    "FREESTANDING_GC_THREAD_LOCAL_GLOBALS",
    "is_freestanding_gc_runtime_global",
    "RUNTIME_SIGNATURES",
    "RUNTIME_FUNCTION_ATTRS",
    "RUNTIME_GLOBALS",
    "declare_runtime",
    "declare_runtime_global",
]
