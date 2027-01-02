"""Shared packed call classification for self-backend analyses."""

from __future__ import annotations


CALL_FLAG_INDIRECT = 1
CALL_FLAG_VARARG = 2
CALL_FLAG_FRAME_ENTER = 4
CALL_FLAG_FRAME_LEAVE = 8
CALL_FLAG_LLVM_INTRINSIC = 16
CALL_FLAG_EXCEPTION_POLL = 32
CALL_FLAG_CONTINUATION = 64
CALL_FLAG_LOOP_SAFEPOINT = 128
# `musttail call`: the call leaves the frame, or the function is refused.
CALL_FLAG_REQUIRED_TAIL = 256

CALL_FLAG_FRAME_PROTOCOL = CALL_FLAG_FRAME_ENTER | CALL_FLAG_FRAME_LEAVE

# The ``_mapped`` entries register a stack frame only when no precise stack
# walk roots it; for planning they are the same enter/leave protocol.
_FRAME_ENTER_CALLEES = frozenset((
    "pcc_gc_frame_enter", "pcc_gc_frame_enter_lifo",
    "pcc_gc_frame_enter_mapped", "pcc_gc_frame_enter_lifo_mapped",
    "pcc_gc_frame_enter_local", "pcc_gc_frame_enter_lifo_local",
    "pcc_gc_frame_enter_local_mapped", "pcc_gc_frame_enter_lifo_local_mapped",
))
_FRAME_LEAVE_CALLEES = frozenset((
    "pcc_gc_frame_leave", "pcc_gc_frame_leave_lifo",
    "pcc_gc_frame_leave_mapped", "pcc_gc_frame_leave_lifo_mapped",
    "pcc_gc_frame_leave_local", "pcc_gc_frame_leave_lifo_local",
    "pcc_gc_frame_leave_local_mapped", "pcc_gc_frame_leave_lifo_local_mapped",
))
CALL_FLAG_STACKMAP_SKIP = CALL_FLAG_FRAME_PROTOCOL | CALL_FLAG_LLVM_INTRINSIC

# Runtime entries that run no Python code, so nothing can ask for the line of
# the frame that calls them. Those that drop a reference can start a finalizer;
# its caller's line is then the last one stored. A name left out costs a store.
_PYTHON_FREE_PREFIXES = (
    "pcc_gc_", "py_cleanup_", "py_handled_", "py_gen_frame_", "pcc_thread_safepoint",
    "pcc_slot_call_status_report", "llvm.",
)
_PYTHON_FREE_CALLEES = frozenset((
    "py_err_occurred", "py_current_exception", "py_clear_exception", "py_tls_exc_swap_slot",
    "py_exc_new", "py_exc_new_with_value", "py_exc_matches", "py_exc_match_handler",
    "py_exc_builtin_class", "py_exc_set_cause", "py_exc_set_context",
    "py_exc_set_implicit_context_slots", "py_exc_append_current_frame",
    "py_exc_append_frame_carets", "py_exc_handled_current", "py_subs_exc_cache_slot",
    "py_raise", "py_raise_owned", "py_raise_module_not_found",
    "py_incref", "py_decref", "py_obj_type_tag", "py_type_builtin", "py_builtin_type_for_tag",
    "py_int_add", "py_int_sub", "py_int_mul", "py_int_neg", "py_int_floordiv", "py_int_mod",
    "py_int_and", "py_int_or", "py_int_xor", "py_int_shl", "py_int_shr", "py_int_pow",
    "py_int_cmp", "py_int_compare", "py_int_f64_cmp", "py_int_from_i64", "py_int_from_cstr",
    "py_int_to_i64", "py_int_to_i64_lane", "py_int_to_i64_checked", "py_int_value_i64",
    "py_bool_from_bit", "py_float_from_f64", "py_float_value_of", "py_float_store_local",
    "py_float_update_local", "pcc_attr_borrow_alone", "pcc_field_borrow_alone", "pcc_item_borrow_alone",
    "pcc_attr_float_write_over", "pcc_field_float_write_over", "pcc_item_float_write_over",
    "py_str_new", "py_str_len", "py_str_byte_len", "py_str_eq", "py_str_concat", "py_str_concat_parts",
    "py_str_check",
    "py_str_char_at_byte", "py_str_codepoint_at", "py_str_startswith", "py_str_endswith",
    "py_tuple_new", "py_tuple_set_item", "py_tuple_get", "py_tuple_get_known", "py_tuple_len",
    "py_tuple_from_owned_roots", "py_tuple_from_static_items", "py_tuple_of_values", "py_unpack_into_roots",
    "py_list_new", "py_list_append", "pcc_list_append_take", "py_list_append_from_slots",
    "py_list_append_fresh_native_instance", "py_list_get", "py_list_get_i64",
    "py_list_get_i64_nonnegative", "py_list_get_for_frame", "py_list_loop_i64",
    "py_list_loop_item", "py_list_len", "py_list_set", "py_list_set_from_owned_root",
    "py_list_from_owned_roots", "py_list_from_static_items", "py_list_of_values",
    "py_dict_new", "py_dict_new_presized", "py_dict_watch_check", "py_dict_entries_used",
    "py_dict_entry_key_at", "py_dict_entry_value_at", "py_instance_new", "py_instance_set_field",
    "py_gen_set_state", "py_gen_state", "py_gen_set_done", "py_gen_is_done", "py_gen_take_send",
))


# Runtime predicates that answer 0 and change nothing while an eight-byte word
# of a global is 0: the callee, the global and the byte where the word starts.
# pcc.proof.pending_exception shows it for each one.
ZERO_WHILE_CLEAR = {"py_err_occurred": ("py_exc_pending_threads", 192)}

# Runtime predicates that answer whether an eight-byte thread-local of the
# runtime is not 0, and change nothing (pcc.proof.pending_exception). Where the
# code reaches a thread-local of the program in one instruction it reads that
# word and calls nothing.
IS_THREAD_WORD_SET = {"py_err_occurred": "py_tls_current_exc_storage"}

# What a compiled function does as it starts and as it ends: it links a record
# of its frame into its thread's state, counts itself, and undoes both
# (py_recursion_runtime.py). Where the code reaches a thread-local of the
# program in one instruction it does that itself and calls the runtime only
# when the count has reached the limit (pcc.proof.frame_entry).
FRAME_ENTER = "py_recursion_enter"
FRAME_LEAVE = "py_recursion_leave"
FRAME_STATE = "pcc_py_frame_state"
FRAME_TOP, FRAME_DEPTH = 0, 8
FRAME_LIMIT = "pcc_py_recursion_entry_limit"
RECORD_LINE, RECORD_BACK, RECORD_CODE = 0, 8, 16


def callee_may_run_python(callee: str) -> bool:
    """Whether a direct call of ``callee`` can run Python code."""
    if callee in _PYTHON_FREE_CALLEES:
        return False
    for prefix in _PYTHON_FREE_PREFIXES:
        if callee.startswith(prefix):
            # A collection the program asks for runs finalizers there.
            return callee == "pcc_gc_collect"
    return True


def classify_call_flags(
    callee: str,
    is_indirect: bool,
    is_vararg: bool,
) -> int:
    """Classify one parsed call while its callee spelling is already hot."""

    flags = (
        (CALL_FLAG_INDIRECT if is_indirect else 0)
        | (CALL_FLAG_VARARG if is_vararg else 0)
    )
    if is_indirect:
        return flags
    if callee.startswith("pcc_gc_frame_enter") and callee in _FRAME_ENTER_CALLEES:
        return flags | CALL_FLAG_FRAME_ENTER
    if callee.startswith("pcc_gc_frame_leave") and callee in _FRAME_LEAVE_CALLEES:
        return flags | CALL_FLAG_FRAME_LEAVE
    if callee.startswith("llvm."):
        return flags | CALL_FLAG_LLVM_INTRINSIC
    if callee == "py_err_occurred":
        return flags | CALL_FLAG_EXCEPTION_POLL
    if (
        "continuation" in callee
        or "__gen_resume" in callee
        or "__vthread_resume" in callee
    ):
        return flags | CALL_FLAG_CONTINUATION
    if (
        callee == "pcc_thread_safepoint"
        or callee == "pcc_thread_safepoint_gate"
        or callee == "pcc_thread_safepoint_turn"
        or callee == "pcc_gc_safepoint"
    ):
        return flags | CALL_FLAG_LOOP_SAFEPOINT
    return flags


__all__ = [
    "IS_THREAD_WORD_SET",
    "FRAME_ENTER", "FRAME_LEAVE", "FRAME_STATE", "FRAME_TOP", "FRAME_DEPTH", "FRAME_LIMIT",
    "RECORD_LINE", "RECORD_BACK", "RECORD_CODE",
    "ZERO_WHILE_CLEAR",
    "CALL_FLAG_CONTINUATION",
    "CALL_FLAG_EXCEPTION_POLL",
    "CALL_FLAG_FRAME_ENTER",
    "CALL_FLAG_FRAME_LEAVE",
    "CALL_FLAG_FRAME_PROTOCOL",
    "CALL_FLAG_INDIRECT",
    "CALL_FLAG_LLVM_INTRINSIC",
    "CALL_FLAG_LOOP_SAFEPOINT",
    "CALL_FLAG_REQUIRED_TAIL",
    "CALL_FLAG_STACKMAP_SKIP",
    "CALL_FLAG_VARARG",
    "callee_may_run_python",
    "classify_call_flags",
]
