"""Hand the callbacks of system libraries to the standard library's ports."""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    define_global_ptr_null, function_addr, global_load_ptr, global_store_ptr, null, ptr_is_null,
)

py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
library_callback_set_target = extern("pcc_library_callback_set_target", (c_ptr,), c_void)

define_global_ptr_null("pcc_library_callback_function")


@c_abi_export("py_library_callback_run")
def py_library_callback_run(number: int, a: int, b: int, c: int, d: int, e: int, f: int) -> int:
    """The result of the Python function, which catches its own exceptions."""
    function = global_load_ptr("pcc_library_callback_function")
    args = py_tuple_new(7)
    if ptr_is_null(args):
        return 0
    _set(args, 0, number)
    _set(args, 1, a)
    _set(args, 2, b)
    _set(args, 3, c)
    _set(args, 4, d)
    _set(args, 5, e)
    _set(args, 6, f)
    result = py_obj_call(function, args, null())
    py_decref(args)
    if ptr_is_null(result):
        return 0
    value: int = py_int_to_i64(result, null())
    py_decref(result)
    return value


def _set(args, index: int, value: int) -> None:
    boxed = py_int_from_i64(value)
    py_tuple_set_item(args, index, boxed)
    py_decref(boxed)


@c_abi_export("py_library_callback_set_function")
def py_library_callback_set_function(function) -> None:
    """Keep the function that every entry calls with its number and six arguments."""
    py_incref(function)
    previous = global_load_ptr("pcc_library_callback_function")
    global_store_ptr("pcc_library_callback_function", function)
    if ptr_is_null(previous) == 0:
        py_decref(previous)
    library_callback_set_target(function_addr("py_library_callback_run"))
