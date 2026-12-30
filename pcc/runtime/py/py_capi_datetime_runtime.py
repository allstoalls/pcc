"""pcc-Python owners for the datetime C API, the capsule datetime.datetime_CAPI.

https://docs.python.org/3/c-api/datetime.html. PyCapsule_Import publishes the
capsule on the datetime module the first time C code asks for it. The date
types are ordinary classes here, so the constructors call them and the field
macros of <datetime.h> read attributes.

Owned surface (stable C ABI names):

  pcc_capi_datetime_publish, pcc_capi_datetime_field and the constructors
  that the PyDateTime_CAPI table points to
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    define_global_null_ptr_array,
    function_addr,
    global_addr,
    load_ptr,
    null,
    ptr_is_null,
    stack_alloc,
    store_i64,
    store_ptr,
    load_i64,
)

py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_py_capsule_new = extern("pcc_py_capsule_new", (c_ptr, c_ptr, c_ptr), c_ptr)
PyDict_SetItemString = extern("PyDict_SetItemString", (c_ptr, c_ptr, c_ptr), c_int32)
PyLong_AsLongLong = extern("PyLong_AsLongLong", (c_ptr,), c_int64)
PyObject_Call = extern("PyObject_Call", (c_ptr, c_ptr, c_ptr), c_ptr)
PyObject_GetAttrString = extern("PyObject_GetAttrString", (c_ptr, c_ptr), c_ptr)
PyObject_HasAttrString = extern("PyObject_HasAttrString", (c_ptr, c_ptr), c_int32)
PyObject_SetAttrString = extern("PyObject_SetAttrString", (c_ptr, c_ptr, c_ptr), c_int32)
PyObject_Type = extern("PyObject_Type", (c_ptr,), c_ptr)

# The fields of PyDateTime_CAPI: five types, the UTC singleton and nine
# constructors.
_TABLE_UTC = 40
define_global_null_ptr_array("pcc_capi_datetime_table", 15)


def _new(kind, numbers, count: int, zone, fold: int) -> c_ptr:
    """kind(*numbers), then zone unless it is NULL, and fold unless it is 0."""
    total: int = count
    if ptr_is_null(zone) == 0:
        total = count + 1
    args = py_tuple_new(total)
    if ptr_is_null(args) != 0:
        return null()
    index: int = 0
    while index < count:
        number = py_int_from_i64(load_i64(numbers, index * 8))
        py_tuple_set_item(args, index, number)
        py_decref(number)
        index = index + 1
    if ptr_is_null(zone) == 0:
        py_tuple_set_item(args, count, zone)
    keywords = null()
    if fold != 0:
        keywords = py_dict_new()
        number = py_int_from_i64(fold)
        failed: int = 1
        if ptr_is_null(keywords) == 0:
            failed = PyDict_SetItemString(keywords, cstr("fold"), number)
        py_decref(number)
        if failed != 0:
            if ptr_is_null(keywords) == 0:
                py_decref(keywords)
            py_decref(args)
            return null()
    result = PyObject_Call(kind, args, keywords)
    if ptr_is_null(keywords) == 0:
        py_decref(keywords)
    py_decref(args)
    return result


@c_abi_typed_export("pcc_capi_date_new", "ptr", ("i32", "i32", "i32", "ptr"))
def pcc_capi_date_new(year: int, month: int, day: int, kind) -> c_ptr:
    numbers = stack_alloc(24)
    store_i64(numbers, 0, year)
    store_i64(numbers, 8, month)
    store_i64(numbers, 16, day)
    return _new(kind, numbers, 3, null(), 0)


@c_abi_typed_export("pcc_capi_datetime_fold_new", "ptr", (
    "i32", "i32", "i32", "i32", "i32", "i32", "i32", "ptr", "i32", "ptr"))
def pcc_capi_datetime_fold_new(
    year: int, month: int, day: int, hour: int, minute: int, second: int, microsecond: int, zone, fold: int, kind,
) -> c_ptr:
    numbers = stack_alloc(56)
    store_i64(numbers, 0, year)
    store_i64(numbers, 8, month)
    store_i64(numbers, 16, day)
    store_i64(numbers, 24, hour)
    store_i64(numbers, 32, minute)
    store_i64(numbers, 40, second)
    store_i64(numbers, 48, microsecond)
    return _new(kind, numbers, 7, zone, fold)


@c_abi_typed_export("pcc_capi_datetime_new", "ptr", (
    "i32", "i32", "i32", "i32", "i32", "i32", "i32", "ptr", "ptr"))
def pcc_capi_datetime_new(
    year: int, month: int, day: int, hour: int, minute: int, second: int, microsecond: int, zone, kind,
) -> c_ptr:
    return pcc_capi_datetime_fold_new(year, month, day, hour, minute, second, microsecond, zone, 0, kind)


@c_abi_typed_export("pcc_capi_time_fold_new", "ptr", ("i32", "i32", "i32", "i32", "ptr", "i32", "ptr"))
def pcc_capi_time_fold_new(hour: int, minute: int, second: int, microsecond: int, zone, fold: int, kind) -> c_ptr:
    numbers = stack_alloc(32)
    store_i64(numbers, 0, hour)
    store_i64(numbers, 8, minute)
    store_i64(numbers, 16, second)
    store_i64(numbers, 24, microsecond)
    return _new(kind, numbers, 4, zone, fold)


@c_abi_typed_export("pcc_capi_time_new", "ptr", ("i32", "i32", "i32", "i32", "ptr", "ptr"))
def pcc_capi_time_new(hour: int, minute: int, second: int, microsecond: int, zone, kind) -> c_ptr:
    return pcc_capi_time_fold_new(hour, minute, second, microsecond, zone, 0, kind)


@c_abi_typed_export("pcc_capi_delta_new", "ptr", ("i32", "i32", "i32", "i32", "ptr"))
def pcc_capi_delta_new(days: int, seconds: int, microseconds: int, normalize: int, kind) -> c_ptr:
    # The class always normalizes. A caller that passes 0 promises values
    # that are normalized already.
    numbers = stack_alloc(24)
    store_i64(numbers, 0, days)
    store_i64(numbers, 8, seconds)
    store_i64(numbers, 16, microseconds)
    return _new(kind, numbers, 3, null(), 0)


@c_abi_typed_export("pcc_capi_timezone_new", "ptr", ("ptr", "ptr"))
def pcc_capi_timezone_new(offset, name) -> c_ptr:
    count: int = 1
    if ptr_is_null(name) == 0:
        count = 2
    args = py_tuple_new(count)
    if ptr_is_null(args) != 0:
        return null()
    py_tuple_set_item(args, 0, offset)
    if count == 2:
        py_tuple_set_item(args, 1, name)
    result = null()
    kind = PyObject_Type(load_ptr(global_addr("pcc_capi_datetime_table"), _TABLE_UTC))
    if ptr_is_null(kind) == 0:
        result = PyObject_Call(kind, args, null())
        py_decref(kind)
    py_decref(args)
    return result


@c_abi_typed_export("pcc_capi_datetime_from_timestamp", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_datetime_from_timestamp(kind, args, keywords) -> c_ptr:
    method = PyObject_GetAttrString(kind, cstr("fromtimestamp"))
    if ptr_is_null(method) != 0:
        return null()
    result = PyObject_Call(method, args, keywords)
    py_decref(method)
    return result


@c_abi_typed_export("pcc_capi_date_from_timestamp", "ptr", ("ptr", "ptr"))
def pcc_capi_date_from_timestamp(kind, args) -> c_ptr:
    return pcc_capi_datetime_from_timestamp(kind, args, null())


@c_abi_typed_export("pcc_capi_datetime_field", "i32", ("ptr", "ptr"))
def pcc_capi_datetime_field(value, name) -> int:
    """An integer field of a date object, for the macros of <datetime.h>."""
    field = PyObject_GetAttrString(value, name)
    if ptr_is_null(field) != 0:
        return -1
    number: int = PyLong_AsLongLong(field)
    py_decref(field)
    return number


@c_abi_typed_export("pcc_capi_datetime_tzinfo", "ptr", ("ptr",))
def pcc_capi_datetime_tzinfo(value) -> c_ptr:
    """The time zone of a datetime or time, BORROWED from it as the macros give it."""
    zone = PyObject_GetAttrString(value, cstr("_tzinfo"))
    if ptr_is_null(zone) == 0:
        py_decref(zone)
    return zone


def _publish_type(module, name, offset: int) -> int:
    kind = py_obj_getattr(module, name)
    if ptr_is_null(kind) != 0:
        return -1
    # The type object holds its class and is never freed.
    store_ptr(global_addr("pcc_capi_datetime_table"), offset, pcc_capi_class_to_type(kind))
    py_decref(kind)
    return 0


@c_abi_typed_export("pcc_capi_datetime_publish", "i64", ("ptr",))
def pcc_capi_datetime_publish(module) -> int:
    """Give the datetime module its capsule. -1 with an exception on failure."""
    if PyObject_HasAttrString(module, cstr("datetime_CAPI")) != 0:
        return 0
    if (_publish_type(module, cstr("date"), 0) != 0
            or _publish_type(module, cstr("datetime"), 8) != 0
            or _publish_type(module, cstr("time"), 16) != 0
            or _publish_type(module, cstr("timedelta"), 24) != 0
            or _publish_type(module, cstr("tzinfo"), 32) != 0):
        return -1
    table = global_addr("pcc_capi_datetime_table")
    # The table keeps this reference for the life of the process.
    zone = py_obj_getattr(module, cstr("UTC"))
    if ptr_is_null(zone) != 0:
        return -1
    store_ptr(table, _TABLE_UTC, zone)
    store_ptr(table, 48, function_addr("pcc_capi_date_new"))
    store_ptr(table, 56, function_addr("pcc_capi_datetime_new"))
    store_ptr(table, 64, function_addr("pcc_capi_time_new"))
    store_ptr(table, 72, function_addr("pcc_capi_delta_new"))
    store_ptr(table, 80, function_addr("pcc_capi_timezone_new"))
    store_ptr(table, 88, function_addr("pcc_capi_datetime_from_timestamp"))
    store_ptr(table, 96, function_addr("pcc_capi_date_from_timestamp"))
    store_ptr(table, 104, function_addr("pcc_capi_datetime_fold_new"))
    store_ptr(table, 112, function_addr("pcc_capi_time_fold_new"))
    capsule = pcc_py_capsule_new(table, cstr("datetime.datetime_CAPI"), null())
    if ptr_is_null(capsule) != 0:
        return -1
    status: int = PyObject_SetAttrString(module, cstr("datetime_CAPI"), capsule)
    py_decref(capsule)
    return status
