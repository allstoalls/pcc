"""Objects around the matching engine of ``re`` (freestanding_sre_engine)."""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_STR
from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    free,
    global_load_ptr,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    null,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_ptr,
)

pcc_sre_find = extern(
    "pcc_sre_find",
    (c_ptr, c_ptr, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_ptr),
    c_int64,
)
pcc_sre_find_all = extern(
    "pcc_sre_find_all",
    (c_ptr, c_ptr, c_int64, c_int64, c_int64, c_int64, c_int64, c_ptr),
    c_int64,
)
unicode_to_lower = extern("_PyUnicode_ToLowercase", (c_int32,), c_int32)
unicode_to_upper = extern("_PyUnicode_ToUppercase", (c_int32,), c_int32)

py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_index_i64_checked = extern("py_index_i64_checked", (c_ptr,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)


_EXC_MEMORY_ERROR = 19


def _text_data(text):
    if load_i32(text, 8) == PY_TYPE_STR:
        return py_str_utf8(text)
    return py_bytes_data_ptr(text)


def _spans_list(output, count: int):
    """The words of the block that ``output`` points to, as a list."""
    result = py_list_new(count)
    if ptr_is_null(result) != 0:
        return result
    index: int = 0
    while index < count:
        number = py_int_from_i64(load_i64(load_ptr(output, 0), index * 8))
        py_list_append(result, number)
        py_decref(number)
        index = index + 1
    return result


def _out_of_memory():
    py_raise_owned(py_exc_new(_EXC_MEMORY_ERROR, cstr("")))
    return null()


@c_abi_export("pcc_sre_run")
def pcc_sre_run(
    code, text, width: int, start: int, end: int, groups: int, mode: int, advance: int
):
    """One match as a list, or None.

    The list holds the number of the last closed group (-1: none), then the
    start and end of the match and of every group (-1: not matched).
    """
    size: int = groups * 2 + 3
    output = stack_alloc(8)
    # Most patterns have few groups.
    few = stack_alloc(168)
    store_ptr(output, 0, few)
    if size > 21:
        store_ptr(output, 0, malloc(size * 8))
        if ptr_is_null(load_ptr(output, 0)) != 0:
            return _out_of_memory()
    status: int = pcc_sre_find(
        py_bytes_data_ptr(code), _text_data(text), width, start, end, groups,
        mode, advance, load_ptr(output, 0),
    )
    if status > 0:
        result = _spans_list(output, size)
    elif status == 0:
        result = global_load_ptr("py_None")
        py_incref(result)
    else:
        result = _out_of_memory()
    if size > 21:
        free(load_ptr(output, 0))
    return result


@c_abi_export("pcc_sre_run_str")
def pcc_sre_run_str(code, string, groups: int, mode: int):
    """``pcc_sre_run`` from the start to the end of an exact str."""
    length: int = py_str_len(string)
    if py_str_byte_len(string) == length:
        return pcc_sre_run(code, string, 1, 0, length, groups, mode, 0)
    text = pcc_sre_text(string)
    if ptr_is_null(text) != 0:
        return text
    result = pcc_sre_run(code, text, 4, 0, length, groups, mode, 0)
    py_decref(text)
    return result


@c_abi_export("pcc_sre_run_all")
def pcc_sre_run_all(code, text, width: int, start: int, end: int, groups: int, most: int):
    """The matches that follow each other, at most ``most`` unless it is 0.

    One list holds them all, each in the form of ``pcc_sre_run``.
    """
    output = stack_alloc(8)
    count: int = pcc_sre_find_all(
        py_bytes_data_ptr(code), _text_data(text), width, start, end, groups, most, output
    )
    if count < 0:
        return _out_of_memory()
    result = _spans_list(output, count)
    free(load_ptr(output, 0))
    return result


@c_abi_export("pcc_sre_text")
def pcc_sre_text(value):
    """The characters of an exact str for the engine.

    An ASCII str is its own array of one-byte characters. The characters of
    any other come back as bytes, four for each.
    """
    size: int = py_str_byte_len(value)
    length: int = py_str_len(value)
    if size == length:
        py_incref(value)
        return value
    result = py_bytes_new(null(), length * 4)
    if ptr_is_null(result) != 0:
        return result
    source = py_str_utf8(value)
    out = py_bytes_data_ptr(result)
    at: int = 0
    index: int = 0
    while at < size:
        ch: int = load_i8(source, at) & 255
        if ch < 128:
            at = at + 1
        elif ch < 224:
            ch = ((ch & 31) << 6) | (load_i8(source, at + 1) & 63)
            at = at + 2
        elif ch < 240:
            ch = ((ch & 15) << 12) | ((load_i8(source, at + 1) & 63) << 6)
            ch = ch | (load_i8(source, at + 2) & 63)
            at = at + 3
        else:
            ch = ((ch & 7) << 18) | ((load_i8(source, at + 1) & 63) << 12)
            ch = ch | ((load_i8(source, at + 2) & 63) << 6)
            ch = ch | (load_i8(source, at + 3) & 63)
            at = at + 4
        store_i32(out, index * 4, ch)
        index = index + 1
    return result


@c_abi_export("pcc_sre_code")
def pcc_sre_code(words):
    """The code of a pattern, from a list of ints, as bytes."""
    count: int = py_list_len(words)
    result = py_bytes_new(null(), count * 4)
    if ptr_is_null(result) != 0:
        return result
    out = py_bytes_data_ptr(result)
    index: int = 0
    while index < count:
        item = py_list_get(words, index)
        # An opcode is an instance of a subclass of int.
        store_i32(out, index * 4, py_index_i64_checked(item))
        py_decref(item)
        index = index + 1
    if py_err_occurred() != 0:
        py_decref(result)
        return null()
    return result


@c_abi_export("pcc_sre_lower")
def pcc_sre_lower(code: int) -> int:
    return unicode_to_lower(code)


@c_abi_export("pcc_sre_cased")
def pcc_sre_cased(code: int) -> int:
    """Does a character have another lower or upper case?"""
    if unicode_to_lower(code) != code or unicode_to_upper(code) != code:
        return 1
    return 0
