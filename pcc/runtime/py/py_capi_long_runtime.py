"""pcc-Python owners for the C-API's views of an int's digits and bytes.

Owned surface (stable C ABI names):

  PyLong_GetNativeLayout, PyLong_Export, PyLong_FreeExport,
  PyLongWriter_Create, PyLongWriter_Finish, PyLongWriter_Discard,
  PyLong_AsNativeBytes, PyLong_FromNativeBytes, PyLong_FromUnsignedNativeBytes,
  _PyLong_AsByteArray, _PyLong_FromByteArray

The digits C code sees are sys.int_info's: 30 bits in a 32-bit word, least
significant first. An int here holds 32-bit limbs, so an export and a writer
have a block of their own.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_BOOL,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
    PYINTOBJECT_DIGITS_OFFSET,
    PYINTOBJECT_NDIGITS_OFFSET,
    PYINTOBJECT_SIGN_OFFSET,
)

from pcc.extern import c_abi_typed_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    define_global_i32,
    free,
    global_addr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    malloc,
    memset,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
)

py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)
py_bigint_to_pyobject = extern("py_bigint_to_pyobject", (c_ptr,), c_ptr)
py_bigint_view = extern("py_bigint_view", (c_ptr, c_ptr), c_ptr)
py_number_payload = extern("py_number_payload", (c_ptr,), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
PyNumber_Index = extern("PyNumber_Index", (c_ptr,), c_ptr)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)
pcc_capi_raise_type_named = extern("pcc_capi_raise_type_named", (c_int64, c_ptr, c_ptr, c_ptr), c_void)

_DIGIT_BITS = 30
_DIGIT_MASK = 1073741823
_LIMB_MASK = 4294967295
# A digit count whose block size stays far from the end of an i64.
_DIGITS_LIMIT = 1152921504606846976

# PyLongLayout: bits_per_digit 30, digit_size 4, digits_order -1 (least
# significant first), digit_endianness -1 (little).
define_global_i32("pcc_capi_long_layout", -64482)


@c_abi_typed_export("PyLong_GetNativeLayout", "ptr", ())
def PyLong_GetNativeLayout() -> c_ptr:
    return global_addr("pcc_capi_long_layout")


def _int_view(obj, scratch) -> c_ptr:
    """An int, a bool or an int subclass instance read as a heap int,
    borrowed from it or from the 32 bytes at ``scratch``. NULL for the rest."""
    if ptr_is_null(obj):
        return null()
    if not is_tagged_int(obj):
        type_tag: int = load_i32(obj, 8)
        if type_tag != PY_TYPE_INT and type_tag != PY_TYPE_BOOL:
            obj = py_number_payload(obj)
            if ptr_is_null(obj):
                return null()
            if not is_tagged_int(obj) and load_i32(obj, 8) == PY_TYPE_FLOAT:
                return null()
    return py_bigint_view(obj, scratch)


def _limb(view, count: int, index: int) -> int:
    if index >= count:
        return 0
    return load_i32(view, PYINTOBJECT_DIGITS_OFFSET + index * 4) & _LIMB_MASK


def _limb_count(view) -> int:
    count: int = load_i32(view, PYINTOBJECT_NDIGITS_OFFSET)
    while count > 0 and load_i32(view, PYINTOBJECT_DIGITS_OFFSET + (count - 1) * 4) == 0:
        count -= 1
    return count


def _magnitude_bits(view, count: int) -> int:
    if count == 0:
        return 0
    top: int = _limb(view, count, count - 1)
    bits: int = (count - 1) * 32
    while top != 0:
        bits += 1
        top = top >> 1
    return bits


def _is_negative(view) -> int:
    return 1 if load_i32(view, PYINTOBJECT_SIGN_OFFSET) < 0 else 0


def _is_power_of_two(view, count: int) -> int:
    """Whether a nonzero magnitude has a single bit set."""
    top: int = _limb(view, count, count - 1)
    if (top & (top - 1)) != 0:
        return 0
    i: int = 0
    while i < count - 1:
        if load_i32(view, PYINTOBJECT_DIGITS_OFFSET + i * 4) != 0:
            return 0
        i += 1
    return 1


def _store_twos_complement(view, count: int, buffer, size: int, little: int) -> None:
    """The low ``size`` bytes of the value, sign-extended."""
    negative: int = _is_negative(view)
    carry: int = 1
    i: int = 0
    while i < size:
        byte: int = (_limb(view, count, i >> 2) >> ((i & 3) * 8)) & 255
        if negative != 0:
            byte = (byte ^ 255) + carry
            carry = byte >> 8
            byte = byte & 255
        store_i8(buffer, i if little != 0 else size - 1 - i, byte)
        i += 1


@c_abi_typed_export("_PyLong_AsByteArray", "i32", ("ptr", "ptr", "i64", "i32", "i32", "i32"))
def _PyLong_AsByteArray(obj, buffer, size: int, little: int, is_signed: int, with_exceptions: int) -> int:
    scratch = stack_alloc(32)
    view = _int_view(obj, scratch)
    if ptr_is_null(view):
        PyErr_BadInternalCall()
        return -1
    count: int = _limb_count(view)
    negative: int = _is_negative(view)
    if negative != 0 and is_signed == 0:
        if with_exceptions != 0:
            py_raise_owned(py_exc_new(15, cstr("can't convert negative int to unsigned")))
        return -1
    _store_twos_complement(view, count, buffer, size, little)
    bits: int = _magnitude_bits(view, count)
    room: int = size * 8
    fits: int = 1 if bits <= room else 0
    if is_signed != 0 and bits >= room and bits != 0:
        fits = 1 if negative != 0 and bits == room and _is_power_of_two(view, count) != 0 else 0
    if fits != 0:
        return 0
    if with_exceptions != 0:
        py_raise_owned(py_exc_new(15, cstr("int too big to convert")))
    return -1


@c_abi_typed_export("_PyLong_FromByteArray", "ptr", ("ptr", "i64", "i32", "i32"))
def _PyLong_FromByteArray(buffer, size: int, little: int, is_signed: int) -> c_ptr:
    result = py_bigint_alloc((size + 3) >> 2)
    if ptr_is_null(result):
        return null()
    negative: int = 0
    if size > 0 and is_signed != 0:
        negative = (load_i8(buffer, size - 1 if little != 0 else 0) >> 7) & 1
    carry: int = 1
    used: int = 0
    limb: int = 0
    i: int = 0
    while i < size:
        byte: int = load_i8(buffer, i if little != 0 else size - 1 - i) & 255
        if negative != 0:
            byte = (byte ^ 255) + carry
            carry = byte >> 8
            byte = byte & 255
        limb = limb | (byte << ((i & 3) * 8))
        i += 1
        if (i & 3) == 0 or i == size:
            store_i32(result, PYINTOBJECT_DIGITS_OFFSET + ((i - 1) >> 2) * 4, limb)
            if limb != 0:
                used = ((i - 1) >> 2) + 1
            limb = 0
    return _finish_int(result, used, negative)


def _finish_int(result, used: int, negative: int) -> c_ptr:
    store_i32(result, PYINTOBJECT_NDIGITS_OFFSET, used)
    sign: int = 0
    if used != 0:
        sign = -1 if negative != 0 else 1
    store_i32(result, PYINTOBJECT_SIGN_OFFSET, sign)
    return py_bigint_to_pyobject(result)


def _is_little(flags: int) -> int:
    if flags == -1 or (flags & 2) != 0:  # Py_ASNATIVEBYTES_NATIVE_ENDIAN
        return 1
    return flags & 1


@c_abi_typed_export("PyLong_AsNativeBytes", "i64", ("ptr", "ptr", "i64", "i32"))
def PyLong_AsNativeBytes(obj, buffer, size: int, flags: int) -> int:
    """The bytes the value takes, after its low bytes are in the buffer."""
    if ptr_is_null(obj) or size < 0:
        PyErr_BadInternalCall()
        return -1
    scratch = stack_alloc(32)
    view = _int_view(obj, scratch)
    if not ptr_is_null(view):
        return _native_bytes(view, buffer, size, flags)
    if flags == -1 or (flags & 16) == 0:  # Py_ASNATIVEBYTES_ALLOW_INDEX
        pcc_capi_raise_type_named(3, cstr("expect int, got "), obj, cstr(""))
        return -1
    number = PyNumber_Index(obj)
    if ptr_is_null(number):
        return -1
    needed: int = _native_bytes(_int_view(number, scratch), buffer, size, flags)
    py_decref(number)
    return needed


def _takes_sign_bit(view, count: int, negative: int, flags: int) -> int:
    """Whether a magnitude that fills its bytes needs no more for the sign:
    the lowest negative value, or a positive one read as unsigned."""
    if negative != 0:
        return _is_power_of_two(view, count)
    return 1 if flags == -1 or (flags & 4) != 0 else 0  # Py_ASNATIVEBYTES_UNSIGNED_BUFFER


def _native_bytes(view, buffer, size: int, flags: int) -> int:
    negative: int = _is_negative(view)
    if negative != 0 and flags != -1 and (flags & 8) != 0:  # Py_ASNATIVEBYTES_REJECT_NEGATIVE
        py_raise_owned(py_exc_new(2, cstr("Cannot convert negative int")))
        return -1
    little: int = _is_little(flags)
    count: int = _limb_count(view)
    bits: int = _magnitude_bits(view, count)
    if size > 0 and not ptr_is_null(buffer):
        _store_twos_complement(view, count, buffer, size, little)
    if bits <= _DIGIT_BITS:
        # A one-digit int answers the size of its machine word.
        if size <= 0 or ptr_is_null(buffer) or size > 8:
            return 8
        room: int = size * 8 - 1
        if bits > room and (bits != room + 1 or _takes_sign_bit(view, count, negative, flags) == 0):
            # Only the sign of a positive value has no place.
            return size + 1 if bits == room + 1 and negative == 0 else 8
        return size
    # One more bit than the magnitude: the sign's.
    needed: int = (bits >> 3) + 1
    if (size > 0 and needed == size + 1 and (bits & 7) == 0
            and _takes_sign_bit(view, count, negative, flags) != 0):
        return size
    return needed


@c_abi_typed_export("PyLong_FromNativeBytes", "ptr", ("ptr", "i64", "i32"))
def PyLong_FromNativeBytes(buffer, size: int, flags: int) -> c_ptr:
    if ptr_is_null(buffer):
        PyErr_BadInternalCall()
        return null()
    is_signed: int = 1
    if flags != -1 and (flags & 4) != 0:
        is_signed = 0
    return _PyLong_FromByteArray(buffer, size, _is_little(flags), is_signed)


@c_abi_typed_export("PyLong_FromUnsignedNativeBytes", "ptr", ("ptr", "i64", "i32"))
def PyLong_FromUnsignedNativeBytes(buffer, size: int, flags: int) -> c_ptr:
    if ptr_is_null(buffer):
        PyErr_BadInternalCall()
        return null()
    return _PyLong_FromByteArray(buffer, size, _is_little(flags), 0)


# PyLongExport: value i64@0, negative u8@8, ndigits@16, digits@24, _reserved@32.
@c_abi_typed_export("PyLong_Export", "i32", ("ptr", "ptr"))
def PyLong_Export(obj, export) -> int:
    memset(export, 0, 40)
    scratch = stack_alloc(32)
    view = _int_view(obj, scratch)
    if ptr_is_null(view):
        pcc_capi_raise_type_named(3, cstr("expect int, got "), obj, cstr(""))
        return -1
    count: int = _limb_count(view)
    bits: int = _magnitude_bits(view, count)
    negative: int = _is_negative(view)
    if bits < 64 or (bits == 64 and negative != 0 and _is_power_of_two(view, count) != 0):
        value: int = _limb(view, count, 0) | (_limb(view, count, 1) << 32)
        store_i64(export, 0, 0 - value if negative != 0 else value)
        return 0
    digits: int = (bits + _DIGIT_BITS - 1) // _DIGIT_BITS
    block = malloc(digits * 4)
    if ptr_is_null(block):
        py_raise_owned(py_exc_new(19, cstr("")))
        return -1
    i: int = 0
    while i < digits:
        at: int = i * _DIGIT_BITS
        word: int = _limb(view, count, at >> 5) | (_limb(view, count, (at >> 5) + 1) << 32)
        store_i32(block, i * 4, (word >> (at & 31)) & _DIGIT_MASK)
        i += 1
    store_i8(export, 8, negative)
    store_i64(export, 16, digits)
    store_ptr(export, 24, block)
    store_ptr(export, 32, block)
    return 0


@c_abi_typed_export("PyLong_FreeExport", "void", ("ptr",))
def PyLong_FreeExport(export) -> None:
    block: int = load_i64(export, 32)
    if block != 0:
        store_i64(export, 32, 0)
        free(int_to_ptr(block))


# A writer: negative i64@0, ndigits i64@8, then the digits C code fills.
@c_abi_typed_export("PyLongWriter_Create", "ptr", ("i32", "i64", "ptr"))
def PyLongWriter_Create(negative: int, digits: int, out) -> c_ptr:
    store_ptr(out, 0, null())
    if digits <= 0:
        py_raise_owned(py_exc_new(2, cstr("ndigits must be positive")))
        return null()
    writer = null()
    if digits < _DIGITS_LIMIT:
        writer = malloc(16 + digits * 4)
    if ptr_is_null(writer):
        py_raise_owned(py_exc_new(19, cstr("")))
        return null()
    store_i64(writer, 0, negative)
    store_i64(writer, 8, digits)
    store_ptr(out, 0, ptr_add(writer, 16))
    return writer


@c_abi_typed_export("PyLongWriter_Finish", "ptr", ("ptr",))
def PyLongWriter_Finish(writer) -> c_ptr:
    digits: int = load_i64(writer, 8)
    result = py_bigint_alloc((digits * _DIGIT_BITS + 31) >> 5)
    if ptr_is_null(result):
        free(writer)
        return null()
    pending: int = 0
    held: int = 0
    limb: int = 0
    used: int = 0
    i: int = 0
    while i < digits or held > 0:
        while held < 32 and i < digits:
            pending = pending | ((load_i32(writer, 16 + i * 4) & _DIGIT_MASK) << held)
            held += _DIGIT_BITS
            i += 1
        if (pending & _LIMB_MASK) != 0:
            store_i32(result, PYINTOBJECT_DIGITS_OFFSET + limb * 4, pending & _LIMB_MASK)
            used = limb + 1
        limb += 1
        pending = (pending >> 32) & _LIMB_MASK
        held -= 32
    value = _finish_int(result, used, load_i64(writer, 0))
    free(writer)
    return value


@c_abi_typed_export("PyLongWriter_Discard", "void", ("ptr",))
def PyLongWriter_Discard(writer) -> None:
    free(writer)
