"""pcc-Python owners for the no-libpython slice surface.

A slice made by C code is the same object the ``slice`` type makes
(py_slice_new), so ``type(x) is slice`` and its attributes hold for it.

Owned surface (stable C ABI names):

  PySlice_New, PySlice_GetIndicesEx, PySlice_Unpack
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    global_load_ptr,
    load_i64,
    ptr_eq,
    ptr_is_null,
    store_i64,
)

py_slice_new = extern("py_slice_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_is_slice = extern("py_obj_is_slice", (c_ptr,), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
PySlice_AdjustIndices = extern("PySlice_AdjustIndices", (c_int64, c_ptr, c_ptr, c_int64), c_int64)
PyIndex_Check = extern("PyIndex_Check", (c_ptr,), c_int32)
PyNumber_Index = extern("PyNumber_Index", (c_ptr,), c_ptr)
PyLong_AsSsize_t = extern("PyLong_AsSsize_t", (c_ptr,), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)


def _value_error(message) -> None:
    py_raise_owned(py_exc_new(2, message))  # PY_EXC_VALUEERROR


@c_abi_typed_export("PySlice_New", "ptr", ("ptr", "ptr", "ptr"))
def PySlice_New(start, stop, step) -> c_ptr:
    return py_slice_new(start, stop, step)


@c_abi_typed_export("PySlice_GetIndicesEx", "i32", ("ptr", "i64", "ptr", "ptr", "ptr", "ptr"))
def PySlice_GetIndicesEx(r, length: int, start_out, stop_out, step_out, len_out) -> int:
    if PySlice_Unpack(r, start_out, stop_out, step_out) != 0:
        return -1
    store_i64(len_out, 0, PySlice_AdjustIndices(length, start_out, stop_out, load_i64(step_out, 0)))
    return 0


def _slice_index(value, out) -> int:
    # CPython's _PyEval_SliceIndex: __index__, clamped to the Py_ssize_t
    # range (PyNumber_AsSsize_t with no exception).  1, or 0 with an error.
    if PyIndex_Check(value) == 0:
        py_raise_owned(
            py_exc_new(
                3,
                cstr("slice indices must be integers or None or have an __index__ method"),
            )
        )
        return 0
    index = PyNumber_Index(value)
    if ptr_is_null(index):
        return 0
    result: int = PyLong_AsSsize_t(index)
    if result == -1 and py_err_occurred() != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(15)) == 0:
            py_decref(index)
            return 0  # not an OverflowError: keep it
        py_clear_exception()
        zero = py_int_from_i64(0)
        negative: int = py_obj_lt(index, zero)
        py_decref(zero)
        if negative != 0:
            result = -9223372036854775807 - 1
        else:
            result = 9223372036854775807
    py_decref(index)
    store_i64(out, 0, result)
    return 1


@c_abi_typed_export("PySlice_Unpack", "i32", ("ptr", "ptr", "ptr", "ptr"))
def PySlice_Unpack(r, start_out, stop_out, step_out) -> int:
    if py_obj_is_slice(r) == 0:
        py_raise_owned(py_exc_new(3, cstr("PySlice_Unpack expects a slice")))
        return -1
    start_obj = py_obj_getattr(r, cstr("start"))
    stop_obj = py_obj_getattr(r, cstr("stop"))
    step_obj = py_obj_getattr(r, cstr("step"))
    status: int = 0
    if ptr_is_null(start_obj) or ptr_is_null(stop_obj) or ptr_is_null(step_obj):
        status = -1
    none = global_load_ptr("py_None")
    step: int = 1
    if status == 0 and not ptr_eq(step_obj, none):
        if _slice_index(step_obj, step_out) == 0:
            status = -1
        else:
            step = load_i64(step_out, 0)
            if step == 0:
                _value_error(cstr("slice step cannot be zero"))
                status = -1
            elif step < -9223372036854775807:
                # As CPython: keeps a later ``step = -step`` defined.
                step = -9223372036854775807
    if status == 0:
        store_i64(step_out, 0, step)
        if ptr_eq(start_obj, none):
            if step < 0:
                store_i64(start_out, 0, 9223372036854775807)
            else:
                store_i64(start_out, 0, 0)
        elif _slice_index(start_obj, start_out) == 0:
            status = -1
    if status == 0:
        if ptr_eq(stop_obj, none):
            if step < 0:
                store_i64(stop_out, 0, -9223372036854775807 - 1)
            else:
                store_i64(stop_out, 0, 9223372036854775807)
        elif _slice_index(stop_obj, stop_out) == 0:
            status = -1
    if not ptr_is_null(start_obj):
        py_decref(start_obj)
    if not ptr_is_null(stop_obj):
        py_decref(stop_obj)
    if not ptr_is_null(step_obj):
        py_decref(step_obj)
    return status
