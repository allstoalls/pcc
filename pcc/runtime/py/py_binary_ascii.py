"""Base64 and CRC-32 of whole bytes objects, for binascii.

The loops are in freestanding_base64 and freestanding_crc32. They get a part
of the data at a time, and other threads may stop this one in between.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    load_i8, load_i64, memset, null, ptr_add, ptr_is_null, stack_alloc, store_i8, unsigned_div_i64,
)

py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
crc32_update = extern("pcc_zlib_crc32_update", (c_int64, c_ptr, c_int64), c_int64)
encode_part = extern("pcc_base64_encode", (c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64)
decode_part = extern("pcc_base64_decode", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64)

# A multiple of three and of four, so that no part but the last ends inside
# a group. It takes well under a millisecond.
_PART = 196608

# The words of freestanding_base64's decoder.
_STATE_BYTES = 40
_WRITTEN = 8
_POSITION = 16
_HELD = 24
_PADS = 32

_PADDED = 1
_CANONICAL = 8

_ONE_DIGIT = 7
_WRONG_PADDING = 8
_PADDING_BITS = 9


@c_abi_export("py_crc32")
def py_crc32(data_object, value: int) -> int:
    data = py_bytes_data_ptr(data_object)
    size: int = py_bytes_len(data_object)
    at: int = 0
    while at < size:
        part: int = size - at
        if part > _PART:
            part = _PART
        value = crc32_update(value, ptr_add(data, at), part)
        at = at + part
    return value


@c_abi_export("py_base64_encode")
def py_base64_encode(data_object, digits_object, width: int, padded: int, newline: int):
    """The characters for ``data``, in lines of ``width`` if that is not 0.

    ``width`` is a multiple of four. ``digits`` has 64 bytes.
    """
    size: int = py_bytes_len(data_object)
    length: int = (size + 2) // 3 * 4
    if padded == 0:
        length = size // 3 * 4
        if size % 3 != 0:
            length = length + size % 3 + 1
    lines: int = 0
    if width > 0 and length > 0:
        lines = unsigned_div_i64(length - 1, width)
    out_object = py_bytes_new(null(), length + lines + newline)
    if ptr_is_null(out_object) != 0:
        return null()
    data = py_bytes_data_ptr(data_object)
    digits = py_bytes_data_ptr(digits_object)
    out = py_bytes_data_ptr(out_object)
    step: int = _PART
    if lines > 0:
        step = width // 4 * 3
    at: int = 0
    end: int = 0
    while at < size:
        part: int = size - at
        if part > step:
            part = step
        end = end + encode_part(ptr_add(out, end), ptr_add(data, at), part, digits, padded)
        at = at + part
        if lines > 0 and at < size:
            store_i8(out, end, 10)
            end = end + 1
    if newline != 0:
        store_i8(out, end, 10)
    return out_object


@c_abi_export("py_base64_decode")
def py_base64_decode(data_object, table_object, rules: int):
    """The bytes that the characters of ``data`` stand for, or an int.

    The int is the reason why there are none, and in the bits above the
    lowest four how many bytes came before. ``table`` has the digit of each
    character. ``rules`` are those of the decoder and _CANONICAL.
    """
    data = py_bytes_data_ptr(data_object)
    size: int = py_bytes_len(data_object)
    # No more than this many can be digits: 61 is "=", never one of them.
    digits: int = size
    while digits > 0 and (load_i8(data, digits - 1) & 255) == 61:
        digits = digits - 1
    length: int = digits // 4 * 3 + digits % 4 * 3 // 4
    out_object = py_bytes_new(null(), length)
    if ptr_is_null(out_object) != 0:
        return null()
    out = py_bytes_data_ptr(out_object)
    table = py_bytes_data_ptr(table_object)
    state = stack_alloc(_STATE_BYTES)
    memset(state, 0, _STATE_BYTES)
    failure: int = 0
    stop: int = 0
    while stop < size and failure == 0:
        stop = stop + _PART
        if stop > size:
            stop = size
        failure = decode_part(state, out, data, stop, table, rules)
    position: int = load_i64(state, _POSITION)
    written: int = load_i64(state, _WRITTEN)
    if failure == 0:
        if position == 1:
            failure = _ONE_DIGIT
        elif (rules & _PADDED) != 0 and position != 0 and position + load_i64(state, _PADS) < 4:
            failure = _WRONG_PADDING
        elif (rules & _CANONICAL) != 0 and load_i64(state, _HELD) != 0:
            failure = _PADDING_BITS
    if failure == 0 and written == length:
        return out_object
    result = null()
    if failure == 0:
        # There were other characters than digits.
        result = py_bytes_new(out, written)
    else:
        result = py_int_from_i64(written * 16 + failure)
    py_decref(out_object)
    return result
