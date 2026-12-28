"""Rooted multiplication and builtin sequence repetition.

The public entry consumes owning slot addresses, not borrowed raw operands.
Legacy numeric/user dispatch keeps its existing semantics. Builtin sequences
use a checked index; a list or tuple is repeated in one transaction, bytes and
text from a rooted snapshot.
"""

__pcc_runtime_port__ = True

from pcc.extern import (
    c_abi_export,
    c_int64,
    c_ptr,
    c_void,
    extern,
)
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYBYTESOBJECT_BYTE_LEN_OFFSET,
    PYBYTESOBJECT_DATA_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_CP_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)
from pcc.unsafe import (
    cstr,
    define_global_i32,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
    untag_int,
)


pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_root_copy = extern("pcc_gc_root_copy", (c_ptr, c_ptr), c_int64)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_has_index = extern("py_obj_has_index", (c_ptr,), c_int64)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_obj_special_call_slots = extern(
    "py_obj_special_call_slots", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
py_index_i64_checked_slots = extern("py_index_i64_checked_slots", (c_ptr,), c_int64)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_list_repeat = extern("py_list_repeat", (c_ptr, c_int64), c_ptr)
py_tuple_repeat = extern("py_tuple_repeat", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_from_obj = extern("py_bytes_from_obj", (c_ptr,), c_ptr)
py_bytearray_from_obj = extern("py_bytearray_from_obj", (c_ptr,), c_ptr)


_MUL_LEFT = 0
_MUL_RIGHT = 1
_MUL_SNAPSHOT = 2
_MUL_ARGS = 3
_MUL_RESULT = 4
_MUL_TEMP = 5
_MUL_ERROR = 6
_MUL_SLOT_COUNT = 7
_MUL_MAX_INDEX = 9223372036854775807

define_global_i32("pcc_binary_mul_owned_map", _MUL_SLOT_COUNT)


def _mul_type(value) -> int:
    if is_tagged_int(value) != 0:
        return PY_TYPE_INT
    return load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _mul_error(kind: int, message: c_ptr) -> int:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(kind, message))
    return -1


def _mul_copy(slots: c_ptr, index: int, source: c_ptr) -> int:
    if pcc_gc_root_copy(ptr_add(slots, index * C_POINTER_SIZE), source) < 0:
        return _mul_error(7, cstr("multiplication owner copy failed"))
    return 0


def _mul_adopt(slots: c_ptr, index: int) -> int:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(slot, 0)) != 0:
        return _mul_error(19, cstr("multiplication allocation failed"))
    return -1 if py_err_occurred() != 0 else 0


def _mul_clear(slots: c_ptr, index: int) -> None:
    pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())


def _mul_drop(slots: c_ptr, index: int) -> None:
    error = ptr_add(slots, _MUL_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    _mul_clear(slots, index)
    py_clear_exception()
    py_tls_exc_swap_slot(error)


def _mul_text(output, source, tag: int, count: int) -> int:
    """Put ``count`` times the exact str or bytes ``source`` into the empty
    root ``output``, or raise and leave it empty. The source cannot change, and
    the caller keeps it. The new object is in its root before it is filled."""
    data_offset: int = PYBYTESOBJECT_DATA_OFFSET
    length_offset: int = PYBYTESOBJECT_BYTE_LEN_OFFSET
    if tag == PY_TYPE_STR:
        data_offset = PYSTROBJECT_DATA_OFFSET
        length_offset = PYSTROBJECT_BYTE_LEN_OFFSET
    length: int = load_i64(source, length_offset)
    if count < 0:
        count = 0
    if count == 1 or length == 0:
        py_incref(source)
        store_ptr(output, 0, source)
        return 0
    if count > (_MUL_MAX_INDEX - data_offset - 1) // length:
        if tag == PY_TYPE_BYTES:
            return _mul_error(15, cstr("repeated bytes are too long"))
        if count > _MUL_MAX_INDEX // py_str_len(source):
            return _mul_error(15, cstr("repeated string is too long"))
        return _mul_error(19, cstr("repeated string is too large"))
    total: int = length * count
    if tag == PY_TYPE_STR:
        store_ptr(output, 0, py_str_new(null(), total))
    else:
        store_ptr(output, 0, py_bytes_new(null(), total))
    result = load_ptr(output, 0)
    if ptr_is_null(result) != 0:
        return _mul_error(7, cstr("multiplication returned NULL without an exception"))
    if total > 0:
        _mul_fill(ptr_add(result, data_offset), ptr_add(source, data_offset), length, total)
    if tag == PY_TYPE_STR:
        codepoints: int = load_i64(source, PYSTROBJECT_CP_LEN_OFFSET)
        if codepoints >= 0:
            store_i64(result, PYSTROBJECT_CP_LEN_OFFSET, codepoints * count)
    return 0


def _mul_fill(target, source, length: int, total: int) -> None:
    """The ``length`` bytes of ``source`` until ``total`` bytes are there."""
    if length == 1:
        memset(target, load_i8(source, 0) & 255, total)
        return
    # The source once, then all that is there, twice as much each time.
    memcpy(target, source, length)
    filled: int = length
    while filled < total:
        chunk: int = filled if filled <= total - filled else total - filled
        memcpy(ptr_add(target, filled), target, chunk)
        filled = filled + chunk


def _mul_bytearray(slots: c_ptr, source_index: int, count: int) -> int:
    source = ptr_add(slots, source_index * C_POINTER_SIZE)
    result = ptr_add(slots, _MUL_RESULT * C_POINTER_SIZE)
    # Mutable bytearray becomes immutable bytes before its payload is
    # traversed repeatedly.
    snapshot = ptr_add(slots, _MUL_SNAPSHOT * C_POINTER_SIZE)
    store_ptr(snapshot, 0, py_bytes_from_obj(load_ptr(source, 0)))
    if _mul_adopt(slots, _MUL_SNAPSHOT) != 0:
        return -1
    length: int = load_i64(load_ptr(snapshot, 0), PYBYTESOBJECT_BYTE_LEN_OFFSET)
    if length < 0:
        return _mul_error(7, cstr("invalid sequence length"))
    if length > 0 and count > (_MUL_MAX_INDEX - PYBYTESOBJECT_DATA_OFFSET - 1) // length:
        return _mul_error(19, cstr("repeated sequence is too large"))
    if _mul_text(result, load_ptr(snapshot, 0), PY_TYPE_BYTES, count) != 0:
        return -1
    temporary = ptr_add(slots, _MUL_TEMP * C_POINTER_SIZE)
    store_ptr(temporary, 0, py_bytearray_from_obj(load_ptr(result, 0)))
    if _mul_adopt(slots, _MUL_TEMP) != 0:
        return -1
    _mul_drop(slots, _MUL_RESULT)
    if pcc_gc_root_move(result, temporary) != 0:
        return _mul_error(7, cstr("bytearray result transfer failed"))
    return 0


def _mul_at_once(output, source, tag: int, count: int) -> int:
    """Put ``count`` times the str, bytes, list or tuple ``source`` that a root
    of the caller keeps into the empty root ``output``, or raise."""
    if tag == PY_TYPE_LIST:
        store_ptr(output, 0, py_list_repeat(source, count))
    elif tag == PY_TYPE_TUPLE:
        store_ptr(output, 0, py_tuple_repeat(source, count))
    else:
        return _mul_text(output, source, tag, count)
    if ptr_is_null(load_ptr(output, 0)) != 0:
        return _mul_error(7, cstr("multiplication returned NULL without an exception"))
    return 0


def _mul_is_sequence(tag: int) -> int:
    return 1 if tag == PY_TYPE_STR or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE else 0


def _mul_body(slots: c_ptr) -> int:
    left = ptr_add(slots, _MUL_LEFT * C_POINTER_SIZE)
    right = ptr_add(slots, _MUL_RIGHT * C_POINTER_SIZE)
    result = ptr_add(slots, _MUL_RESULT * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(left, 0)) != 0 or ptr_is_null(load_ptr(right, 0)) != 0:
        return _mul_error(3, cstr("unsupported operand type(s) for *"))
    left_tag: int = _mul_type(load_ptr(left, 0))
    right_tag: int = _mul_type(load_ptr(right, 0))
    if pcc_capi_is_cext_type_tag(left_tag) != 0 or pcc_capi_is_cext_type_tag(right_tag) != 0:
        store_ptr(result, 0, py_obj_mul(load_ptr(left, 0), load_ptr(right, 0)))
        return _mul_adopt(slots, _MUL_RESULT)
    source_index: int = _MUL_LEFT
    count_index: int = _MUL_RIGHT
    tag: int = left_tag
    count_tag: int = right_tag
    method_name = cstr("__rmul__")
    if _mul_is_sequence(left_tag) == 0:
        if _mul_is_sequence(right_tag) == 0:
            store_ptr(result, 0, py_obj_mul(load_ptr(left, 0), load_ptr(right, 0)))
            return _mul_adopt(slots, _MUL_RESULT)
        source_index = _MUL_RIGHT
        count_index = _MUL_LEFT
        tag = right_tag
        count_tag = left_tag
        method_name = cstr("__mul__")
    source = ptr_add(slots, source_index * C_POINTER_SIZE)
    count_slot = ptr_add(slots, count_index * C_POINTER_SIZE)
    if count_tag != PY_TYPE_INT and count_tag != PY_TYPE_BOOL:
        arguments = ptr_add(slots, _MUL_ARGS * C_POINTER_SIZE)
        store_ptr(arguments, 0, py_tuple_new(1))
        if _mul_adopt(slots, _MUL_ARGS) != 0:
            return -1
        py_tuple_set_item(load_ptr(arguments, 0), 0, load_ptr(source, 0))
        if py_err_occurred() != 0:
            return -1
        handled = stack_alloc(C_POINTER_SIZE)
        store_i64(handled, 0, 0)
        if py_obj_special_call_slots(count_slot, method_name, arguments, null(), result, handled) != 0:
            return -1
        if load_i64(handled, 0) != 0:
            if _mul_adopt(slots, _MUL_RESULT) != 0:
                return -1
            if ptr_eq(load_ptr(result, 0), global_load_ptr("py_NotImplemented")) == 0:
                return 0
            _mul_drop(slots, _MUL_RESULT)
        _mul_drop(slots, _MUL_ARGS)
    if py_obj_has_index(load_ptr(count_slot, 0)) == 0:
        # CPython's sequence_repeat checks the count's index protocol first.
        py_raise_type_named_error(cstr("can't multiply sequence by non-int of type '"),
                                  load_ptr(count_slot, 0), cstr("'"))
        return -1
    count: int = 0
    if count_tag == PY_TYPE_INT:
        overflow = stack_alloc(4)
        store_i32(overflow, 0, 0)
        count = py_int_to_i64(load_ptr(count_slot, 0), overflow)
        if load_i32(overflow, 0) != 0:
            if tag == PY_TYPE_STR and load_i64(load_ptr(source, 0), PYSTROBJECT_BYTE_LEN_OFFSET) > 0:
                return _mul_error(15, cstr("Python int too large to convert to C ssize_t"))
            return _mul_error(15, cstr("cannot fit 'int' into an index-sized integer"))
    else:
        count = py_index_i64_checked_slots(count_slot)
    if py_err_occurred() != 0:
        return -1
    if tag == PY_TYPE_BYTEARRAY:
        return _mul_bytearray(slots, source_index, count)
    return _mul_at_once(result, load_ptr(source, 0), tag, count)


@c_abi_export("py_obj_mul_slots")
def py_obj_mul_slots(left_owner: c_ptr, right_owner: c_ptr, output_owner: c_ptr) -> int:
    """Status 0/-1; publish one owner to a distinct empty caller root.

    Both inputs are authoritative owning caller roots. The output remains
    registered through input/snapshot retirement and every pending exception.
    No caller may manufacture these contracts by wrapping a raw pointer.
    """
    if ptr_is_null(left_owner) != 0 or ptr_is_null(right_owner) != 0 or ptr_is_null(output_owner) != 0:
        return _mul_error(7, cstr("multiplication requires owning slots"))
    if ptr_eq(output_owner, left_owner) != 0 or ptr_eq(output_owner, right_owner) != 0 or ptr_is_null(load_ptr(output_owner, 0)) == 0:
        return _mul_error(7, cstr("multiplication output must be distinct and empty"))
    left = load_ptr(left_owner, 0)
    right = load_ptr(right_owner, 0)
    if ptr_is_null(left) == 0 and ptr_is_null(right) == 0:
        left_kind: int = _mul_type(left)
        right_kind: int = _mul_type(right)
        if ((left_kind == PY_TYPE_FLOAT or left_kind == PY_TYPE_INT)
                and (right_kind == PY_TYPE_FLOAT or right_kind == PY_TYPE_INT)):
            # The product of two numbers runs no code of the program, so the
            # caller's roots keep both of them for it.
            store_ptr(output_owner, 0, py_obj_mul(left, right))
            return 0 if ptr_is_null(load_ptr(output_owner, 0)) == 0 else -1
        # A sequence and a small int: nothing calls back here either.
        if is_tagged_int(right) != 0 and left_kind != PY_TYPE_BYTEARRAY and _mul_is_sequence(left_kind) != 0:
            return _mul_at_once(output_owner, left, left_kind, untag_int(right))
        if is_tagged_int(left) != 0 and right_kind != PY_TYPE_BYTEARRAY and _mul_is_sequence(right_kind) != 0:
            return _mul_at_once(output_owner, right, right_kind, untag_int(left))
    slots = stack_alloc(_MUL_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _MUL_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_binary_mul_owned_map"), slots)
    status: int = _mul_copy(slots, _MUL_LEFT, left_owner)
    if status == 0:
        status = _mul_copy(slots, _MUL_RIGHT, right_owner)
    if status == 0:
        status = _mul_body(slots)
    if status == 0:
        status = pcc_gc_root_move(output_owner, ptr_add(slots, _MUL_RESULT * C_POINTER_SIZE))
    if status != 0:
        _mul_error(7, cstr("multiplication failed without an exception"))
    error = ptr_add(slots, _MUL_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    index: int = _MUL_ERROR - 1
    while index >= 0:
        _mul_clear(slots, index)
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(slots)
    return status
