"""pcc-Python owners for the no-libpython C-API exception surface.

This module replaces the removed C file py_capi_shim.c block that defined the PyExc_*
singleton data symbols, the exception-tag mapping, every PyErr_* error
function, and the printf-style message formatter shared with
PyUnicode_FromFormat.  It is a semantic pcc-Python module (PY_MODULES), not
a freestanding one: it consumes the managed exception, class, str, and
refcount ABIs and performs raw layout reads only for the fixed
PyExceptionObject/PyObjectHeader fields.

Owned surface (stable C ABI names):

  data:  PyExc_* singleton tokens, Py_Ellipsis
  funcs: pcc_capi_exception_tag, pcc_capi_exception_class,
         PyErr_SetString, PyErr_SetNone, PyErr_SetObject, PyErr_NoMemory,
         PyErr_BadInternalCall, PyErr_Occurred, PyErr_Clear,
         PyErr_GivenExceptionMatches, PyErr_ExceptionMatches, PyErr_Fetch,
         PyErr_Restore, PyErr_GetRaisedException, PyErr_SetRaisedException,
         PyErr_GetHandledException, PyErr_SetHandledException,
         PyErr_GetExcInfo, PyErr_SetExcInfo, PyTraceBack_Here,
         PyErr_NewException, PyErr_WarnEx, PyErr_WarnFormat,
         PyErr_WriteUnraisable, PyErr_Print, PyErr_PrintEx, PyErr_CheckSignals,
         PyErr_Format, PyErr_FormatV, PyErr_NormalizeException,
         PyUnicode_FromFormat, PyUnicode_FromFormatV

The errno-driven pair PyErr_SetFromErrno / PyErr_SetFromErrnoWithFilenameObject
is owned by py_capi_misc_runtime; freestanding_errno owns native thread errno
and target-specific message formatting without a production C helper.

Public object type tags come from the generated ``py_abi_constants`` module.
Exception-table codes and exception-object payload layout remain owned here:
  PY_EXC_BASE = 0 ... PY_EXC_MODULENOTFOUNDERROR = 21 (py_runtime.h enum)
  PyExceptionObject.exc_class lives at offset 16.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_CLASS, PY_TYPE_DICT, PY_TYPE_EXC, PY_TYPE_STR, PY_TYPE_TUPLE

from pcc.extern import (
    c_abi_typed_export,
    c_abi_variadic_export,
    c_double,
    c_int32,
    c_int64,
    c_ptr,
    c_void,
    extern,
)
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_store_i32,
    cstr,
    define_global_i32,
    define_global_i64_array,
    define_global_ptr_array,
    define_global_ptr_null,
    define_global_ptr_to_global,
    free,
    global_load_ptr,
    global_addr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    load_i8,
    malloc,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i8,
    store_ptr,
    strlen,
    unsigned_div_i64,
    unsigned_greater_i64,
    unsigned_rem_i64,
    va_arg_f64,
    va_arg_i32,
    va_arg_i64,
    va_arg_ptr,
    va_arg_u32,
    va_cursor,
    va_end,
    va_start,
    wrapping_mul_i64,
    write,
    target_sys_platform,
)

pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
pcc_capi_type_to_value_new = extern("pcc_capi_type_to_value_new", (c_ptr,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
pcc_capi_exception_type = extern("pcc_capi_exception_type", (c_ptr,), c_ptr)
pcc_capi_exception_is_class = extern("pcc_capi_exception_is_class", (c_ptr,), c_int64)
pcc_capi_exception_matches = extern("pcc_capi_exception_matches", (c_ptr, c_ptr), c_int64)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
define_global_i32("pcc_capi_unicode_string_owned_map", 1)
py_unicode_decode_error_normalize = extern("py_unicode_decode_error_normalize", (c_ptr,), c_ptr)
py_unicode_encode_error_normalize = extern("py_unicode_encode_error_normalize", (c_ptr,), c_ptr)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
pcc_capi_class_type_owner = extern("pcc_capi_class_type_owner", (c_ptr,), c_ptr)
pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_err_report_ignored = extern("py_err_report_ignored", (c_ptr, c_ptr, c_ptr), c_void)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_handled_context_set = extern("py_handled_context_set", (c_ptr,), c_void)
py_exc_handled_current = extern("py_exc_handled_current", (), c_ptr)
py_exc_traceback_object = extern("py_exc_traceback_object", (c_ptr,), c_ptr)
py_exc_prepend_frame = extern("py_exc_prepend_frame", (c_ptr,), c_int64)
py_exc_state = extern("py_exc_state", (c_ptr,), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
PyException_GetTraceback = extern("PyException_GetTraceback", (c_ptr,), c_ptr)
PyException_SetTraceback = extern("PyException_SetTraceback", (c_ptr, c_ptr), c_int32)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_cleanup_one_root_preserving_exception = extern("py_cleanup_one_root_preserving_exception", (c_ptr,), c_void)
py_err_print = extern("py_err_print", (c_int64,), c_void)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_class_new = extern("py_class_new", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_mark_exception_subclass = extern("py_class_mark_exception_subclass", (c_ptr,), c_void)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_dict_entries_used = extern("py_dict_entries_used", (c_ptr,), c_int64)
py_dict_entry_key_at = extern("py_dict_entry_key_at", (c_ptr, c_int64), c_ptr)
py_dict_entry_value_at = extern("py_dict_entry_value_at", (c_ptr, c_int64), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_stdio_format_float_raw = extern(
    "pcc_stdio_format_float_raw",
    (c_ptr, c_double, c_int64, c_int64, c_int64, c_int64, c_int64),
    c_int64,
)
pcc_stdio_float_raw_capacity = extern(
    "pcc_stdio_float_raw_capacity", (c_int64,), c_int64
)

# --- PyExc_* singleton data symbols -------------------------------------
# Early error handling can identify exceptions before the builtin class
# cache exists. The loader publishes the canonical classes before foreign
# code can retain these pointers or store them in a Python container.
define_global_i32("pcc_capi_value_error_sentinel", 0)
define_global_i32("pcc_capi_type_error_sentinel", 0)
define_global_i32("pcc_capi_runtime_error_sentinel", 0)
define_global_i32("pcc_capi_key_error_sentinel", 0)
define_global_i32("pcc_capi_index_error_sentinel", 0)
define_global_i32("pcc_capi_attribute_error_sentinel", 0)
define_global_i32("pcc_capi_memory_error_sentinel", 0)
define_global_i32("pcc_capi_overflow_error_sentinel", 0)
define_global_i32("pcc_capi_system_error_sentinel", 0)
define_global_i32("pcc_capi_name_error_sentinel", 0)
define_global_i32("pcc_capi_unbound_local_error_sentinel", 0)
define_global_i32("pcc_capi_generator_exit_sentinel", 0)
define_global_i32("pcc_capi_notimplemented_error_sentinel", 0)
define_global_i32("pcc_capi_base_exception_sentinel", 0)
define_global_i32("pcc_capi_exception_sentinel", 0)
define_global_i32("pcc_capi_arithmetic_error_sentinel", 0)
define_global_i32("pcc_capi_lookup_error_sentinel", 0)
define_global_i32("pcc_capi_os_error_sentinel", 0)
define_global_i32("pcc_capi_assertion_error_sentinel", 0)
define_global_i32("pcc_capi_stop_iteration_sentinel", 0)
define_global_i32("pcc_capi_stop_async_iteration_sentinel", 0)
define_global_i32("pcc_capi_zero_division_error_sentinel", 0)
define_global_i32("pcc_capi_reference_error_sentinel", 0)
define_global_i32("pcc_capi_buffer_error_sentinel", 0)
define_global_i32("pcc_capi_import_error_sentinel", 0)
define_global_i32("pcc_capi_module_not_found_error_sentinel", 0)
define_global_i32("pcc_capi_import_warning_sentinel", 0)
define_global_i32("pcc_capi_floating_point_error_sentinel", 0)
define_global_i32("pcc_capi_recursion_error_sentinel", 0)
define_global_i32("pcc_capi_unicode_decode_error_sentinel", 0)
define_global_i32("pcc_capi_unicode_encode_error_sentinel", 0)
define_global_i32("pcc_capi_unicode_error_sentinel", 0)
define_global_i32("pcc_capi_warning_sentinel", 0)
define_global_i32("pcc_capi_user_warning_sentinel", 0)
define_global_i32("pcc_capi_runtime_warning_sentinel", 0)
define_global_i32("pcc_capi_deprecation_warning_sentinel", 0)
define_global_i32("pcc_capi_future_warning_sentinel", 0)
define_global_i32("pcc_capi_pending_deprecation_warning_sentinel", 0)
define_global_i32("pcc_capi_syntax_warning_sentinel", 0)
define_global_i32("pcc_capi_unicode_warning_sentinel", 0)
define_global_i32("pcc_capi_bytes_warning_sentinel", 0)
define_global_i32("pcc_capi_encoding_warning_sentinel", 0)
define_global_i32("pcc_capi_resource_warning_sentinel", 0)
define_global_i32("pcc_capi_file_not_found_error_sentinel", 0)
define_global_i32("pcc_capi_file_exists_error_sentinel", 0)
define_global_i32("pcc_capi_permission_error_sentinel", 0)
define_global_i32("pcc_capi_is_a_directory_error_sentinel", 0)
define_global_i32("pcc_capi_not_a_directory_error_sentinel", 0)
define_global_i32("pcc_capi_process_lookup_error_sentinel", 0)
define_global_i32("pcc_capi_child_process_error_sentinel", 0)
define_global_i32("pcc_capi_timeout_error_sentinel", 0)
define_global_i32("pcc_capi_interrupted_error_sentinel", 0)
define_global_i32("pcc_capi_blocking_io_error_sentinel", 0)
define_global_i32("pcc_capi_connection_error_sentinel", 0)
define_global_i32("pcc_capi_broken_pipe_error_sentinel", 0)
define_global_i32("pcc_capi_connection_aborted_error_sentinel", 0)
define_global_i32("pcc_capi_connection_refused_error_sentinel", 0)
define_global_i32("pcc_capi_connection_reset_error_sentinel", 0)
define_global_i32("pcc_capi_syntax_error_sentinel", 0)
define_global_i32("pcc_capi_indentation_error_sentinel", 0)
define_global_i32("pcc_capi_tab_error_sentinel", 0)
define_global_i32("pcc_capi_eof_error_sentinel", 0)
define_global_i32("pcc_capi_system_exit_sentinel", 0)
define_global_i32("pcc_capi_keyboard_interrupt_sentinel", 0)
define_global_i32("pcc_capi_unicode_translate_error_sentinel", 0)
define_global_i32("pcc_capi_environment_error_sentinel", 0)

define_global_ptr_to_global("PyExc_ValueError", "pcc_capi_value_error_sentinel")
define_global_ptr_to_global("PyExc_TypeError", "pcc_capi_type_error_sentinel")
define_global_ptr_to_global("PyExc_RuntimeError", "pcc_capi_runtime_error_sentinel")
define_global_ptr_to_global("PyExc_KeyError", "pcc_capi_key_error_sentinel")
define_global_ptr_to_global("PyExc_IndexError", "pcc_capi_index_error_sentinel")
define_global_ptr_to_global("PyExc_AttributeError", "pcc_capi_attribute_error_sentinel")
define_global_ptr_to_global("PyExc_MemoryError", "pcc_capi_memory_error_sentinel")
define_global_ptr_to_global("PyExc_OverflowError", "pcc_capi_overflow_error_sentinel")
define_global_ptr_to_global("PyExc_SystemError", "pcc_capi_system_error_sentinel")
define_global_ptr_to_global("PyExc_NameError", "pcc_capi_name_error_sentinel")
define_global_ptr_to_global("PyExc_UnboundLocalError", "pcc_capi_unbound_local_error_sentinel")
define_global_ptr_to_global("PyExc_GeneratorExit", "pcc_capi_generator_exit_sentinel")
define_global_ptr_to_global("PyExc_NotImplementedError", "pcc_capi_notimplemented_error_sentinel")
define_global_ptr_to_global("PyExc_BaseException", "pcc_capi_base_exception_sentinel")
define_global_ptr_to_global("PyExc_Exception", "pcc_capi_exception_sentinel")
define_global_ptr_to_global("PyExc_ArithmeticError", "pcc_capi_arithmetic_error_sentinel")
define_global_ptr_to_global("PyExc_LookupError", "pcc_capi_lookup_error_sentinel")
define_global_ptr_to_global("PyExc_OSError", "pcc_capi_os_error_sentinel")
define_global_ptr_to_global("PyExc_IOError", "pcc_capi_os_error_sentinel")
define_global_ptr_to_global("PyExc_AssertionError", "pcc_capi_assertion_error_sentinel")
define_global_ptr_to_global("PyExc_StopIteration", "pcc_capi_stop_iteration_sentinel")
define_global_ptr_to_global("PyExc_StopAsyncIteration", "pcc_capi_stop_async_iteration_sentinel")
define_global_ptr_to_global("PyExc_ZeroDivisionError", "pcc_capi_zero_division_error_sentinel")
define_global_ptr_to_global("PyExc_ReferenceError", "pcc_capi_reference_error_sentinel")
define_global_ptr_to_global("PyExc_BufferError", "pcc_capi_buffer_error_sentinel")
define_global_ptr_to_global("PyExc_ImportError", "pcc_capi_import_error_sentinel")
define_global_ptr_to_global("PyExc_ModuleNotFoundError", "pcc_capi_module_not_found_error_sentinel")
define_global_ptr_to_global("PyExc_ImportWarning", "pcc_capi_import_warning_sentinel")
define_global_ptr_to_global("PyExc_FloatingPointError", "pcc_capi_floating_point_error_sentinel")
define_global_ptr_to_global("PyExc_RecursionError", "pcc_capi_recursion_error_sentinel")
define_global_ptr_to_global("PyExc_UnicodeDecodeError", "pcc_capi_unicode_decode_error_sentinel")
define_global_ptr_to_global("PyExc_UnicodeEncodeError", "pcc_capi_unicode_encode_error_sentinel")
define_global_ptr_to_global("PyExc_UnicodeError", "pcc_capi_unicode_error_sentinel")
define_global_ptr_to_global("PyExc_Warning", "pcc_capi_warning_sentinel")
define_global_ptr_to_global("PyExc_UserWarning", "pcc_capi_user_warning_sentinel")
define_global_ptr_to_global("PyExc_RuntimeWarning", "pcc_capi_runtime_warning_sentinel")
define_global_ptr_to_global("PyExc_DeprecationWarning", "pcc_capi_deprecation_warning_sentinel")
define_global_ptr_to_global("PyExc_FutureWarning", "pcc_capi_future_warning_sentinel")
define_global_ptr_to_global("PyExc_PendingDeprecationWarning", "pcc_capi_pending_deprecation_warning_sentinel")
define_global_ptr_to_global("PyExc_SyntaxWarning", "pcc_capi_syntax_warning_sentinel")
define_global_ptr_to_global("PyExc_UnicodeWarning", "pcc_capi_unicode_warning_sentinel")
define_global_ptr_to_global("PyExc_BytesWarning", "pcc_capi_bytes_warning_sentinel")
define_global_ptr_to_global("PyExc_EncodingWarning", "pcc_capi_encoding_warning_sentinel")
define_global_ptr_to_global("PyExc_ResourceWarning", "pcc_capi_resource_warning_sentinel")
define_global_ptr_to_global("PyExc_FileNotFoundError", "pcc_capi_file_not_found_error_sentinel")
define_global_ptr_to_global("PyExc_FileExistsError", "pcc_capi_file_exists_error_sentinel")
define_global_ptr_to_global("PyExc_PermissionError", "pcc_capi_permission_error_sentinel")
define_global_ptr_to_global("PyExc_IsADirectoryError", "pcc_capi_is_a_directory_error_sentinel")
define_global_ptr_to_global("PyExc_NotADirectoryError", "pcc_capi_not_a_directory_error_sentinel")
define_global_ptr_to_global("PyExc_ProcessLookupError", "pcc_capi_process_lookup_error_sentinel")
define_global_ptr_to_global("PyExc_ChildProcessError", "pcc_capi_child_process_error_sentinel")
define_global_ptr_to_global("PyExc_TimeoutError", "pcc_capi_timeout_error_sentinel")
define_global_ptr_to_global("PyExc_InterruptedError", "pcc_capi_interrupted_error_sentinel")
define_global_ptr_to_global("PyExc_BlockingIOError", "pcc_capi_blocking_io_error_sentinel")
define_global_ptr_to_global("PyExc_ConnectionError", "pcc_capi_connection_error_sentinel")
define_global_ptr_to_global("PyExc_BrokenPipeError", "pcc_capi_broken_pipe_error_sentinel")
define_global_ptr_to_global("PyExc_ConnectionAbortedError", "pcc_capi_connection_aborted_error_sentinel")
define_global_ptr_to_global("PyExc_ConnectionRefusedError", "pcc_capi_connection_refused_error_sentinel")
define_global_ptr_to_global("PyExc_ConnectionResetError", "pcc_capi_connection_reset_error_sentinel")
define_global_ptr_to_global("PyExc_SyntaxError", "pcc_capi_syntax_error_sentinel")
define_global_ptr_to_global("PyExc_IndentationError", "pcc_capi_indentation_error_sentinel")
define_global_ptr_to_global("PyExc_TabError", "pcc_capi_tab_error_sentinel")
define_global_ptr_to_global("PyExc_EOFError", "pcc_capi_eof_error_sentinel")
define_global_ptr_to_global("PyExc_SystemExit", "pcc_capi_system_exit_sentinel")
define_global_ptr_to_global("PyExc_KeyboardInterrupt", "pcc_capi_keyboard_interrupt_sentinel")
define_global_ptr_to_global("PyExc_UnicodeTranslateError", "pcc_capi_unicode_translate_error_sentinel")
define_global_ptr_to_global("PyExc_EnvironmentError", "pcc_capi_environment_error_sentinel")
# Native C-API users observe the same valid object as compiled Python.
define_global_ptr_to_global("Py_Ellipsis", "py_ellipsis_storage")

define_global_i32("pcc_capi_exceptions_ready", 0)
# The runtime's tag of each exported class stands at the same index below.
_EXCEPTION_EXPORT_COUNT = 67
define_global_ptr_array(
    "pcc_capi_exception_exports",
    "PyExc_ValueError", "PyExc_TypeError", "PyExc_RuntimeError", "PyExc_KeyError", "PyExc_IndexError",
    "PyExc_AttributeError", "PyExc_MemoryError", "PyExc_OverflowError", "PyExc_SystemError", "PyExc_NameError",
    "PyExc_UnboundLocalError", "PyExc_GeneratorExit", "PyExc_NotImplementedError", "PyExc_BaseException",
    "PyExc_Exception", "PyExc_ArithmeticError", "PyExc_LookupError", "PyExc_OSError", "PyExc_IOError",
    "PyExc_AssertionError", "PyExc_StopIteration", "PyExc_StopAsyncIteration", "PyExc_ZeroDivisionError",
    "PyExc_ReferenceError", "PyExc_BufferError", "PyExc_ImportError", "PyExc_ModuleNotFoundError",
    "PyExc_ImportWarning", "PyExc_FloatingPointError", "PyExc_RecursionError", "PyExc_UnicodeDecodeError",
    "PyExc_UnicodeEncodeError", "PyExc_UnicodeError", "PyExc_Warning", "PyExc_UserWarning",
    "PyExc_RuntimeWarning", "PyExc_DeprecationWarning", "PyExc_FutureWarning",
    "PyExc_PendingDeprecationWarning", "PyExc_SyntaxWarning", "PyExc_UnicodeWarning", "PyExc_BytesWarning",
    "PyExc_EncodingWarning", "PyExc_ResourceWarning", "PyExc_FileNotFoundError", "PyExc_FileExistsError",
    "PyExc_PermissionError", "PyExc_IsADirectoryError", "PyExc_NotADirectoryError", "PyExc_ProcessLookupError",
    "PyExc_ChildProcessError", "PyExc_TimeoutError", "PyExc_InterruptedError", "PyExc_BlockingIOError",
    "PyExc_ConnectionError", "PyExc_BrokenPipeError", "PyExc_ConnectionAbortedError",
    "PyExc_ConnectionRefusedError", "PyExc_ConnectionResetError", "PyExc_SyntaxError", "PyExc_IndentationError",
    "PyExc_TabError", "PyExc_EOFError", "PyExc_SystemExit", "PyExc_KeyboardInterrupt",
    "PyExc_UnicodeTranslateError", "PyExc_EnvironmentError",
)
define_global_i64_array(
    "pcc_capi_exception_tags",
    2, 3, 7, 4, 5, 6, 19, 15, 64, 10, 63, 55, 11, 0, 1, 12, 13, 14, 14, 16, 8, 17, 9, 18, 62, 20, 21, 29, 61,
    56, 58, 59, 57, 22, 23, 27, 24, 28, 25, 26, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45,
    46, 47, 48, 49, 50, 51, 52, 53, 54, 60, 14,
)


@c_abi_typed_export("pcc_capi_publish_exceptions", "i32", ())
def pcc_capi_publish_exceptions() -> int:
    if atomic_load_i32(global_addr("pcc_capi_exceptions_ready"), 0, "acquire") != 0:
        return 0
    # py_exc_builtin_class publishes an immortal, rooted cache winner.
    # Racing loaders may build the same classes. Only the loader that
    # still sees the original slot value can replace that value.
    i: int = 0
    while i < _EXCEPTION_EXPORT_COUNT:
        slot = load_ptr(global_addr("pcc_capi_exception_exports"), i * 8)
        old: int = atomic_load_i64(slot, 0, "acquire")
        tag: int = load_i64(global_addr("pcc_capi_exception_tags"), i * 8)
        # C code compares these pointers with the classes it reads elsewhere,
        # so they are type objects like every class it sees.
        cls = pcc_capi_class_to_type(py_exc_builtin_class(tag))
        if ptr_is_null(cls):
            return -1
        if old != ptr_to_int(cls):
            atomic_cas_i64(slot, 0, old, ptr_to_int(cls), "acq_rel", "acquire")
        i += 1
    atomic_store_i32(global_addr("pcc_capi_exceptions_ready"), 0, 1, "release")
    return 0


@c_abi_typed_export("pcc_capi_exception_tag", "i32", ("ptr",))
def pcc_capi_exception_tag(type) -> int:
    i: int = 0
    while i < _EXCEPTION_EXPORT_COUNT:
        if ptr_eq(type, load_ptr(load_ptr(global_addr("pcc_capi_exception_exports"), i * 8), 0)):
            return load_i64(global_addr("pcc_capi_exception_tags"), i * 8)
        i += 1
    return 1  # PY_EXC_EXCEPTION


def _exception_token(obj) -> int:
    # During bootstrap PyExc_* may still hold the early native tokens.
    # The tag lookup historically uses Exception as its unknown fallback.
    if ptr_eq(obj, global_load_ptr("PyExc_Exception")):
        return 1
    return 1 if pcc_capi_exception_tag(obj) != 1 else 0


@c_abi_typed_export("PyExceptionClass_Check", "i32", ("ptr",))
def PyExceptionClass_Check(obj) -> int:
    if ptr_is_null(obj):
        return 0
    if _exception_token(obj):
        return 1
    # C code holds the type object of an exception class. The class it retains
    # and the canonical BaseException cache are borrowed.
    if pcc_capi_is_type_object_value(obj):
        if pcc_capi_exception_is_class(obj) != 0:
            return 1
        obj = pcc_capi_class_type_owner(obj)
        if ptr_is_null(obj):
            return 0
    if is_tagged_int(obj) or load_i32(obj, 8) != PY_TYPE_CLASS:
        return 0
    return py_exc_matches(obj, pcc_gc_load_ptr(null(), global_addr("py_exc_classes")))


py_unicode_decode_error_of_buffer = extern(
    "py_unicode_decode_error_of_buffer", (c_ptr, c_int64, c_ptr, c_int64, c_int64, c_ptr), c_ptr,
)
py_compiled_module_import_by_name = extern("py_compiled_module_import_by_name", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)


@c_abi_typed_export("PyUnicodeDecodeError_Create", "ptr", ("ptr", "ptr", "i64", "i64", "i64", "ptr"))
def PyUnicodeDecodeError_Create(encoding, data, size: int, start: int, end: int, reason) -> c_ptr:
    return py_unicode_decode_error_of_buffer(data, size, encoding, start, end, reason)


define_global_ptr_null("PyExc_BaseExceptionGroup")


@c_abi_typed_export("pcc_capi_publish_linked_classes", "i32", ())
def pcc_capi_publish_linked_classes() -> int:
    """Give C code the builtin classes that Python modules of the runtime
    define. A program that links an extension naming one links its module."""
    module = py_compiled_module_import_by_name(cstr("_pcc_exception_groups"))
    if not ptr_is_null(module):
        group = py_obj_getattr(module, cstr("BaseExceptionGroup"))
        py_decref(module)
        if ptr_is_null(group):
            return -1
        global_store_ptr("PyExc_BaseExceptionGroup", pcc_capi_class_to_type(group))
        py_decref(group)
    elif py_err_occurred() != 0:
        return -1
    module = py_compiled_module_import_by_name(cstr("_pcc_frozendict"))
    if not ptr_is_null(module):
        frozen = py_obj_getattr(module, cstr("frozendict"))
        py_decref(module)
        if ptr_is_null(frozen):
            return -1
        # Its type object is PyFrozenDict_Type, filled when first asked for.
        pcc_capi_class_to_type(frozen)
        py_decref(frozen)
    elif py_err_occurred() != 0:
        return -1
    return 0


@c_abi_typed_export("PyExceptionInstance_Check", "i32", ("ptr",))
def PyExceptionInstance_Check(obj) -> int:
    if ptr_is_null(obj) or _exception_token(obj) or is_tagged_int(obj):
        return 0
    if pcc_capi_is_type_object_value(obj):
        return 0
    if not ptr_is_null(pcc_capi_exception_type(obj)):
        return 1
    return 0 if ptr_is_null(py_exc_state(obj)) else 1


# These helpers share the runtime's implicit pointer ABI with their callers.
# The type may be a raw PyExc sentinel or a managed class, and value is a
# manually rooted PyObject*. A physical C-ABI ptr does not establish the
# explicit c_ptr view required by raw-pointer-annotated Python parameters.
@c_abi_typed_export("pcc_capi_exception_class", "ptr", ("ptr",))
def pcc_capi_exception_class(type):
    if ptr_is_null(type):
        return null()
    if _exception_token(type) != 0:
        return py_exc_builtin_class(pcc_capi_exception_tag(type))
    owner = pcc_capi_class_type_owner(type)
    if not ptr_is_null(owner):
        return owner
    if not is_tagged_int(type) and load_i32(type, 8) == PY_TYPE_CLASS:  # PY_TYPE_CLASS
        return type
    return py_exc_builtin_class(pcc_capi_exception_tag(type))


def _capi_is_unicode_encode_type(type) -> int:
    if ptr_eq(type, global_load_ptr("PyExc_UnicodeEncodeError")):
        return 1
    # Sentinel symbols are raw addresses, not managed objects with headers.
    # A direct builtin class can only exist after its canonical cache entry.
    cached = load_ptr(global_addr("py_exc_classes"), 59 * 8)
    # Two returns, not ``0 if ... else ptr_eq(...)``: that mixes an int and
    # a bool, which boxes both arms in a helper that must manage no object.
    if ptr_is_null(cached):
        return 0
    return ptr_eq(type, cached)


def _capi_is_unicode_decode_type(type) -> int:
    if ptr_eq(type, global_load_ptr("PyExc_UnicodeDecodeError")):
        return 1
    cached = load_ptr(global_addr("py_exc_classes"), 58 * 8)
    if ptr_is_null(cached):
        return 0
    return ptr_eq(type, cached)


def _capi_set_unicode_decode_value(value) -> None:
    error = py_unicode_decode_error_normalize(value)
    if ptr_is_null(error) == 0:
        py_raise_owned(error)


def _capi_set_unicode_encode_value(value) -> None:
    error = py_unicode_encode_error_normalize(value)
    # Failed normalization already installed its TypeError/OverflowError.
    # Raising NULL here would replace that with a spurious RuntimeError.
    if ptr_is_null(error) == 0:
        py_raise_owned(error)


def _program_class(type) -> c_ptr:
    """BORROW the class behind an exception type without a PyExc_* name, the
    type itself for a C type; NULL for one that has a name."""
    if ptr_is_null(type) or _exception_token(type) != 0:
        return null()
    cls = pcc_capi_type_to_value(type)
    if is_tagged_int(cls):
        return null()
    if load_i32(cls, 8) != PY_TYPE_CLASS:
        return cls if pcc_capi_exception_is_class(cls) != 0 else null()
    return cls


def _raise_made(cls, value) -> None:
    """Raise an instance of ``cls``: ``value`` when it is one already, else
    ``cls(*value)`` for a tuple, ``cls()`` for NULL or None and ``cls(value)``.
    An exception the constructor raises takes its place."""
    if PyExceptionInstance_Check(value) != 0 and py_exc_matches(value, cls) != 0:
        py_raise(value)
        return
    args = null()
    if ptr_is_null(value) or ptr_eq(value, global_load_ptr("py_None")):
        args = py_tuple_new(0)
    elif not is_tagged_int(value) and load_i32(value, 8) == PY_TYPE_TUPLE:
        args = value
        py_incref(args)
    else:
        args = py_tuple_new(1)
        if not ptr_is_null(args):
            py_tuple_set_item(args, 0, pcc_capi_type_to_value(value))
    if ptr_is_null(args):
        return
    # The new exception replaces a pending one, which the call must not see.
    py_clear_exception()
    made = py_obj_call(cls, args, global_load_ptr("py_None"))
    py_decref(args)
    if ptr_is_null(made):
        return
    if PyExceptionInstance_Check(made) == 0:
        py_decref(made)
        py_raise_owned(py_exc_new(3, cstr("calling an exception class should have returned an instance of BaseException")))
        return
    py_raise_owned(made)


@c_abi_typed_export("PyErr_SetString", "void", ("ptr", "ptr"))
def PyErr_SetString(type, message) -> None:
    if ptr_is_null(message):
        message = cstr("")
    cls = _program_class(type)
    if not ptr_is_null(cls):
        text = py_str_new(message, strlen(message))
        if not ptr_is_null(text):
            _raise_made(cls, text)
            py_decref(text)
        return
    if _capi_is_unicode_encode_type(type) != 0:
        owned = stack_alloc(8)
        store_ptr(owned, 0, null())
        pcc_gc_frame_enter(global_addr("pcc_capi_unicode_string_owned_map"), owned)
        store_ptr(owned, 0, py_str_new(message, strlen(message)))
        if ptr_is_null(load_ptr(owned, 0)) == 0:
            _capi_set_unicode_encode_value(pcc_gc_load_ptr(null(), owned))
        pcc_gc_store_root(owned, null())
        pcc_gc_frame_leave(owned)
        return
    if _capi_is_unicode_decode_type(type) != 0:
        owned = stack_alloc(8)
        store_ptr(owned, 0, null())
        pcc_gc_frame_enter(global_addr("pcc_capi_unicode_string_owned_map"), owned)
        store_ptr(owned, 0, py_str_new(message, strlen(message)))
        if ptr_is_null(load_ptr(owned, 0)) == 0:
            _capi_set_unicode_decode_value(pcc_gc_load_ptr(null(), owned))
        pcc_gc_store_root(owned, null())
        pcc_gc_frame_leave(owned)
        return
    py_raise_owned(py_exc_new(pcc_capi_exception_tag(type), message))


@c_abi_typed_export("PyErr_SetNone", "void", ("ptr",))
def PyErr_SetNone(type) -> None:
    if _capi_is_unicode_encode_type(type) != 0:
        _capi_set_unicode_encode_value(null())
        return
    if _capi_is_unicode_decode_type(type) != 0:
        _capi_set_unicode_decode_value(null())
        return
    cls = _program_class(type)
    if ptr_is_null(cls):
        cls = pcc_capi_exception_class(type)
    _raise_made(cls, null())


@c_abi_typed_export("PyErr_SetObject", "void", ("ptr", "ptr"))
def PyErr_SetObject(type, value) -> None:
    if _capi_is_unicode_encode_type(type) != 0:
        _capi_set_unicode_encode_value(value)
        return
    if _capi_is_unicode_decode_type(type) != 0:
        _capi_set_unicode_decode_value(value)
        return
    cls = _program_class(type)
    if not ptr_is_null(cls):
        _raise_made(cls, value)
        return
    cls = pcc_capi_exception_class(type)
    exc = null()
    if (
        ptr_is_null(value)
        or ptr_eq(value, global_load_ptr("py_None"))
        or PyExceptionInstance_Check(value) != 0
        or (not is_tagged_int(value) and load_i32(value, 8) == PY_TYPE_TUPLE)
    ):
        _raise_made(cls, value)
        return
    exc = py_exc_new_with_value(pcc_capi_exception_tag(type), pcc_capi_type_to_value(value))
    if ptr_is_null(exc):
        exc = py_exc_new_with_value(1, value)  # PY_EXC_EXCEPTION
    py_raise(exc)
    py_decref(exc)


@c_abi_typed_export("PyErr_NoMemory", "ptr", ())
def PyErr_NoMemory():
    PyErr_SetNone(global_load_ptr("PyExc_MemoryError"))
    return null()


@c_abi_typed_export("PyErr_BadInternalCall", "void", ())
def PyErr_BadInternalCall() -> None:
    PyErr_SetString(global_load_ptr("PyExc_SystemError"), cstr("bad argument to internal function"))


@c_abi_typed_export("PyErr_Occurred", "ptr", ())
def PyErr_Occurred():
    cur = py_current_exception()
    if ptr_is_null(cur):
        return null()
    return pcc_capi_type(cur)


@c_abi_typed_export("PyErr_Clear", "void", ())
def PyErr_Clear() -> None:
    py_clear_exception()


@c_abi_typed_export("PyErr_GivenExceptionMatches", "i32", ("ptr", "ptr"))
def PyErr_GivenExceptionMatches(given, exc) -> int:
    if ptr_is_null(given) or ptr_is_null(exc):
        return 0
    # CPython: exc may be a tuple of exception classes; match each element.
    if not _exception_token(exc) and not is_tagged_int(exc) and load_i32(exc, 8) == PY_TYPE_TUPLE:
        n = py_tuple_len(exc)
        i: int = 0
        while i < n:
            item = py_tuple_get(exc, i)
            if PyErr_GivenExceptionMatches(given, item) != 0:
                py_decref(item)
                return 1
            py_decref(item)
            i += 1
        return 0
    if (pcc_capi_exception_is_class(exc) != 0 or pcc_capi_exception_is_class(given) != 0
            or not ptr_is_null(pcc_capi_exception_type(given))):
        return pcc_capi_exception_matches(given, exc)
    cls = pcc_capi_exception_class(exc)
    if ptr_is_null(cls):
        return 0
    if _exception_token(given):
        given = pcc_capi_exception_class(given)
    elif pcc_capi_is_type_object_value(given):
        if not PyExceptionClass_Check(given):
            return ptr_eq(given, exc)
        given = pcc_capi_class_type_owner(given)
    if py_exc_matches(given, cls) != 0:
        return 1
    return 0


@c_abi_typed_export("PyErr_ExceptionMatches", "i32", ("ptr",))
def PyErr_ExceptionMatches(exc) -> int:
    cur = py_current_exception()
    if ptr_is_null(cur):
        return 0
    return PyErr_GivenExceptionMatches(cur, exc)


define_global_i32("pcc_capi_raised_map", 1)
define_global_i32("pcc_capi_exception_triple_map", 3)
define_global_i32("pcc_capi_handled_snapshot_map", 4)
_ERROR_TYPE = 0
_ERROR_VALUE = 8
_ERROR_TRACE = 16
_ERROR_BYTES = 24


@c_abi_typed_export("PyTraceBack_Here", "i32", ("ptr",))
def PyTraceBack_Here(frame) -> int:
    return py_exc_prepend_frame(frame)


@c_abi_typed_export("PyErr_GetRaisedException", "ptr", ())
def PyErr_GetRaisedException() -> c_ptr:
    slot = stack_alloc(8)
    store_ptr(slot, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_capi_raised_map"), slot)
    py_tls_exc_swap_slot(slot)
    pcc_gc_frame_leave(slot)
    return pcc_gc_take_slot(slot)


@c_abi_typed_export("PyErr_SetRaisedException", "void", ("ptr",))
def PyErr_SetRaisedException(exc) -> None:
    # Move the caller's reference into TLS without adding a raise site or
    # chaining the old pending exception. A NULL input clears the indicator.
    slot = stack_alloc(8)
    store_ptr(slot, 0, exc)
    pcc_gc_frame_enter(global_addr("pcc_capi_raised_map"), slot)
    py_tls_exc_swap_slot(slot)
    py_cleanup_one_root_preserving_exception(slot)
    pcc_gc_frame_leave(slot)


def _fetch_output(destination, slot) -> None:
    if ptr_is_null(destination):
        py_cleanup_one_root_preserving_exception(slot)
    else:
        store_ptr(destination, 0, pcc_gc_take_slot(slot))


def _fetch_type(destination, slot) -> None:
    _fetch_output(destination, slot)
    if not ptr_is_null(destination):
        store_ptr(destination, 0, pcc_capi_class_to_type_new(load_ptr(destination, 0)))


@c_abi_typed_export("PyErr_GetHandledException", "ptr", ())
def PyErr_GetHandledException() -> c_ptr:
    # sys.exception() returns the None singleton outside a handler. The C
    # getter instead returns NULL and leaves the pending indicator alone.
    value = py_exc_handled_current()
    if ptr_eq(value, global_load_ptr("py_None")):
        py_decref(value)
        return null()
    return value


@c_abi_typed_export("PyErr_SetHandledException", "void", ("ptr",))
def PyErr_SetHandledException(value) -> None:
    # The new exception is borrowed. Protect a distinct pending error while
    # releasing the previous owner, which may run arbitrary finalizers.
    pending = stack_alloc(8)
    store_ptr(pending, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_capi_raised_map"), pending)
    py_tls_exc_swap_slot(pending)
    py_handled_context_set(value)
    py_tls_exc_swap_slot(pending)
    py_cleanup_one_root_preserving_exception(pending)
    pcc_gc_frame_leave(pending)


@c_abi_typed_export("PyErr_SetExcInfo", "void", ("ptr", "ptr", "ptr"))
def PyErr_SetExcInfo(cls, value, traceback) -> None:
    # Since 3.11 both the type and traceback come from value. All three
    # input references are stolen, even the two that do not supply state.
    slots = stack_alloc(_ERROR_BYTES)
    store_ptr(slots, _ERROR_TYPE, pcc_capi_type_to_value_new(cls))
    store_ptr(slots, _ERROR_VALUE, value)
    store_ptr(slots, _ERROR_TRACE, traceback)
    pcc_gc_frame_enter(global_addr("pcc_capi_exception_triple_map"), slots)
    PyErr_SetHandledException(pcc_gc_load_ptr(null(), ptr_add(slots, _ERROR_VALUE)))
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _ERROR_VALUE))
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _ERROR_TYPE))
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _ERROR_TRACE))
    pcc_gc_frame_leave(slots)


@c_abi_typed_export("PyErr_GetExcInfo", "void", ("ptr", "ptr", "ptr"))
def PyErr_GetExcInfo(ptype, pvalue, ptraceback) -> None:
    # Unlike Fetch this snapshots the dynamically caught exception. Its
    # traceback may need materializing, including while a separate exception
    # is pending. Keep every owned value live until the caller receives it.
    slots = stack_alloc(_ERROR_BYTES + 8)
    memset(slots, 0, _ERROR_BYTES + 8)
    pcc_gc_frame_enter(global_addr("pcc_capi_handled_snapshot_map"), slots)
    pending = ptr_add(slots, _ERROR_BYTES)
    py_tls_exc_swap_slot(pending)
    value = ptr_add(slots, _ERROR_VALUE)
    store_ptr(value, 0, PyErr_GetHandledException())
    if ptr_is_null(load_ptr(value, 0)):
        # CPython 3.15's empty triple is (Py_None, NULL, Py_None).
        pcc_gc_store_root(slots, global_load_ptr("py_None"))
        pcc_gc_store_root(ptr_add(slots, _ERROR_TRACE), global_load_ptr("py_None"))
    else:
        if not ptr_is_null(ptype):
            store_ptr(slots, _ERROR_TYPE, py_type_builtin(pcc_gc_load_ptr(null(), value)))
        if not ptr_is_null(ptraceback):
            store_ptr(slots, _ERROR_TRACE, py_exc_traceback_object(pcc_gc_load_ptr(null(), value)))
    if not ptr_is_null(load_ptr(pending, 0)):
        py_tls_exc_swap_slot(pending)
        py_cleanup_one_root_preserving_exception(pending)
    _fetch_type(ptype, ptr_add(slots, _ERROR_TYPE))
    _fetch_output(pvalue, value)
    _fetch_output(ptraceback, ptr_add(slots, _ERROR_TRACE))
    pcc_gc_frame_leave(slots)


@c_abi_typed_export("PyErr_Fetch", "void", ("ptr", "ptr", "ptr"))
def PyErr_Fetch(ptype, pvalue, ptraceback) -> None:
    # Creating the traceback may allocate. Keep all three owned results
    # registered until the caller receives them.
    slots = stack_alloc(_ERROR_BYTES)
    memset(slots, 0, _ERROR_BYTES)
    pcc_gc_frame_enter(global_addr("pcc_capi_exception_triple_map"), slots)
    value = ptr_add(slots, _ERROR_VALUE)
    py_tls_exc_swap_slot(value)
    if not ptr_is_null(load_ptr(value, 0)):
        store_ptr(slots, _ERROR_TYPE, py_type_builtin(pcc_gc_load_ptr(null(), value)))
        if not ptr_is_null(ptraceback):
            store_ptr(slots, _ERROR_TRACE, PyException_GetTraceback(pcc_gc_load_ptr(null(), value)))
    _fetch_type(ptype, ptr_add(slots, _ERROR_TYPE))
    _fetch_output(pvalue, value)
    _fetch_output(ptraceback, ptr_add(slots, _ERROR_TRACE))
    pcc_gc_frame_leave(slots)


@c_abi_typed_export("PyErr_Restore", "void", ("ptr", "ptr", "ptr"))
def PyErr_Restore(type, value, traceback) -> None:
    slots = stack_alloc(_ERROR_BYTES)
    store_ptr(slots, _ERROR_TYPE, pcc_capi_type_to_value_new(type))
    store_ptr(slots, _ERROR_VALUE, value)
    store_ptr(slots, _ERROR_TRACE, traceback)
    pcc_gc_frame_enter(global_addr("pcc_capi_exception_triple_map"), slots)
    py_clear_exception()
    if not ptr_is_null(load_ptr(slots, _ERROR_TYPE)):
        if ptr_is_null(load_ptr(slots, _ERROR_VALUE)):
            PyErr_SetNone(load_ptr(slots, _ERROR_TYPE))
            py_tls_exc_swap_slot(ptr_add(slots, _ERROR_VALUE))
        tb = load_ptr(slots, _ERROR_TRACE)
        if ptr_is_null(tb):
            tb = global_load_ptr("py_None")
        if PyException_SetTraceback(load_ptr(slots, _ERROR_VALUE), tb) == 0:
            py_tls_exc_swap_slot(ptr_add(slots, _ERROR_VALUE))
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _ERROR_TYPE))
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _ERROR_VALUE))
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _ERROR_TRACE))
    pcc_gc_frame_leave(slots)


@c_abi_typed_export("PyErr_NewException", "ptr", ("ptr", "ptr", "ptr"))
def PyErr_NewException(name, base, dict):
    if ptr_is_null(name) or load_i8(name, 0) == 0:
        PyErr_SetString(global_load_ptr("PyExc_ValueError"), cstr("empty exception name"))
        return null()
    # leaf name: text after the last '.' (or the whole name).
    leaf_start = name
    index = 0
    while load_i8(name, index) != 0:
        if load_i8(name, index) == 46:  # '.'
            leaf_start = ptr_add(name, index + 1)
        index = index + 1
    if load_i8(leaf_start, 0) == 0:
        leaf_start = name

    if not ptr_is_null(base) and _exception_token(base) != 0:
        base = py_exc_builtin_class(pcc_capi_exception_tag(base))
    else:
        base = pcc_capi_type_to_value(base)
    if (
        not ptr_is_null(base)
        and not ptr_eq(base, global_load_ptr("py_None"))
        and not is_tagged_int(base)
        and load_i32(base, 8) != PY_TYPE_CLASS
    ):
        return _exception_from_bases(base, name, leaf_start, dict)
    base_cls = null()
    n_bases = 0
    if (
        not ptr_is_null(base)
        and not ptr_eq(base, global_load_ptr("py_None"))
        and not is_tagged_int(base)
        and load_i32(base, 8) == PY_TYPE_CLASS  # PY_TYPE_CLASS
    ):
        base_cls = base
        n_bases = 1

    name_len = strlen(leaf_start)
    class_name = malloc(name_len + 1)
    if ptr_is_null(class_name):
        PyErr_SetString(
            global_load_ptr("PyExc_RuntimeError"),
            cstr("out of memory creating exception"),
        )
        return null()
    memcpy(class_name, leaf_start, name_len)
    store_i8(class_name, name_len, 0)

    bases = stack_alloc(8)
    if n_bases != 0:
        store_ptr(bases, 0, base_cls)
    else:
        # CPython PyErr_NewException defaults the base to Exception.
        store_ptr(bases, 0, py_exc_builtin_class(1))
        n_bases = 1

    cls = py_class_new(class_name, bases, n_bases, null(), 0)
    # py_class_new keeps its own copy of the name.
    free(class_name)
    if ptr_is_null(cls):
        PyErr_SetString(
            global_load_ptr("PyExc_RuntimeError"),
            cstr("failed to create exception class"),
        )
        return null()
    py_class_mark_exception_subclass(cls)
    if _name_exception(cls, name, leaf_start, dict) != 0:
        py_decref(cls)
        return null()
    return pcc_capi_class_to_type_new(cls)


def _exception_from_bases(base, name, leaf, namespace) -> c_ptr:
    """PyErr_NewException for a tuple of bases or a C type, whose classes
    ``type(leaf, bases, {})`` makes."""
    args = py_tuple_new(3)
    text = py_str_new(leaf, strlen(leaf))
    bases = base
    if load_i32(base, 8) == PY_TYPE_TUPLE:
        py_incref(bases)
    else:
        bases = py_tuple_new(1)
        if not ptr_is_null(bases):
            py_tuple_set_item(bases, 0, base)
    body = py_dict_new()
    made = null()
    if not (ptr_is_null(args) or ptr_is_null(text) or ptr_is_null(bases) or ptr_is_null(body)):
        py_tuple_set_item(args, 0, text)
        py_tuple_set_item(args, 1, bases)
        py_tuple_set_item(args, 2, body)
        made = py_obj_call(pcc_capi_type_to_value(global_addr("PyType_Type")), args, global_load_ptr("py_None"))
    py_decref(args)
    py_decref(text)
    py_decref(bases)
    py_decref(body)
    if ptr_is_null(made):
        return null()
    if _name_exception(made, name, leaf, namespace) != 0:
        py_decref(made)
        return null()
    return pcc_capi_class_to_type_new(made)


def _name_exception(cls, name, leaf, namespace) -> int:
    """Give a class PyErr_NewException made its module, the part of the dotted
    name before the leaf, and the attributes of ``namespace``."""
    if not ptr_eq(leaf, name):
        module = py_str_new(name, ptr_to_int(leaf) - ptr_to_int(name) - 1)
        if ptr_is_null(module):
            return -1
        status: int = py_obj_setattr(cls, cstr("__module__"), module)
        py_decref(module)
        if status != 0:
            return -1
    if ptr_is_null(namespace) or is_tagged_int(namespace) or load_i32(namespace, 8) != PY_TYPE_DICT:
        return 0
    entries: int = py_dict_entries_used(namespace)
    index: int = 0
    while index < entries:
        key = py_dict_entry_key_at(namespace, index)
        if not ptr_is_null(key):
            value = py_dict_entry_value_at(namespace, index)
            stored: int = py_obj_setattr(cls, py_str_utf8(key), value)
            py_decref(value)
            py_decref(key)
            if stored != 0:
                return -1
        index += 1
    return 0


py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
py_subs_exc_name = extern("py_subs_exc_name", (c_int64,), c_ptr)
PyObject_GetAttrString = extern("PyObject_GetAttrString", (c_ptr, c_ptr), c_ptr)
PyObject_CallObject = extern("PyObject_CallObject", (c_ptr, c_ptr), c_ptr)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)

# Owned roots for imports, argument construction, the user callback and
# any exception it raises. The tuple keeps its own references to the items.
_WARN_MODULE = 0
_WARN_FUNCTION = 8
_WARN_ARGS = 16
_WARN_TEXT = 24
_WARN_LEVEL = 32
_WARN_RESULT = 40
_WARN_ERROR = 48
_WARN_SLOTS = 7
define_global_i32("pcc_capi_warning_owned_map", _WARN_SLOTS)


def _warn_with_filters(slots, category, message, stack_level: int) -> int:
    # PyExc_* symbols are C API tokens. Only actual classes can be
    # passed to the compiled warnings module. NULL selects RuntimeWarning.
    if ptr_is_null(category):
        category = global_load_ptr("PyExc_RuntimeWarning")
    store_ptr(slots, _WARN_MODULE, py_linked_module_import(cstr("warnings")))
    if ptr_is_null(load_ptr(slots, _WARN_MODULE)):
        if not ptr_is_null(py_current_exception()):
            return -1
        # A standalone C executable has no compiled Python modules or
        # filters. Emit the warning directly, preserving the C ABI result.
        if not _exception_token(category):
            store_ptr(slots, _WARN_TEXT, PyObject_GetAttrString(category, cstr("__name__")))
            if ptr_is_null(load_ptr(slots, _WARN_TEXT)):
                return -1
            name = py_str_utf8(load_ptr(slots, _WARN_TEXT))
        else:
            name = py_subs_exc_name(pcc_capi_exception_tag(category))
        if ptr_is_null(name):
            return -1
        write(2, name, strlen(name))
        write(2, cstr(": "), 2)
        write(2, message, strlen(message))
        write(2, cstr("\n"), 1)
        return 0
    store_ptr(slots, _WARN_FUNCTION, PyObject_GetAttrString(load_ptr(slots, _WARN_MODULE), cstr("warn")))
    if ptr_is_null(load_ptr(slots, _WARN_FUNCTION)):
        return -1
    store_ptr(slots, _WARN_ARGS, py_tuple_new(3))
    if ptr_is_null(load_ptr(slots, _WARN_ARGS)):
        return -1
    store_ptr(slots, _WARN_TEXT, PyUnicode_FromString(message))
    if ptr_is_null(load_ptr(slots, _WARN_TEXT)):
        return -1
    store_ptr(slots, _WARN_LEVEL, py_int_from_i64(stack_level if stack_level > 0 else 1))
    if ptr_is_null(load_ptr(slots, _WARN_LEVEL)):
        return -1
    cls = pcc_capi_exception_class(category)
    if ptr_is_null(cls):
        return -1
    py_tuple_set_item(load_ptr(slots, _WARN_ARGS), 1, cls)
    py_tuple_set_item(load_ptr(slots, _WARN_ARGS), 0, load_ptr(slots, _WARN_TEXT))
    py_tuple_set_item(load_ptr(slots, _WARN_ARGS), 2, load_ptr(slots, _WARN_LEVEL))
    store_ptr(slots, _WARN_RESULT, PyObject_CallObject(
        load_ptr(slots, _WARN_FUNCTION), load_ptr(slots, _WARN_ARGS)))
    if ptr_is_null(load_ptr(slots, _WARN_RESULT)) or not ptr_is_null(py_current_exception()):
        return -1
    return 0


@c_abi_typed_export("PyErr_WarnEx", "i32", ("ptr", "ptr", "i64"))
def PyErr_WarnEx(category, message, stack_level: int) -> int:
    slots = stack_alloc(_WARN_SLOTS * 8)
    memset(slots, 0, _WARN_SLOTS * 8)
    pcc_gc_frame_enter(global_addr("pcc_capi_warning_owned_map"), slots)
    status: int = _warn_with_filters(slots, category, message, stack_level)
    if status < 0 and ptr_is_null(py_current_exception()):
        PyErr_NoMemory()
    py_tls_exc_swap_slot(ptr_add(slots, _WARN_ERROR))
    offset: int = 0
    while offset < _WARN_ERROR:
        pcc_gc_store_root(ptr_add(slots, offset), null())
        offset = offset + 8
    py_clear_exception()
    py_tls_exc_swap_slot(ptr_add(slots, _WARN_ERROR))
    pcc_gc_frame_leave(slots)
    return status


@c_abi_typed_export("PyErr_WarnFormat", "i32", ("ptr", "i64", "ptr"))
@c_abi_variadic_export("PyErr_WarnFormat")
def PyErr_WarnFormat(category, stack_level: int, format) -> int:
    message = stack_alloc(2048)
    cursor = va_start()
    _format_message(message, 2048, format, cursor)
    va_end(cursor)
    return PyErr_WarnEx(category, message, stack_level)


@c_abi_typed_export("PyErr_WriteUnraisable", "void", ("ptr",))
def PyErr_WriteUnraisable(obj) -> None:
    exc = py_current_exception()
    if ptr_is_null(exc) != 0:
        return
    none = global_load_ptr("py_None")
    if ptr_is_null(obj) != 0:
        obj = none
    py_incref(exc)
    py_clear_exception()
    py_err_report_ignored(exc, none, obj)
    py_decref(exc)


@c_abi_typed_export("PyErr_PrintEx", "void", ("i32",))
def PyErr_PrintEx(set_sys_last_vars: int) -> None:
    py_err_print(set_sys_last_vars)


@c_abi_typed_export("PyErr_Print", "void", ())
def PyErr_Print() -> None:
    py_err_print(1)


@c_abi_typed_export("PyErr_CheckSignals", "i32", ())
def PyErr_CheckSignals() -> int:
    return 0


@c_abi_typed_export("PyErr_NormalizeException", "void", ("ptr", "ptr", "ptr"))
def PyErr_NormalizeException(exc, val, tb) -> None:
    return


# --- printf-style message formatter -------------------------------------
# Faithful pcc-Python port of the removed py_capi_shim.c's pcc_capi_format_message
# (C's %-mini-language: %s %R %S %U %A %V %T %N %d %i %u %x %X %o %p %c %f %e
# %g with flags, width, length and precision).  Numeric text is produced without a host
# snprintf dependency; float text reuses the freestanding stdio emitter.


PyUnicodeWriter_WriteUTF8 = extern("PyUnicodeWriter_WriteUTF8", (c_ptr, c_ptr, c_int64), c_int32)
PyUnicodeWriter_WriteChar = extern("PyUnicodeWriter_WriteChar", (c_ptr, c_int32), c_int32)
PyUnicodeWriter_Create = extern("PyUnicodeWriter_Create", (c_int64,), c_ptr)
PyUnicodeWriter_Finish = extern("PyUnicodeWriter_Finish", (c_ptr,), c_ptr)
PyUnicodeWriter_Discard = extern("PyUnicodeWriter_Discard", (c_ptr,), c_void)
PyObject_Type = extern("PyObject_Type", (c_ptr,), c_ptr)
PyType_GetFullyQualifiedName = extern("PyType_GetFullyQualifiedName", (c_ptr,), c_ptr)
pcc_capi_type_name_with_colon = extern("pcc_capi_type_name_with_colon", (c_ptr,), c_ptr)
PyUnicodeWriter_WriteStr = extern("PyUnicodeWriter_WriteStr", (c_ptr, c_ptr), c_int32)
PyUnicode_Substring = extern("PyUnicode_Substring", (c_ptr, c_int64, c_int64), c_ptr)
py_obj_ascii = extern("py_obj_ascii", (c_ptr,), c_ptr)
py_text_decode = extern("py_text_decode", (c_ptr, c_int64, c_int64, c_int64), c_ptr)


def _append_bytes(out, cap: int, out_len: int, text, text_len: int) -> int:
    if ptr_is_null(out) or cap == 0:
        return out_len
    if ptr_is_null(text):
        text = cstr("(null)")
        text_len = 6
    if cap == -1:
        if out_len < 0 or PyUnicodeWriter_WriteUTF8(out, text, text_len) != 0:
            return -1
        return out_len + text_len
    while text_len > 0 and out_len + 1 < cap:
        store_i8(out, out_len, load_i8(text, 0))
        out_len = out_len + 1
        text = ptr_add(text, 1)
        text_len = text_len - 1
    store_i8(out, out_len, 0)
    return out_len


def _append_cstr(out, cap: int, out_len: int, text, precision: int) -> int:
    if ptr_is_null(text):
        text = cstr("(null)")
    # With a precision the text need not end with a NUL.
    n: int = 0
    if precision < 0:
        n = strlen(text)
    else:
        while n < precision and load_i8(text, n) != 0:
            n += 1
        if n == precision:
            n = _whole_characters(text, n)
    if cap != -1:
        return _append_bytes(out, cap, out_len, text, n)
    decoded = py_text_decode(text, n, 0, 2)  # utf-8, replace
    if ptr_is_null(decoded):
        return -1
    out_len = _append_text_object(out, out_len, decoded, -1)
    py_decref(decoded)
    return out_len


def _whole_characters(text, n: int) -> int:
    """``n`` less the bytes of a character that byte ``n`` cuts."""
    at: int = n - 1
    while at >= 0 and at > n - 4 and (load_i8(text, at) & 192) == 128:
        at -= 1
    if at < 0:
        return n
    lead: int = load_i8(text, at) & 255
    size: int = 1
    if lead >= 240:
        size = 4
    elif lead >= 224:
        size = 3
    elif lead >= 192:
        size = 2
    return at if at + size > n else n


def _append_text_object(writer, out_len: int, text, precision: int) -> int:
    """Append a str to a writer, at most ``precision`` characters of it."""
    part = null()
    if precision >= 0:
        part = PyUnicode_Substring(text, 0, precision)
        if ptr_is_null(part):
            return -1
        text = part
    failed: int = PyUnicodeWriter_WriteStr(writer, text)
    if not ptr_is_null(part):
        py_decref(part)
    return -1 if failed != 0 else out_len + 1


def _append_object_format(
    out, cap: int, out_len: int, obj, use_repr: int, precision: int
) -> int:
    if ptr_is_null(obj):
        return _append_cstr(out, cap, out_len, cstr("<NULL>"), precision)
    obj = pcc_capi_type_to_value(obj)
    if use_repr != 0:
        text = py_obj_repr(obj)
    else:
        text = py_obj_str(obj)
    if ptr_is_null(text):
        text = py_obj_repr(obj)
    if (
        ptr_is_null(text)
        or is_tagged_int(text)
        or load_i32(text, 8) != PY_TYPE_STR  # PY_TYPE_STR
    ):
        if not ptr_is_null(text):
            py_decref(text)
        return _append_cstr(out, cap, out_len, cstr("<object>"), precision)
    if cap == -1:
        out_len = _append_text_object(out, out_len, text, precision)
        py_decref(text)
        return out_len
    raw = py_str_utf8(text)
    n = py_str_byte_len(text)
    if precision >= 0 and precision < n:
        n = _whole_characters(raw, precision)
    out_len = _append_bytes(out, cap, out_len, raw, n)
    py_decref(text)
    return out_len


def _append_signed(out, cap: int, out_len: int, value: int) -> int:
    tmp = stack_alloc(24)
    pos = 0
    negative = 0
    if value < 0:
        negative = 1
        value = wrapping_mul_i64(value, -1)
    if value == 0:
        store_i8(tmp, pos, 48)  # '0'
        pos = pos + 1
    while value != 0:
        digit = unsigned_rem_i64(value, 10)
        store_i8(tmp, pos, 48 + digit)
        pos = pos + 1
        value = unsigned_div_i64(value, 10)
    if negative != 0:
        store_i8(tmp, pos, 45)  # '-'
        pos = pos + 1
    while pos > 0:
        pos = pos - 1
        out_len = _append_bytes(out, cap, out_len, ptr_add(tmp, pos), 1)
    return out_len


def _append_unsigned(out, cap: int, out_len: int, value: int, conv: int) -> int:
    base = 10
    uppercase = 0
    if conv == 120 or conv == 88:  # 'x' 'X'
        base = 16
        if conv == 88:
            uppercase = 1
    elif conv == 111:  # 'o'
        base = 8
    tmp = stack_alloc(24)
    pos = 0
    if value == 0:
        store_i8(tmp, pos, 48)
        pos = pos + 1
    while value != 0:
        digit = unsigned_rem_i64(value, base)
        if digit < 10:
            store_i8(tmp, pos, 48 + digit)
        else:
            if uppercase != 0:
                store_i8(tmp, pos, 65 + digit - 10)  # 'A'
            else:
                store_i8(tmp, pos, 97 + digit - 10)  # 'a'
        pos = pos + 1
        value = unsigned_div_i64(value, base)
    while pos > 0:
        pos = pos - 1
        out_len = _append_bytes(out, cap, out_len, ptr_add(tmp, pos), 1)
    return out_len


def _append_pointer(out, cap: int, out_len: int, value) -> int:
    out_len = _append_bytes(out, cap, out_len, cstr("0x"), 2)
    raw = ptr_to_int(value)
    hex_lo = stack_alloc(17)
    pos = 0
    if raw == 0:
        store_i8(hex_lo, pos, 48)
        pos = pos + 1
    while raw != 0:
        digit = unsigned_rem_i64(raw, 16)
        if digit < 10:
            store_i8(hex_lo, pos, 48 + digit)
        else:
            store_i8(hex_lo, pos, 97 + digit - 10)
        pos = pos + 1
        raw = unsigned_div_i64(raw, 16)
    while pos > 0:
        pos = pos - 1
        out_len = _append_bytes(out, cap, out_len, ptr_add(hex_lo, pos), 1)
    return out_len


def _append_type_name(out, cap: int, out_len: int, value, conv: int, alternate: int, precision: int) -> int:
    """The full name of the type ``value`` (%N) or of the type of the object
    ``value`` (%T), with a colon after the module for the ``#`` flag."""
    type_object = value
    if conv == 84:
        type_object = PyObject_Type(value)
        if ptr_is_null(type_object):
            return -1
    if alternate != 0:
        name = pcc_capi_type_name_with_colon(type_object)
    else:
        name = PyType_GetFullyQualifiedName(type_object)
    if conv == 84:
        py_decref(type_object)
    if ptr_is_null(name):
        return -1
    out_len = _append_object_format(out, cap, out_len, name, 0, precision)
    py_decref(name)
    return out_len


def _character_count(text, size: int) -> int:
    count: int = 0
    index: int = 0
    while index < size:
        if (load_i8(text, index) & 192) != 128:  # not a continuation byte
            count += 1
        index += 1
    return count


def _append_fill(out, cap: int, out_len: int, fill, count: int) -> int:
    while count > 0 and out_len >= 0:
        out_len = _append_bytes(out, cap, out_len, fill, 1)
        count -= 1
    return out_len


def _append_field(out, cap: int, out_len: int, piece, width: int, left: int, zeros: int) -> int:
    """Append ``piece`` in a field of at least ``width`` characters. It is a
    str for a writer and a C string for a buffer."""
    raw = piece
    if cap == -1:
        raw = py_str_utf8(piece)
    size: int = 0
    if cap == -1:
        size = py_str_byte_len(piece)
    else:
        size = strlen(piece)
    missing: int = width - _character_count(raw, size)
    if zeros != 0 and left == 0:
        if size > 0 and load_i8(raw, 0) == 45:  # '-'
            out_len = _append_bytes(out, cap, out_len, raw, 1)
            raw = ptr_add(raw, 1)
            size -= 1
        out_len = _append_fill(out, cap, out_len, cstr("0"), missing)
        return _append_bytes(out, cap, out_len, raw, size) if out_len >= 0 else -1
    if left == 0:
        out_len = _append_fill(out, cap, out_len, cstr(" "), missing)
    if out_len < 0:
        return -1
    if cap == -1:
        out_len = _append_text_object(out, out_len, piece, -1)
    else:
        out_len = _append_bytes(out, cap, out_len, raw, size)
    if left != 0:
        out_len = _append_fill(out, cap, out_len, cstr(" "), missing)
    return out_len


def _append_conversion(out, cap: int, out_len: int, conv: int, length: int, precision: int,
                       alternate: int, cursor) -> int:
    """Append the next argument as the conversion ``conv`` says."""
    if conv == 115:  # 's'
        value = va_arg_ptr(cursor)
        out_len = _append_cstr(out, cap, out_len, value, precision)
    elif conv == 82 or conv == 83 or conv == 85:  # 'R' 'S' 'U'
        obj = va_arg_ptr(cursor)
        use_repr = 0
        if conv == 82:
            use_repr = 1
        out_len = _append_object_format(
            out, cap, out_len, obj, use_repr, precision
        )
    elif conv == 65:  # 'A'
        text = py_obj_ascii(pcc_capi_type_to_value(va_arg_ptr(cursor)))
        if ptr_is_null(text):
            return -1
        out_len = _append_object_format(out, cap, out_len, text, 0, precision)
        py_decref(text)
    elif conv == 86:  # 'V': an object, or else a C string
        obj = va_arg_ptr(cursor)
        value = va_arg_ptr(cursor)
        if ptr_is_null(obj):
            out_len = _append_cstr(out, cap, out_len, value, precision)
        else:
            out_len = _append_object_format(out, cap, out_len, obj, 0, precision)
    elif conv == 84 or conv == 78:  # 'T' 'N'
        out_len = _append_type_name(out, cap, out_len, va_arg_ptr(cursor), conv, alternate, precision)
    elif conv == 100 or conv == 105:  # 'd' 'i'
        if length != 0:
            value = va_arg_i64(cursor)
        else:
            value = va_arg_i32(cursor)
        out_len = _append_signed(out, cap, out_len, value)
    elif conv == 117 or conv == 120 or conv == 88 or conv == 111:
        if length != 0:
            value = va_arg_i64(cursor)
        else:
            value = va_arg_u32(cursor)
        out_len = _append_unsigned(out, cap, out_len, value, conv)
    elif conv == 112:  # 'p'
        value = va_arg_ptr(cursor)
        out_len = _append_pointer(out, cap, out_len, value)
    elif conv == 99:  # 'c'
        value = va_arg_i32(cursor)
        if cap == -1:
            if PyUnicodeWriter_WriteChar(out, value) != 0:
                return -1
            return out_len
        ch = stack_alloc(1)
        store_i8(ch, 0, value & 255)
        out_len = _append_bytes(out, cap, out_len, ch, 1)
    elif (
        conv == 102
        or conv == 70
        or conv == 101
        or conv == 69
        or conv == 103
        or conv == 71
    ):
        value = va_arg_f64(cursor)
        raw_float = stack_alloc(512)
        raw_heap = null()
        if pcc_stdio_float_raw_capacity(precision) > 512:
            raw_heap = malloc(pcc_stdio_float_raw_capacity(precision))
            if not ptr_is_null(raw_heap):
                raw_float = raw_heap
        if ptr_is_null(raw_heap) and pcc_stdio_float_raw_capacity(precision) > 512:
            out_len = _append_bytes(out, cap, out_len, cstr("?"), 1)
        else:
            raw_length = pcc_stdio_format_float_raw(
                raw_float, value, conv, precision, 0, 0, 0
            )
            out_len = _append_bytes(
                out, cap, out_len, raw_float, raw_length
            )
        if not ptr_is_null(raw_heap):
            free(raw_heap)
    else:
        out_len = _append_bytes(out, cap, out_len, cstr("%"), 1)
        ch = stack_alloc(1)
        store_i8(ch, 0, conv)
        out_len = _append_bytes(out, cap, out_len, ch, 1)
    return out_len


def _conversion_known(conv: int, length: int, width: int, precision: int) -> int:
    if conv == 99 or conv == 112:  # 'c' 'p'
        return 1 if length == 0 and width == 0 and precision < 0 else 0
    index: int = 0
    known = cstr("sRSUAVTNdiuxXofFeEgG")
    while load_i8(known, index) != 0:
        if load_i8(known, index) == conv:
            return 1
        index += 1
    return 0


def _format_message(message, message_cap: int, format, cursor) -> int:
    """Append to a fixed diagnostic buffer or an unbounded Unicode writer (cap -1)."""
    out_len = 0
    if ptr_is_null(message) or message_cap == 0:
        return -1
    if message_cap > 0:
        store_i8(message, 0, 0)
    if ptr_is_null(format):
        return -1
    piece = null()
    p = format
    while out_len >= 0 and load_i8(p, 0) != 0:
        if load_i8(p, 0) != 37:  # '%'
            # Keep multibyte UTF-8 sequences together for the writer.
            size: int = 1
            while load_i8(p, size) != 0 and load_i8(p, size) != 37:
                size += 1
            out_len = _append_bytes(message, message_cap, out_len, p, size)
            p = ptr_add(p, size)
            continue
        start = p
        p = ptr_add(p, 1)
        if load_i8(p, 0) == 37:
            out_len = _append_bytes(message, message_cap, out_len, cstr("%"), 1)
            p = ptr_add(p, 1)
            continue
        # flags: # 0 - space +
        alternate: int = 0
        zeros: int = 0
        left: int = 0
        while True:
            flag = load_i8(p, 0)
            if flag == 35:
                alternate = 1
            elif flag == 48:
                zeros = 1
            elif flag == 45:
                left = 1
            elif flag != 32 and flag != 43:
                break
            p = ptr_add(p, 1)
        width: int = 0
        if load_i8(p, 0) == 42:  # '*'
            width = va_arg_i32(cursor)
            if width < 0:
                left = 1
                width = -width
            p = ptr_add(p, 1)
        else:
            while load_i8(p, 0) >= 48 and load_i8(p, 0) <= 57:
                width = width * 10 + load_i8(p, 0) - 48
                p = ptr_add(p, 1)
        precision = -1
        if load_i8(p, 0) == 46:  # '.'
            p = ptr_add(p, 1)
            if load_i8(p, 0) == 42:
                precision = va_arg_i32(cursor)
                p = ptr_add(p, 1)
            else:
                precision = 0
                while load_i8(p, 0) >= 48 and load_i8(p, 0) <= 57:
                    precision = precision * 10 + load_i8(p, 0) - 48
                    p = ptr_add(p, 1)
        length = 0
        first = load_i8(p, 0)
        second = load_i8(p, 1)
        if first == 108 and second == 108:  # 'll'
            length = 2
            p = ptr_add(p, 2)
        elif first == 108:  # 'l': 32 bits, like an int, on Windows
            if load_i8(target_sys_platform(), 0) != 119:
                length = 1
            p = ptr_add(p, 1)
        elif first == 122 or first == 106 or first == 116:  # 'z' 'j' 't'
            length = 3
            p = ptr_add(p, 1)
        elif first == 104:  # 'h'/'hh'
            if second == 104:
                p = ptr_add(p, 2)
            else:
                p = ptr_add(p, 1)
        conv = load_i8(p, 0)
        if message_cap == -1 and _conversion_known(conv, length, width, precision) == 0:
            pcc_capi_raise_joined(64, cstr("invalid format string: "), start, null(), null(), null())  # SystemError
            return -1
        if conv == 0:
            break
        p = ptr_add(p, 1)

        if width <= 0:
            out_len = _append_conversion(
                message, message_cap, out_len, conv, length, precision, alternate, cursor)
            continue
        # Only the integer conversions take the 0 flag.
        if conv != 100 and conv != 105 and conv != 117 and conv != 120 and conv != 88 and conv != 111:
            zeros = 0
        if message_cap == -1:
            piece = PyUnicodeWriter_Create(0)
            if ptr_is_null(piece):
                return -1
            if _append_conversion(piece, -1, 0, conv, length, precision, alternate, cursor) < 0:
                PyUnicodeWriter_Discard(piece)
                return -1
            piece = PyUnicodeWriter_Finish(piece)
            if ptr_is_null(piece):
                return -1
        else:
            if ptr_is_null(piece):
                piece = stack_alloc(2048)
            store_i8(piece, 0, 0)
            if _append_conversion(piece, 2048, 0, conv, length, precision, alternate, cursor) < 0:
                return -1
        out_len = _append_field(message, message_cap, out_len, piece, width, left, zeros)
        if message_cap == -1:
            py_decref(piece)
    return -1 if out_len < 0 else 0


def _formatted_text(format, cursor):
    """A NEW str of any length, or NULL with an exception."""
    writer = PyUnicodeWriter_Create(0)
    if ptr_is_null(writer):
        return null()
    if _format_message(writer, -1, format, cursor) != 0:
        PyUnicodeWriter_Discard(writer)
        return null()
    return PyUnicodeWriter_Finish(writer)


@c_abi_typed_export("PyUnicode_FromFormat", "ptr", ("ptr",))
@c_abi_variadic_export("PyUnicode_FromFormat")
def PyUnicode_FromFormat(format):
    cursor = va_start()
    text = _formatted_text(format, cursor)
    va_end(cursor)
    return text


@c_abi_typed_export("PyUnicodeWriter_Format", "i32", ("ptr", "ptr"))
@c_abi_variadic_export("PyUnicodeWriter_Format")
def PyUnicodeWriter_Format(writer, format) -> int:
    cursor = va_start()
    result = _format_message(writer, -1, format, cursor)
    va_end(cursor)
    return result


@c_abi_typed_export("PyUnicode_FromFormatV", "ptr", ("ptr", "ptr"))
def PyUnicode_FromFormatV(format, vargs):
    cursor = va_cursor(vargs)
    return _formatted_text(format, cursor)


# PyBytes_FromFormat shares the str formatter: the same 2048-byte message
# buffer, and its text ends at the first NUL, so %c cannot embed one.
@c_abi_typed_export("PyBytes_FromFormat", "ptr", ("ptr",))
@c_abi_variadic_export("PyBytes_FromFormat")
def PyBytes_FromFormat(format):
    message = stack_alloc(2048)
    cursor = va_start()
    _format_message(message, 2048, format, cursor)
    va_end(cursor)
    return py_bytes_new(message, strlen(message))


@c_abi_typed_export("PyBytes_FromFormatV", "ptr", ("ptr", "ptr"))
def PyBytes_FromFormatV(format, vargs):
    message = stack_alloc(2048)
    cursor = va_cursor(vargs)
    _format_message(message, 2048, format, cursor)
    return py_bytes_new(message, strlen(message))


@c_abi_typed_export("PyErr_Format", "ptr", ("ptr", "ptr"))
@c_abi_variadic_export("PyErr_Format")
def PyErr_Format(type, format):
    message = stack_alloc(2048)
    cursor = va_start()
    _format_message(message, 2048, format, cursor)
    va_end(cursor)
    PyErr_SetString(type, message)
    return null()


@c_abi_typed_export("PyErr_FormatV", "ptr", ("ptr", "ptr", "ptr"))
def PyErr_FormatV(type, format, vargs):
    message = stack_alloc(2048)
    cursor = va_cursor(vargs)
    _format_message(message, 2048, format, cursor)
    PyErr_SetString(type, message)
    return null()


@c_abi_typed_export("pcc_capi_raise_joined", "void", ("i64", "ptr", "ptr", "ptr", "ptr", "ptr"))
def pcc_capi_raise_joined(kind: int, a, b, c, d, e) -> None:
    """Raise builtin exception ``kind`` with five C strings joined."""
    message = stack_alloc(1024)
    at: int = _joined(message, 0, a)
    at = _joined(message, at, b)
    at = _joined(message, at, c)
    at = _joined(message, at, d)
    at = _joined(message, at, e)
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(kind, message))


@c_abi_typed_export("pcc_capi_raise_class_joined", "void", ("ptr", "ptr", "ptr", "ptr"))
def pcc_capi_raise_class_joined(exc, a, b, c) -> None:
    """Raise the exception class ``exc`` with three C strings joined."""
    message = stack_alloc(1024)
    at: int = _joined(message, 0, a)
    at = _joined(message, at, b)
    at = _joined(message, at, c)
    store_i8(message, at, 0)
    PyErr_SetString(exc, message)


@c_abi_typed_export("pcc_capi_raise_parts", "void", ("i64", "ptr", "i64"))
def pcc_capi_raise_parts(kind: int, parts, count: int) -> None:
    """Raise builtin exception ``kind`` with ``count`` C strings joined."""
    message = stack_alloc(1024)
    pcc_capi_join_parts(message, parts, count)
    py_raise_owned(py_exc_new(kind, message))


@c_abi_typed_export("pcc_capi_join_parts", "void", ("ptr", "ptr", "i64"))
def pcc_capi_join_parts(message, parts, count: int) -> None:
    """Join ``count`` C strings in a buffer of 1024 bytes."""
    at: int = 0
    index: int = 0
    while index < count:
        at = _joined(message, at, load_ptr(parts, index * 8))
        index += 1
    store_i8(message, at, 0)


def _joined(message, at: int, text) -> int:
    if ptr_is_null(text):
        return at
    index: int = 0
    while at < 1023 and load_i8(text, index) != 0:
        store_i8(message, at, load_i8(text, index))
        at += 1
        index += 1
    return at
