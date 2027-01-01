"""pcc-Python runtime ported from the removed C file py_obj_ops_compare.c.

Equality / hashing / three-way compare / sorted / contains.

The earlier port had an insertion-sort bug: I used `k = 0` to "break"
the inner loop, then unconditionally wrote cur to out[k] — which
overwrote slot 0 with later elements instead of leaving them at slot
j. The fix uses a `done` flag so the post-loop k is the correct slot.

Public object type tags come from the generated ``py_abi_constants`` module.

Object layouts:
    PyStrObject:  byte_len@16 (i64), cp_len@24, hash@32 (i64, -1=unset), data@40
    PyBytesObject: byte_len@16 (i64), data@24
    PyByteArrayObject: byte_len@16 (i64), payload via py_bytes_data_ptr
    PyMemoryViewObject: base@16 (ptr)
    PyListObject: length@16   (i64),  capacity@24, items@32 (ptr)
    PyTupleObject: len@16     (i64),  items[]@24  (flex)

FNV-1a constants (verified to work in pcc-Python signed-i64):
    offset basis: 0xcbf29ce484222325 = -3750763034362895579 (signed)
    prime:        0x100000001b3      =  1099511628211
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PYLISTOBJECT_CAPACITY_OFFSET,
    PYLISTOBJECT_LENGTH_OFFSET,
    PYLISTOBJECT_SIZE,
)
from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void, c_double
from pcc.runtime.py.py_abi_constants import PYCOMPLEXOBJECT_IMAG_OFFSET, PYCOMPLEXOBJECT_REAL_OFFSET
from pcc.runtime.py.py_abi_constants import PY_OBJ_CMP_UNORDERED, C_POINTER_SIZE, DICTENTRY_KEY_OFFSET, DICTENTRY_SIZE, DICTENTRY_VALUE_OFFSET, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET, PYBYTEARRAYOBJECT_DATA_OFFSET, PYBYTESOBJECT_BYTE_LEN_OFFSET, PYBYTESOBJECT_DATA_OFFSET, PYDICTOBJECT_ENTRIES_OFFSET, PYDICTOBJECT_ENTRIES_USED_OFFSET, PYDICTOBJECT_ITEM_COUNT_OFFSET, PYFLOATOBJECT_VALUE_OFFSET, PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET, PYCLASSOBJECT_FIELD_NAMES_OFFSET, PYCLASSOBJECT_METACLASS_OFFSET, PYCLASSOBJECT_NAME_OFFSET, PYCLASSOBJECT_N_FIELDS_OFFSET, PYINSTANCEOBJECT_CLS_OFFSET, PYINSTANCEOBJECT_FIELDS_OFFSET, PYLISTOBJECT_ITEMS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET, PYSTROBJECT_BYTE_LEN_OFFSET, PYSTROBJECT_DATA_OFFSET, PYSTROBJECT_HASH_OFFSET, PYTUPLEOBJECT_ITEMS_OFFSET, PYTUPLEOBJECT_LEN_OFFSET, PY_TYPE_BOOL, PY_TYPE_BYTEARRAY, PY_TYPE_BYTES, PY_TYPE_DICT, PY_TYPE_FLOAT, PY_TYPE_INT, PY_TYPE_LIST, PY_TYPE_MEMORYVIEW, PY_TYPE_NONE, PY_TYPE_SET, PY_TYPE_STR, PY_TYPE_TUPLE, PY_TYPE_VALUEBOX
from pcc.runtime.py.py_abi_constants import PY_TYPE_CEXT_TAG_BASE, PY_TYPE_CLASS, PY_TYPE_COMPLEX, PY_TYPE_FUNC, PY_TYPE_INSTANCE, PY_TYPE_USER_CLASS_START, PY_TYPE_WEAKREF, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_SET_FROZEN
from pcc.unsafe import (
    atomic_load_i32,
    cstr,
    define_global_i32,
    free,
    malloc,
    memmove,
    memset,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_f64,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_left_i64,
    logical_shift_right_i64,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i8,
    store_ptr,
    store_i64,
    strlen,
    untag_int,
    wrapping_mul_i64,
)

py_int_value_i64     = extern("py_int_value_i64",     (c_ptr,),                    c_int64)
py_int_from_i64      = extern("py_int_from_i64",      (c_int64,),                  c_ptr)
py_int_cmp           = extern("py_int_cmp",           (c_ptr, c_ptr),              c_int32)
py_int_f64_cmp       = extern("py_int_f64_cmp",       (c_ptr, c_double),           c_int64)
py_int_neg           = extern("py_int_neg",           (c_ptr,),                    c_ptr)
py_float_from_f64    = extern("py_float_from_f64",    (c_double,),                 c_ptr)
py_float_to_f64      = extern("py_float_to_f64",      (c_ptr,),                    c_double)

py_set_issubset      = extern("py_set_issubset",      (c_ptr, c_ptr),              c_int64)
py_set_issuperset    = extern("py_set_issuperset",    (c_ptr, c_ptr),              c_int64)
py_set_len           = extern("py_set_len",           (c_ptr,),                    c_int64)
py_str_eq            = extern("py_str_eq",            (c_ptr, c_ptr),              c_int32)
py_str_contains      = extern("py_str_contains",      (c_ptr, c_ptr),              c_int32)
py_str_contains_item = extern("py_str_contains_item", (c_ptr, c_ptr),              c_int64)
py_bytes_find        = extern("py_bytes_find",        (c_ptr, c_ptr),              c_int64)
py_bytes_payload     = extern("py_bytes_payload",     (c_ptr,),                    c_ptr)
py_obj_has_index     = extern("py_obj_has_index",     (c_ptr,),                    c_int64)
py_obj_index         = extern("py_obj_index",         (c_ptr,),                    c_ptr)
py_bytes_data_ptr    = extern("py_bytes_data_ptr",    (c_ptr,),                    c_ptr)
py_bytes_len         = extern("py_bytes_len",         (c_ptr,),                    c_int64)
py_memoryview_equal  = extern("py_memoryview_equal",  (c_ptr, c_ptr),              c_int64)
py_memoryview_hash   = extern("py_memoryview_hash",   (c_ptr,),                    c_int64)
py_str_len           = extern("py_str_len",           (c_ptr,),                    c_int64)

py_stack_exhausted   = extern("py_stack_exhausted",   (c_ptr,),                    c_int64)
py_list_new          = extern("py_list_new",          (c_int64,),                  c_ptr)
py_list_append       = extern("py_list_append",       (c_ptr, c_ptr),              c_void)
py_list_get          = extern("py_list_get",          (c_ptr, c_int64),            c_ptr)
py_list_set          = extern("py_list_set",          (c_ptr, c_int64, c_ptr),     c_void)
py_list_len          = extern("py_list_len",          (c_ptr,),                    c_int64)
py_list_contains     = extern("py_list_contains",     (c_ptr, c_ptr),              c_int64)
py_dict_keys         = extern("py_dict_keys",         (c_ptr,),                    c_ptr)

py_tuple_get         = extern("py_tuple_get",         (c_ptr, c_int64),            c_ptr)
py_tuple_len         = extern("py_tuple_len",         (c_ptr,),                    c_int64)

py_dict_view_contains = extern("py_dict_view_contains", (c_ptr, c_int64, c_ptr), c_int64)
py_dict_view_kind = extern("py_dict_view_kind", (c_ptr,), c_int64)
py_range_contains = extern("py_range_contains", (c_ptr, c_ptr), c_int64)
py_range_is = extern("py_range_is", (c_ptr,), c_int64)
py_dict_view_list = extern("py_dict_view_list", (c_ptr,), c_ptr)
py_dict_contains     = extern("py_dict_contains",     (c_ptr, c_ptr),              c_int64)
py_dict_get          = extern("py_dict_get",          (c_ptr, c_ptr),              c_ptr)
py_set_contains      = extern("py_set_contains",      (c_ptr, c_ptr),              c_int64)
py_set_tables_equal = extern("py_set_tables_equal", (c_ptr, c_ptr), c_int64)
py_bound_method_function = extern("py_bound_method_function", (c_ptr,), c_ptr)
py_bound_method_self = extern("py_bound_method_self", (c_ptr,), c_ptr)
py_obj_identity_hash = extern("py_obj_identity_hash", (c_ptr,), c_int64)
py_set_is_frozen = extern("py_set_is_frozen", (c_ptr,), c_int64)
py_frozenset_hash = extern("py_frozenset_hash", (c_ptr,), c_int64)

py_obj_len           = extern("py_obj_len",           (c_ptr,),                    c_int64)
py_err_occurred      = extern("py_err_occurred",      (),                          c_int64)
py_clear_exception   = extern("py_clear_exception",   (),                          c_void)
py_obj_iter          = extern("py_obj_iter",          (c_ptr,),                    c_ptr)
py_obj_iter_next          = extern("py_obj_iter_next",          (c_ptr,),                    c_ptr)
py_obj_private_for_begin = extern("py_obj_private_for_begin", (c_ptr, c_ptr), c_ptr)
py_obj_private_for_next = extern("py_obj_private_for_next", (c_ptr, c_ptr), c_ptr)
pcc_numbers_extreme_alone = extern("pcc_numbers_extreme_alone", (c_ptr, c_int64), c_ptr)
py_current_exception = extern("py_current_exception", (),                          c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,),                  c_ptr)
py_exc_matches       = extern("py_exc_matches",       (c_ptr, c_ptr),              c_int64)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_obj_getitem       = extern("py_obj_getitem",       (c_ptr, c_ptr),              c_ptr)

py_user_hash_dispatch = extern("py_user_hash_dispatch", (c_ptr, c_ptr),            c_int64)
py_instance_hash_function = extern("py_instance_hash_function", (c_ptr, c_ptr, c_ptr), c_ptr)
py_instance_plain_hash = extern("py_instance_plain_hash", (c_ptr, c_ptr), c_int64)
py_user_hash_result = extern("py_user_hash_result", (c_ptr, c_ptr), c_int64)
py_user_contains_dispatch = extern("py_user_contains_dispatch", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_special_state = extern("py_obj_special_state", (c_ptr, c_ptr), c_int64)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_user_eq_dispatch = extern("py_user_eq_dispatch", (c_ptr, c_ptr),               c_int64)
# CPython weakref_hash/weakref_richcompare: referent hash and equality.
py_weakref_hash = extern("py_weakref_hash", (c_ptr,), c_int64)
py_weakref_eq = extern("py_weakref_eq", (c_ptr, c_ptr), c_int64)
py_user_order_dispatch = extern("py_user_order_dispatch", (c_ptr, c_ptr, c_int64), c_int64)
py_instances_compare_function = extern(
    "py_instances_compare_function", (c_ptr, c_ptr, c_int64, c_ptr), c_ptr
)
py_user_richcompare_dispatch = extern(
    "py_user_richcompare_dispatch", (c_ptr, c_ptr, c_int64, c_ptr), c_ptr
)

pcc_gc_load_ptr      = extern("pcc_gc_load_ptr",      (c_ptr, c_ptr),              c_ptr)
pcc_gc_load_borrowed_ptr = extern("pcc_gc_load_borrowed_ptr", (c_ptr, c_ptr),      c_ptr)
pcc_gc_retain        = extern("pcc_gc_retain",        (c_ptr,),                    c_ptr)
pcc_gc_release       = extern("pcc_gc_release",       (c_ptr,),                    c_void)
pcc_gc_scheduler_root_unregister_handle = extern(
    "pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void
)
py_exc_new           = extern("py_exc_new",           (c_int64, c_ptr),            c_ptr)
py_raise             = extern("py_raise",             (c_ptr,),                    c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_user_abs_dispatch = extern("py_user_abs_dispatch", (c_ptr,),                    c_ptr)
py_complex_abs = extern("py_complex_abs", (c_ptr,), c_ptr)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,),       c_int64)
pcc_capi_cext_unary_number = extern("pcc_capi_cext_unary_number", (c_ptr, c_int64), c_ptr)
pcc_capi_cext_object_hash = extern("pcc_capi_cext_object_hash", (c_ptr, c_ptr), c_int64)
pcc_capi_cext_object_contains = extern(
    "pcc_capi_cext_object_contains", (c_ptr, c_ptr), c_int64
)
pcc_capi_cext_richcompare_bool = extern(
    "pcc_capi_cext_richcompare_bool", (c_ptr, c_ptr, c_int64), c_int64
)
pcc_capi_cext_richcompare_object = extern(
    "pcc_capi_cext_richcompare_object", (c_ptr, c_ptr, c_int64), c_ptr
)
py_err_occurred      = extern("py_err_occurred",      (),                          c_int64)
py_incref            = extern("py_incref",            (c_ptr,),                    c_void)
py_decref            = extern("py_decref",            (c_ptr,),                    c_void)
py_obj_type_name     = extern("py_obj_type_name",     (c_ptr,),                    c_ptr)
py_str_utf8          = extern("py_str_utf8",          (c_ptr,),                    c_ptr)
py_str_byte_len      = extern("py_str_byte_len",      (c_ptr,),                    c_int64)
py_str_payload       = extern("py_str_payload",       (c_ptr,),                    c_ptr)
py_tuple_payload     = extern("py_tuple_payload",     (c_ptr,),                    c_ptr)
py_number_payload    = extern("py_number_payload",    (c_ptr,),                    c_ptr)
py_bytes_payload     = extern("py_bytes_payload",     (c_ptr,),                    c_ptr)
py_bytearray_payload = extern("py_bytearray_payload", (c_ptr,),                    c_ptr)
py_instance_kept_value = extern("py_instance_kept_value", (c_ptr,), c_ptr)
py_list_payload      = extern("py_list_payload",      (c_ptr,),                    c_ptr)
py_dict_payload      = extern("py_dict_payload",      (c_ptr,),                    c_ptr)
py_set_payload       = extern("py_set_payload",       (c_ptr,),                    c_ptr)
pcc_object_ne_comes_first = extern("pcc_object_ne_comes_first", (c_ptr, c_ptr), c_int64)
py_user_special_dispatch = extern(
    "py_user_special_dispatch", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_ptr
)


def _type_of(o) -> int:
    if is_tagged_int(o) != 0:
        return PY_TYPE_INT
    return load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _is_bool(o) -> int:
    if ptr_eq(o, global_load_ptr("py_True")) != 0:
        return 1
    if ptr_eq(o, global_load_ptr("py_False")) != 0:
        return 1
    return 0


def _cstr_eq(a, b) -> int:
    # Byte-by-byte NUL-terminated compare, inlined to avoid pulling
    # the substrate strcmp helper into an active runtime module
    # (the substrate-helper boundary is enforced by
    # test_runtime_substrate_spike.py).
    if ptr_eq(a, b) != 0:
        return 1
    if ptr_is_null(a) != 0:
        return 0
    if ptr_is_null(b) != 0:
        return 0
    i: int = 0
    while True:
        ca: int = load_i8(a, i) & 255
        cb: int = load_i8(b, i) & 255
        if ca != cb:
            return 0
        if ca == 0:
            return 1
        i = i + 1


def _valuebox_classes_eq(a, b) -> int:
    if ptr_eq(a, b) != 0:
        if ptr_is_null(a) == 0:
            return 1
        return 0
    if ptr_is_null(a) != 0:
        return 0
    if ptr_is_null(b) != 0:
        return 0
    if _cstr_eq(
        load_ptr(a, PYCLASSOBJECT_NAME_OFFSET),
        load_ptr(b, PYCLASSOBJECT_NAME_OFFSET),
    ) == 0:
        return 0
    n_fields: int = load_i32(a, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields != load_i32(b, PYCLASSOBJECT_N_FIELDS_OFFSET):
        return 0
    if n_fields < 0:
        return 0
    field_names_a = load_ptr(a, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    field_names_b = load_ptr(b, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    i: int = 0
    while i < n_fields:
        fa = null()
        fb = null()
        if ptr_is_null(field_names_a) == 0:
            fa = load_ptr(field_names_a, i * C_POINTER_SIZE)
        if ptr_is_null(field_names_b) == 0:
            fb = load_ptr(field_names_b, i * C_POINTER_SIZE)
        if _cstr_eq(fa, fb) == 0:
            return 0
        i = i + 1
    return 1


def _is_int_like_tag(tag: int) -> int:
    if tag == PY_TYPE_INT:
        return 1
    if tag == PY_TYPE_BOOL:
        return 1
    return 0


def _bool_as_i64(o) -> int:
    if ptr_eq(o, global_load_ptr("py_True")) != 0:
        return 1
    return 0


def _int_or_bool_as_i64(o) -> int:
    if _is_bool(o) != 0:
        return _bool_as_i64(o)
    return py_int_value_i64(o)


def _is_bytes_like_tag(tag: int) -> int:
    if tag == PY_TYPE_BYTES:
        return 1
    if tag == PY_TYPE_BYTEARRAY:
        return 1
    if tag == PY_TYPE_MEMORYVIEW:
        return 1
    return 0


def _bytes_len(o) -> int:
    if _type_of(o) == PY_TYPE_MEMORYVIEW:
        return py_bytes_len(o)
    return load_i64(o, PYBYTESOBJECT_BYTE_LEN_OFFSET)


def _bytes_data_ptr(o):
    tag: int = _type_of(o)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
        return py_bytes_data_ptr(o)
    return ptr_add(o, PYBYTESOBJECT_DATA_OFFSET)


def _dict_key(d, entries, off: int):
    k = load_ptr(entries, off + DICTENTRY_KEY_OFFSET)
    if ptr_is_null(k) != 0:
        return k
    return pcc_gc_load_ptr(d, ptr_add(entries, off + DICTENTRY_KEY_OFFSET))


def _dict_value(d, entries, off: int):
    v = load_ptr(entries, off + DICTENTRY_VALUE_OFFSET)
    if ptr_is_null(v) != 0:
        return v
    return pcc_gc_load_ptr(d, ptr_add(entries, off + DICTENTRY_VALUE_OFFSET))


_memcmp = extern("memcmp", (c_ptr, c_ptr, c_int64), c_int32)


def _bytes_cmp(a, b) -> int:
    la: int = _bytes_len(a)
    lb: int = _bytes_len(b)
    n: int = la
    if lb < n:
        n = lb
    da = _bytes_data_ptr(a)
    db = _bytes_data_ptr(b)
    if ptr_is_null(da) != 0 or ptr_is_null(db) != 0:
        return 0  # A view without adjacent bytes: BufferError is set.
    if n > 0:
        order: int = _memcmp(da, db, n)
        if order != 0:
            return -1 if order < 0 else 1
    if la < lb:
        return -1
    if la > lb:
        return 1
    return 0


# ---- FNV-1a ---------------------------------------------------------

# CPython's numeric hash: every value is reduced modulo the Mersenne prime
# P = 2**61 - 1 so that ``x == y`` implies ``hash(x) == hash(y)`` across int,
# bool and float (``hash(1) == hash(1.0) == hash(True) == 1``).  Mirrors
# ``long_hash`` / ``_Py_HashDouble`` in Objects/longobject.c and
# Python/pyhash.c.  The port used to hash a float by its raw IEEE bits,
# so ``d[1.0]`` missed the entry stored under ``d[1]`` and ``{1: a, 1.0: b}``
# held two keys.


def _hash_i64(v: int) -> int:
    if v == -9223372036854775808:
        # |v| overflows i64; 2**63 mod P == 4.
        return -4
    if v >= 0 and v < 2305843009213693951:
        return v
    neg: int = 0
    mag: int = v
    if v < 0:
        neg = 1
        mag = -v
    x: int = mag % 2305843009213693951
    if neg != 0:
        x = -x
    if x == -1:
        x = -2
    return x


def _hash_bigint(o) -> int:
    """hash() of a heap int: its value modulo 2**61 - 1, as CPython.

    Base-2**32 digits fold from the most significant one; multiplying by
    2**32 modulo 2**61 - 1 is a 61-bit rotation because 2**61 == 1 (mod P).
    """
    x: int = 0
    index: int = load_i32(o, PYINTOBJECT_NDIGITS_OFFSET) - 1
    while index >= 0:
        digit: int = load_i32(o, PYINTOBJECT_DIGITS_OFFSET + index * 4) & 4294967295
        x = (logical_shift_left_i64(x, 32) & 2305843009213693951) | logical_shift_right_i64(x, 29)
        x = x + digit
        if x >= 2305843009213693951:
            x = x - 2305843009213693951
        index = index - 1
    if load_i32(o, PYINTOBJECT_SIGN_OFFSET) < 0:
        x = -x
    if x == -1:
        x = -2
    return x


def _hash_f64_bits(bits: int, o) -> int:
    # value = (-1)**sign * mant * 2**e with mant < 2**53, so
    # hash = mant * 2**e mod P, and because 2**61 == 1 (mod P) the power of
    # two is a 61-bit rotation by ``e mod 61``.
    #
    # Both rotations shift with the wrapping ``logical_shift_left_i64``, as
    # CPython does in ``Py_uhash_t``.  A plain ``<<`` on an unbounded lane
    # compiles to an exact big-int shift: the NaN pointer rotation then
    # overflowed the i64 lane (``{nan}`` raised OverflowError for any object
    # address with a low nibble set), and every float hash boxed a big int.
    sign: int = 1
    if bits < 0:
        sign = -1
    exp: int = logical_shift_right_i64(bits, 52) & 2047
    frac: int = bits & 4503599627370495
    if exp == 2047:
        if frac == 0:
            return 314159 * sign
        # nan hashes by identity (CPython >= 3.10: _Py_HashPointer).
        p: int = ptr_to_int(o)
        h: int = logical_shift_right_i64(p, 4) | logical_shift_left_i64(p, 60)
        if h == -1:
            h = -2
        return h
    mant: int = frac
    e: int = 0
    if exp == 0:
        if frac == 0:
            return 0
        e = -1074
    else:
        mant = frac | 4503599627370496
        e = exp - 1075
    k: int = ((e % 61) + 61) % 61
    x: int = mant
    if k != 0:
        x = (logical_shift_left_i64(x, k) & 2305843009213693951) | logical_shift_right_i64(
            x, 61 - k
        )
    x = x * sign
    if x == -1:
        x = -2
    return x


@c_abi_export("pcc_hash_f64_bits")
def pcc_hash_f64_bits(bits: int, o) -> int:
    # The C-API ``_Py_HashDouble(o, v)`` for ``bits == f64_bits(v)``.  Sharing
    # this one implementation keeps ``_Py_HashDouble(NULL, 2.0) == hash(2)``.
    return _hash_f64_bits(bits, o)


def _fnv1a(p, n: int) -> int:
    # 0xcbf29ce484222325 as signed i64.
    h: int = -3750763034362895579
    i: int = 0
    while i < n:
        b: int = load_i8(p, i) & 0xFF
        h = h ^ b
        # Multiply with i64 wrap. Signed mul wraps the same as unsigned.
        h = h * 1099511628211
        i = i + 1
    if h == -1:
        return -2
    return h


# ---- Three-way compare (recursive over containers) ------------------

def _byte_order_of_word(left: int, right: int) -> int:
    """The order of two different little-endian words by their first
    differing byte, as memcmp orders them: -1 or 1."""
    difference: int = left ^ right
    shift: int = 0
    if (difference & 0xFFFFFFFF) == 0:
        shift = 32
    if ((difference >> shift) & 0xFFFF) == 0:
        shift = shift + 16
    if ((difference >> shift) & 0xFF) == 0:
        shift = shift + 8
    if ((left >> shift) & 0xFF) < ((right >> shift) & 0xFF):
        return -1
    return 1


def _str_threeway(a, b) -> int:
    """-1, 0 or 1 for two str objects: UTF-8 byte order is code point order.

    The common prefix is scanned a word at a time (both data blocks start at
    offset 40, so the loads stay aligned), then four bytes, then single
    bytes. Short keys sharing a prefix ("word17", "word23") are the usual
    case of a sort, and none of them reaches a whole word.
    """
    la: int = load_i64(a, PYSTROBJECT_BYTE_LEN_OFFSET)
    lb: int = load_i64(b, PYSTROBJECT_BYTE_LEN_OFFSET)
    n: int = la
    if lb < n:
        n = lb
    da = ptr_add(a, PYSTROBJECT_DATA_OFFSET)
    db = ptr_add(b, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    w_end: int = n - 7
    while i < w_end:
        wa: int = load_i64(da, i)
        wb: int = load_i64(db, i)
        if wa != wb:
            return _byte_order_of_word(wa, wb)
        i = i + 8
    if i + 4 <= n:
        ha: int = load_i32(da, i) & 0xFFFFFFFF
        hb: int = load_i32(db, i) & 0xFFFFFFFF
        if ha != hb:
            return _byte_order_of_word(ha, hb)
        i = i + 4
    while i < n:
        ba: int = load_i8(da, i) & 0xFF
        bb: int = load_i8(db, i) & 0xFF
        if ba != bb:
            return -1 if ba < bb else 1
        i = i + 1
    if la < lb:
        return -1
    if la > lb:
        return 1
    return 0


def _cmp_threeway(a, b) -> int:
    if ptr_eq(a, b) != 0:
        if ptr_is_null(a) == 0 and _type_of(a) == PY_TYPE_FLOAT:
            same_float: float = py_float_to_f64(a)
            if same_float != same_float:
                return PY_OBJ_CMP_UNORDERED
        return 0
    if ptr_is_null(a) != 0:
        if ptr_is_null(b) != 0:
            return 0
        return -1
    if ptr_is_null(b) != 0:
        return 1

    ta: int = _type_of(a)
    tb: int = _type_of(b)
    a_is_int: int = _is_int_like_tag(ta)
    b_is_int: int = _is_int_like_tag(tb)

    if a_is_int != 0:
        if b_is_int != 0:
            if ta == PY_TYPE_INT:
                if tb == PY_TYPE_INT:
                    return py_int_cmp(a, b)
            av: int = _int_or_bool_as_i64(a)
            bv: int = _int_or_bool_as_i64(b)
            if av < bv:
                return -1
            if av > bv:
                return 1
            return 0

    # Numeric with at least one float (pure int/int handled above). Without
    # this, float vs int / float vs float fell through to the final
    # ``return 0`` (treated as equal), so boxed-float comparisons via
    # py_obj_lt/gt were wrong. An int orders against a float by exact value,
    # as in CPython: converting it to a double first put 2**53 + 1 level with
    # 2**53.0.
    if ta == PY_TYPE_FLOAT:
        fa: float = py_float_to_f64(a)
        if tb == PY_TYPE_FLOAT:
            fb: float = py_float_to_f64(b)
            if fa != fa or fb != fb:
                return PY_OBJ_CMP_UNORDERED
            if fa < fb:
                return -1
            if fa > fb:
                return 1
            return 0
        if b_is_int != 0:
            # py_int_f64_cmp orders the int first; flip it back.
            flipped: int = py_int_f64_cmp(b, fa)
            if flipped == PY_OBJ_CMP_UNORDERED:
                return flipped
            return 0 - flipped
    elif tb == PY_TYPE_FLOAT:
        if a_is_int != 0:
            return py_int_f64_cmp(a, py_float_to_f64(b))

    if ta == PY_TYPE_STR:                       # STR
        if tb == PY_TYPE_STR:
            return _str_threeway(a, b)

    if _is_bytes_like_tag(ta) != 0:
        if _is_bytes_like_tag(tb) != 0:
            return _bytes_cmp(a, b)

    if ta == PY_TYPE_TUPLE:                       # TUPLE
        if tb == PY_TYPE_TUPLE:
            la: int = py_tuple_len(a)
            lb: int = py_tuple_len(b)
            n: int = la
            if lb < n:
                n = lb
            i: int = 0
            while i < n:
                ea = py_tuple_get(a, i)
                eb = py_tuple_get(b, i)
                r: int = 0
                if ptr_eq(ea, eb) == 0:
                    r = _cmp_threeway(ea, eb)
                py_decref(ea)
                py_decref(eb)
                if r != 0:
                    return r
                i = i + 1
            if la < lb:
                return -1
            if la > lb:
                return 1
            return 0

    if ta == PY_TYPE_LIST:                       # LIST
        if tb == PY_TYPE_LIST:
            la: int = py_list_len(a)
            lb: int = py_list_len(b)
            n: int = la
            if lb < n:
                n = lb
            i: int = pcc_list_same_run(a, b, 0)
            while i < n:
                ea = py_list_get(a, i)
                eb = py_list_get(b, i)
                r: int = 0
                if ptr_eq(ea, eb) == 0:
                    r = _cmp_threeway(ea, eb)
                py_decref(ea)
                py_decref(eb)
                if r != 0:
                    return r
                i = i + 1
            if la < lb:
                return -1
            if la > lb:
                return 1
            return 0

    if ta == PY_TYPE_NONE:
        if tb == PY_TYPE_NONE:
            return 0

    return 0


def _abs_operand_error(o):
    # CPython: "bad operand type for abs(): 'str'".
    message = stack_alloc(160)
    prefix = cstr("bad operand type for abs(): '")
    length: int = _order_message_append(message, 0, prefix, strlen(prefix))
    length = _order_message_type(message, length, o)
    store_i8(message, length, 39)
    store_i8(message, length + 1, 0)
    py_raise_owned(py_exc_new(3, message))
    return null()


def _class_has_methods(o, tag: int) -> int:
    """Whether a class written in Python may define the special methods of
    ``o``: an instance, or a class with a metaclass of its own."""
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        return 1
    if tag == PY_TYPE_CLASS and ptr_is_null(load_ptr(o, PYCLASSOBJECT_METACLASS_OFFSET)) == 0:
        return 1
    return 0


def _one_is_instance(ta: int, tb: int) -> int:
    """Whether a class of the program may be that of one of the two."""
    return 1 if ta == PY_TYPE_INSTANCE or tb == PY_TYPE_INSTANCE or ta >= PY_TYPE_USER_CLASS_START or tb >= PY_TYPE_USER_CLASS_START else 0


def _functions_compare(a, b, op: int) -> int:
    """``a <op> b`` (0..5) in a boolean context, where functions of the
    program and ``object`` compare them: 1/0, 0 with an exception set, or
    _ORDER_UNSUPPORTED, with nothing called, when they do not."""
    selected = stack_alloc(8)
    result = py_instances_compare_function(a, b, op, selected)
    chosen: int = load_i64(selected, 0)
    if chosen == 0:
        return _ORDER_UNSUPPORTED
    if chosen != 1:
        return _compare_declined(a, b, op, chosen)
    if ptr_is_null(result) != 0:
        return 0
    truth: int = py_obj_truthy(result)
    py_decref(result)
    return 1 if truth > 0 and py_err_occurred() == 0 else 0


def _compare_declined(a, b, op: int, chosen: int) -> int:
    """_compare_after_methods for what py_instances_compare_function said."""
    if chosen != 5:
        return _compare_after_methods(a, b, op, chosen)
    # The methods of an item can drop every other reference to an operand.
    py_incref(a)
    py_incref(b)
    answer: int = _compare_after_methods(a, b, op, 0)
    py_decref(b)
    py_decref(a)
    return answer


@c_abi_export("py_obj_abs")
def py_obj_abs(o):
    if ptr_is_null(o) != 0:
        py_raise_owned(py_exc_new(3, cstr("bad operand type for abs()")))
        return null()
    if is_tagged_int(o) != 0:
        ivalue: int = py_int_value_i64(o)
        if ivalue < 0:
            return py_int_neg(o)
        return py_int_from_i64(ivalue)
    tag: int = _type_of(o)
    if tag == PY_TYPE_BOOL:                      # BOOL
        return py_int_from_i64(_bool_as_i64(o))
    if tag == PY_TYPE_INT:                      # INT
        if load_i32(o, PYINTOBJECT_SIGN_OFFSET) < 0:
            return py_int_neg(o)
        py_incref(o)
        return o
    if tag == PY_TYPE_FLOAT:                      # FLOAT
        fvalue: float = py_float_to_f64(o)
        # Sign-bit clear: -0.0 and a negative NaN compare false against zero.
        return py_float_from_f64(abs(fvalue))
    if tag == PY_TYPE_COMPLEX:
        return py_complex_abs(o)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        # nb_absolute alone decides: an __abs__ further along the MRO of a
        # type that takes its number table from another base does not count.
        magnitude = pcc_capi_cext_unary_number(o, 64)
        if ptr_is_null(magnitude) == 0 or py_err_occurred() != 0:
            return magnitude
    elif _class_has_methods(o, tag) != 0:
        r = py_user_abs_dispatch(o)
        if ptr_is_null(r) == 0:
            return r
        if py_err_occurred() != 0:
            return null()
    return _abs_operand_error(o)


# ---- Equality -------------------------------------------------------

@c_abi_export("py_obj_eq")
def py_obj_eq(a, b) -> int:
    # Container identity-or-equality is distinct from a direct value operator.
    if ptr_eq(a, b) != 0:
        return 1
    return py_obj_eq_value(a, b)


@c_abi_export("py_obj_ne_value")
def py_obj_ne_value(a, b) -> int:
    """``a != b`` in a boolean context: 0 or 1, 0 with an error raised.

    The selected ``__ne__`` answers, so a class that inherits str's while
    defining only ``__eq__`` compares by str's. Without one, ``object``'s
    ``__ne__`` inverts ``__eq__``, which is ``py_obj_eq_value``'s protocol.
    """
    if ptr_is_null(a) == 0 and ptr_is_null(b) == 0:
        ta: int = _type_of(a)
        tb: int = _type_of(b)
        if _one_is_instance(ta, tb) != 0:
            differs: int = _functions_compare(a, b, 3)
            if differs != _ORDER_UNSUPPORTED:
                return differs
        if _class_has_methods(a, ta) != 0 or _class_has_methods(b, tb) != 0:
            if (pcc_capi_is_cext_type_tag(ta) == 0
                    and pcc_capi_is_cext_type_tag(tb) == 0
                    and _slice_pair(a, b) == 0):
                result = py_obj_richcompare(a, b, 3)
                if ptr_is_null(result) != 0:
                    return 0
                truth: int = py_obj_truthy(result)
                py_decref(result)
                return 1 if truth > 0 else 0
    equal: int = py_obj_eq_value(a, b)
    if py_err_occurred() != 0:
        return 0
    return 1 if equal == 0 else 0


def _complex_numeric_equal(z, other, tag: int) -> int:
    """Return -1 to defer to the other object's comparison protocol."""
    real: float = load_f64(z, PYCOMPLEXOBJECT_REAL_OFFSET)
    imag: float = load_f64(z, PYCOMPLEXOBJECT_IMAG_OFFSET)
    if tag == PY_TYPE_COMPLEX:
        return 1 if (real == load_f64(other, PYCOMPLEXOBJECT_REAL_OFFSET)
                     and imag == load_f64(other, PYCOMPLEXOBJECT_IMAG_OFFSET)) else 0
    if tag == PY_TYPE_FLOAT:
        return 1 if imag == 0.0 and real == py_float_to_f64(other) else 0
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        # Converting a wide integer to double can lose low bits or overflow.
        return 1 if imag == 0.0 and py_int_f64_cmp(other, real) == 0 else 0
    return -1


def _bound_methods_equal(a, b) -> int:
    """method_richcompare: equal callables bound to the same object."""
    a_function = py_bound_method_function(a)
    b_function = py_bound_method_function(b)
    equal: int = 0
    if ptr_is_null(a_function) == 0 and ptr_is_null(b_function) == 0:
        a_self = py_bound_method_self(a)
        b_self = py_bound_method_self(b)
        if ptr_eq(a_self, b_self) != 0:
            equal = 1
            if ptr_eq(a_function, b_function) == 0:
                equal = py_obj_eq_value(a_function, b_function)
        if ptr_is_null(a_self) == 0:
            py_decref(a_self)
        if ptr_is_null(b_self) == 0:
            py_decref(b_self)
    if ptr_is_null(a_function) == 0:
        py_decref(a_function)
    if ptr_is_null(b_function) == 0:
        py_decref(b_function)
    return equal


@c_abi_export("py_obj_eq_value")
def py_obj_eq_value(a, b) -> int:
    # Two strings, and two ints that are immediates, are most of the calls.
    # pcc/proof/plain_contains.py: the rest says the same of them.
    if ptr_is_null(a) == 0 and ptr_is_null(b) == 0:
        if is_tagged_int(a) == 0 and is_tagged_int(b) == 0:
            if load_i32(a, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR and load_i32(b, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
                return py_str_eq(a, b)
        elif is_tagged_int(a) != 0 and is_tagged_int(b) != 0:
            return 1 if ptr_eq(a, b) != 0 else 0
    return _eq_value_asked(a, b)


def _eq_value_asked(a, b) -> int:
    if ptr_is_null(a) != 0:
        if ptr_is_null(b) != 0:
            return 1
        return 0
    if ptr_is_null(b) != 0:
        return 0

    ta: int = _type_of(a)
    tb: int = _type_of(b)
    if _one_is_instance(ta, tb) != 0:
        equal: int = _functions_compare(a, b, 2)
        if equal != _ORDER_UNSUPPORTED:
            return equal
        if _slice_pair(a, b) != 0:
            return _slice_compare_bit(a, b, 2)
    if ptr_eq(a, b) != 0:
        # A live weakref delegates even self-comparison to its referent.
        if (ta != PY_TYPE_FLOAT and ta != PY_TYPE_COMPLEX and ta != PY_TYPE_INSTANCE
                and ta != PY_TYPE_WEAKREF and ta != PY_TYPE_MEMORYVIEW and _class_has_methods(a, ta) == 0):
            return 1

    # numpy / C-extension scalar ==: drive its tp_richcompare (Py_EQ=2), same as
    # py_obj_lt/le/gt/ge already do. Without this a[i] == 3 fell through to the
    # default not-equal and returned False even when the values matched.
    if pcc_capi_is_cext_type_tag(ta) != 0:
        if pcc_capi_cext_richcompare_bool(a, b, 2) > 0:
            return 1
        return 0
    if pcc_capi_is_cext_type_tag(tb) != 0:
        if pcc_capi_cext_richcompare_bool(a, b, 2) > 0:
            return 1
        return 0

    if ta == PY_TYPE_BOOL:                       # BOOL ↔ BOOL: distinct singletons
        if tb == PY_TYPE_BOOL:
            return 0

    if ta == PY_TYPE_STR:                       # STR
        if tb == PY_TYPE_STR:
            if py_str_eq(a, b) != 0:
                return 1
            return 0

    a_int: int = 0
    if ta == PY_TYPE_BOOL or ta == PY_TYPE_INT:
        a_int = 1
    b_int: int = 0
    if tb == PY_TYPE_BOOL or tb == PY_TYPE_INT:
        b_int = 1

    if a_int != 0:
        if b_int != 0:
            if ta == PY_TYPE_INT:
                if tb == PY_TYPE_INT:
                    if py_int_cmp(a, b) == 0:
                        return 1
                    return 0
            if _int_or_bool_as_i64(a) == _int_or_bool_as_i64(b):
                return 1
            return 0

    # Numeric with at least one float (pure int/int handled above).
    # py_obj_eq had no FLOAT (tag 3) branch, so float==float and float==int
    # fell through to the default ``return 0`` (not-equal) — e.g.
    # ``(c.v / c.w) == 2.5`` was False. Mirrors the float arm of
    # _cmp_threeway: an int equals a float only at exactly the same value.
    if ta == PY_TYPE_FLOAT:
        if tb == PY_TYPE_FLOAT:
            if py_float_to_f64(a) == py_float_to_f64(b):
                return 1
            return 0
        if b_int != 0:
            if py_int_f64_cmp(b, py_float_to_f64(a)) == 0:
                return 1
            return 0
    elif tb == PY_TYPE_FLOAT:
        if a_int != 0:
            if py_int_f64_cmp(a, py_float_to_f64(b)) == 0:
                return 1
            return 0

    if ta == PY_TYPE_COMPLEX:
        answer: int = _complex_numeric_equal(a, b, tb)
        if answer >= 0:
            return answer
    elif tb == PY_TYPE_COMPLEX:
        reflected: int = _complex_numeric_equal(b, a, ta)
        if reflected >= 0:
            return reflected

    if ta == PY_TYPE_MEMORYVIEW or (tb == PY_TYPE_MEMORYVIEW and _is_bytes_like_tag(ta) != 0):
        viewed: int = py_memoryview_equal(a, b)
        if viewed != 2:
            return 1 if viewed == 1 else 0
    elif _is_bytes_like_tag(ta) != 0:
        if _is_bytes_like_tag(tb) != 0:
            if _bytes_cmp(a, b) == 0:
                return 1
            return 0

    if ta == PY_TYPE_TUPLE:                       # TUPLE
        if tb == PY_TYPE_TUPLE:
            la: int = load_i64(a, PYTUPLEOBJECT_LEN_OFFSET)
            lb: int = load_i64(b, PYTUPLEOBJECT_LEN_OFFSET)
            if la != lb:
                return 0
            i: int = 0
            while i < la:
                ea = pcc_gc_load_ptr(a, ptr_add(a, PYTUPLEOBJECT_ITEMS_OFFSET + i * 8))
                eb = pcc_gc_load_ptr(b, ptr_add(b, PYTUPLEOBJECT_ITEMS_OFFSET + i * 8))
                if ptr_eq(ea, eb) == 0:
                    if is_tagged_int(ea) != 0 and is_tagged_int(eb) != 0:
                        return 0
                    if is_tagged_int(ea) == 0 and is_tagged_int(eb) == 0:
                        if ptr_is_null(ea) != 0:
                            return 0
                        if ptr_is_null(eb) != 0:
                            return 0
                        if load_i32(ea, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR and load_i32(eb, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
                            if py_str_eq(ea, eb) == 0:
                                return 0
                        elif py_stack_exhausted(cstr(" in comparison")) != 0 or py_obj_eq(ea, eb) == 0:
                            return 0
                    else:
                        if py_obj_eq(ea, eb) == 0:
                            return 0
                i = i + 1
            return 1

    if ta == PY_TYPE_LIST:                       # LIST
        if tb == PY_TYPE_LIST:
            if py_list_len(a) != py_list_len(b):
                return 0
            i: int = pcc_list_same_run(a, b, 0)
            if i < py_list_len(a) and py_stack_exhausted(cstr(" in comparison")) != 0:
                return 0
            while i < py_list_len(a) and i < py_list_len(b):
                ea = py_list_get(a, i)
                eb = py_list_get(b, i)
                eq: int = py_obj_eq(ea, eb)
                py_decref(ea)
                py_decref(eb)
                if eq == 0:
                    return 0
                i = pcc_list_same_run(a, b, i + 1)
            # An __eq__ may have changed the lengths.
            return 1 if py_list_len(a) == py_list_len(b) else 0

    if ta == PY_TYPE_DICT:                       # DICT
        if tb == PY_TYPE_DICT:
            da_size: int = load_i64(a, PYDICTOBJECT_ITEM_COUNT_OFFSET)
            db_size: int = load_i64(b, PYDICTOBJECT_ITEM_COUNT_OFFSET)
            if da_size != db_size:
                return 0
            if da_size != 0 and py_stack_exhausted(cstr(" in comparison")) != 0:
                return 0
            entries = load_ptr(a, PYDICTOBJECT_ENTRIES_OFFSET)
            used: int = load_i64(a, PYDICTOBJECT_ENTRIES_USED_OFFSET)
            i: int = 0
            while i < used:
                off: int = i * DICTENTRY_SIZE
                key = _dict_key(a, entries, off)
                if ptr_is_null(key) == 0:
                    val = _dict_value(a, entries, off)
                    other = py_dict_get(b, key)
                    if ptr_is_null(other) != 0:
                        return 0
                    eq: int = py_obj_eq(val, other)
                    py_decref(other)
                    if eq == 0:
                        return 0
                i = i + 1
            return 1

    if ta == PY_TYPE_SET and tb == PY_TYPE_SET:
        return 0 if py_stack_exhausted(cstr(" in comparison")) != 0 else py_set_tables_equal(a, b)

    if ta == PY_TYPE_FUNC and tb == PY_TYPE_FUNC:
        return _bound_methods_equal(a, b)

    if ta == PY_TYPE_VALUEBOX:                     # VALUEBOX
        if tb == PY_TYPE_VALUEBOX:
            cls_a = pcc_gc_load_ptr(a, ptr_add(a, PYINSTANCEOBJECT_CLS_OFFSET))
            cls_b = pcc_gc_load_ptr(b, ptr_add(b, PYINSTANCEOBJECT_CLS_OFFSET))
            if _valuebox_classes_eq(cls_a, cls_b) == 0 or py_stack_exhausted(cstr(" in comparison")) != 0:
                return 0
            n_fields: int = load_i32(cls_a, PYCLASSOBJECT_N_FIELDS_OFFSET)
            if n_fields < 0:
                return 0
            fields_a = ptr_add(a, PYINSTANCEOBJECT_FIELDS_OFFSET)
            fields_b = ptr_add(b, PYINSTANCEOBJECT_FIELDS_OFFSET)
            i: int = 0
            while i < n_fields:
                va = pcc_gc_load_ptr(
                    a, ptr_add(fields_a, i * C_POINTER_SIZE)
                )
                vb = pcc_gc_load_ptr(
                    b, ptr_add(fields_b, i * C_POINTER_SIZE)
                )
                if ptr_eq(va, vb) == 0:
                    if ptr_is_null(va) != 0:
                        return 0
                    if ptr_is_null(vb) != 0:
                        return 0
                    if py_obj_eq(va, vb) == 0:
                        return 0
                i = i + 1
            return 1

    if ta == PY_TYPE_WEAKREF and tb == PY_TYPE_WEAKREF:
        return py_weakref_eq(a, b)

    # User instances: honor __eq__ for container key lookup and ``==``.
    # Tri-state: -1 = no user __eq__ (or NotImplemented) -> keep the
    if _class_has_methods(a, ta) != 0 or _class_has_methods(b, tb) != 0:
        at_once: int = _left_builtin_first(a, b, 2)
        if at_once != _ORDER_UNSUPPORTED:
            return at_once
        dispatched: int = py_user_eq_dispatch(a, b)
        if dispatched >= 0:
            return dispatched
        if dispatched != -2 and py_err_occurred() == 0:
            # The __eq__ of a builtin type or of a subclass that inherits it.
            inherited: int = _payloads_compare(a, b, 2, 0 - dispatched)
            if inherited != _ORDER_UNSUPPORTED:
                return inherited

    return ptr_eq(a, b)


# ---- Hash -----------------------------------------------------------

def _tuple_hash(o, stopped) -> int:
    # With ``stopped``, which is 0 then, an item whose hash code of the
    # program computes ends it instead, and ``stopped`` is 1.
    # CPython's tuple_hash (xxHash lanes): XXPRIME_5 seed, each element
    # hash * XXPRIME_2 added, rotated left 31 bits, times XXPRIME_1.
    n: int = load_i64(o, PYTUPLEOBJECT_LEN_OFFSET)
    h: int = 2870177450012600261
    item_hash = stack_alloc(8)
    i: int = 0
    while i < n:
        slot = ptr_add(o, PYTUPLEOBJECT_ITEMS_OFFSET + i * 8)
        el = load_ptr(slot, 0)
        el_hash: int = 0
        handled: int = 0
        if ptr_is_null(el) != 0:
            handled = 1
        else:
            if is_tagged_int(el) != 0:
                el_hash = _hash_i64(untag_int(el))
                handled = 1
            else:
                el_tag: int = load_i32(el, PYOBJECTHEADER_TYPE_TAG_OFFSET)
                if el_tag == PY_TYPE_NONE:
                    el_hash = 4238894112
                    handled = 1
                elif el_tag == PY_TYPE_BOOL:
                    if ptr_eq(el, global_load_ptr("py_True")) != 0:
                        el_hash = 1
                    handled = 1
                elif el_tag == PY_TYPE_INT:
                    el_hash = _hash_bigint(el)
                    handled = 1
                elif el_tag == PY_TYPE_STR:
                    cached: int = load_i64(el, PYSTROBJECT_HASH_OFFSET)
                    if cached != -1:
                        el_hash = cached
                    else:
                        bl: int = load_i64(el, PYSTROBJECT_BYTE_LEN_OFFSET)
                        data_ptr = ptr_add(el, PYSTROBJECT_DATA_OFFSET)
                        el_hash = _fnv1a(data_ptr, bl)
                        store_i64(el, PYSTROBJECT_HASH_OFFSET, el_hash)
                    handled = 1
        if handled == 0 and py_stack_exhausted(cstr(" while hashing a tuple")) != 0:
            return -1
        if handled == 0 and ptr_is_null(stopped) == 0:
            if py_obj_plain_hash(el, item_hash) == 0:
                store_i64(stopped, 0, 1)
                return 0
            el_hash = load_i64(item_hash, 0)
        elif handled == 0:
            el_hash = py_obj_hash(el)
            if py_err_occurred() != 0:
                return -1
        h = h + el_hash * -4417276706812531889
        h = logical_shift_left_i64(h, 31) | logical_shift_right_i64(h, 33)
        h = h * -7046029288634856825
        i = i + 1
    h = h + (n ^ (2870177450012600261 ^ 3527539))
    if h == -1:
        return 1546275796
    return h


@c_abi_export("py_obj_plain_hash")
def py_obj_plain_hash(o, value) -> int:
    """1 with ``hash(o)`` in ``value`` when no code of the program computes it
    and it raises nothing, else 0 with nothing done. A container needs no
    owner of its own and of the key then."""
    tag: int = PY_TYPE_INT if is_tagged_int(o) != 0 else load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_TUPLE:
        stopped = stack_alloc(8)
        store_i64(stopped, 0, 0)
        store_i64(value, 0, _tuple_hash(o, stopped))
        return 1 - load_i64(stopped, 0)
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        return py_instance_plain_hash(o, value)
    if (tag == PY_TYPE_STR or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT or tag == PY_TYPE_BYTES
            or tag == PY_TYPE_BOOL or ptr_eq(o, global_load_ptr("py_None")) != 0):
        store_i64(value, 0, py_obj_hash(o))
        return 1
    return 0


def _instance_hash(o, tag: int) -> int:
    """``hash(o)`` where ``tag`` is above the builtin types: an instance of a
    class of the program, a slice, or an object of a C extension."""
    answer = stack_alloc(8)
    value = stack_alloc(8)
    result = py_instance_hash_function(o, answer, value)
    decided: int = load_i64(answer, 0)
    if decided == 3:
        return load_i64(value, 0)
    if decided != 0:
        return py_user_hash_result(o, result)
    if _slice_instance(o) != 0:
        return _slice_hash(o)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        # A C extension type hashes through its tp_hash slot (or is
        # unhashable); its tags lie above PY_TYPE_USER_CLASS_START.
        cext_handled = stack_alloc(8)
        cext_hash: int = pcc_capi_cext_object_hash(o, cext_handled)
        if load_i64(cext_handled, 0) != 0:
            return cext_hash
    return py_user_hash_dispatch(o, null())


@c_abi_export("py_obj_hash")
def py_obj_hash(o) -> int:
    if ptr_is_null(o) != 0:
        return 0
    if is_tagged_int(o) != 0:
        return _hash_i64(untag_int(o))
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_TUPLE:
        return _tuple_hash(o, null())
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        return _instance_hash(o, tag)
    if tag == PY_TYPE_NONE:                      # NONE
        if ptr_eq(o, global_load_ptr("py_None")) != 0:
            # CPython 3.12+: a constant, not the address.
            return 4238894112
        # A C extension type object also carries tag 0.  Types are never
        # moved or freed, so the address is a stable hash, as CPython's
        # identity hash of a type.
        return py_obj_identity_hash(o)
    if tag == PY_TYPE_BOOL:                      # BOOL
        if ptr_eq(o, global_load_ptr("py_True")) != 0:
            return 1
        return 0
    if tag == PY_TYPE_VALUEBOX:                    # VALUEBOX
        cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(cls) != 0:
            return 0
        n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
        if n_fields < 0:
            return 0
        h: int = n_fields
        fields = ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET)
        i: int = 0
        while i < n_fields:
            v = pcc_gc_load_ptr(o, ptr_add(fields, i * C_POINTER_SIZE))
            field_hash: int = 0
            if ptr_is_null(v) == 0:
                field_hash = py_obj_hash(v)
                if py_err_occurred() != 0:
                    return -1
            h = (h * 31 + (field_hash % 1000003)) % 1000000007
            i = i + 1
        if h == -1:
            return -2
        return h
    if tag == PY_TYPE_FUNC:
        # method_hash: a bound method is made anew by every lookup.
        function = py_bound_method_function(o)
        if ptr_is_null(function) == 0:
            bound_hash: int = py_obj_hash(function)
            py_decref(function)
            if bound_hash == -1 and py_err_occurred() != 0:
                return -1
            receiver = py_bound_method_self(o)
            if ptr_is_null(receiver) == 0:
                if is_tagged_int(receiver) == 0:
                    bound_hash = bound_hash ^ py_obj_identity_hash(receiver)
                py_decref(receiver)
            return -2 if bound_hash == -1 else bound_hash
        return py_obj_identity_hash(o)
    if tag == PY_TYPE_INT:                      # INT
        return _hash_bigint(o)
    if tag == PY_TYPE_FLOAT:                      # FLOAT
        return _hash_f64_bits(load_i64(o, PYFLOATOBJECT_VALUE_OFFSET), o)
    if tag == PY_TYPE_COMPLEX:
        # CPython's 64-bit numeric hash. A zero imaginary component must
        # agree with every equal float, integer and boolean dictionary key.
        real_hash: int = _hash_f64_bits(load_i64(o, PYCOMPLEXOBJECT_REAL_OFFSET), o)
        imag_hash: int = _hash_f64_bits(load_i64(o, PYCOMPLEXOBJECT_IMAG_OFFSET), o)
        combined: int = real_hash + wrapping_mul_i64(imag_hash, 1000003)
        return -2 if combined == -1 else combined
    if tag == PY_TYPE_STR:                      # STR — FNV-1a with cache @32
        cached: int = load_i64(o, PYSTROBJECT_HASH_OFFSET)
        if cached != -1:
            return cached
        bl: int = load_i64(o, PYSTROBJECT_BYTE_LEN_OFFSET)
        data_ptr = ptr_add(o, PYSTROBJECT_DATA_OFFSET)
        h: int = _fnv1a(data_ptr, bl)
        store_i64(o, PYSTROBJECT_HASH_OFFSET, h)
        return h
    if tag == PY_TYPE_BYTES:                     # BYTES
        bl: int = load_i64(o, PYBYTESOBJECT_BYTE_LEN_OFFSET)
        data_ptr = ptr_add(o, PYBYTESOBJECT_DATA_OFFSET)
        return _fnv1a(data_ptr, bl)
    if tag == PY_TYPE_LIST:
        py_raise_owned(py_exc_new(3, cstr("unhashable type: 'list'")))
        return -1
    if tag == PY_TYPE_DICT:
        py_raise_owned(py_exc_new(3, cstr("unhashable type: 'dict'")))
        return -1
    if tag == PY_TYPE_SET:
        if py_set_is_frozen(o) != 0:
            return py_frozenset_hash(o)
        py_raise_owned(py_exc_new(3, cstr("unhashable type: 'set'")))
        return -1
    if tag == PY_TYPE_BYTEARRAY:
        py_raise_owned(py_exc_new(3, cstr("unhashable type: 'bytearray'")))
        return -1
    if tag == PY_TYPE_MEMORYVIEW:
        return py_memoryview_hash(o)
    if tag == PY_TYPE_CLASS:
        if _class_has_methods(o, tag) != 0:
            selected = stack_alloc(8)
            class_hash: int = py_user_hash_dispatch(o, selected)
            if load_i64(selected, 0) != 0:
                return class_hash
        return py_obj_identity_hash(o)
    if tag == PY_TYPE_WEAKREF:
        return py_weakref_hash(o)
    return py_obj_identity_hash(o)


# ---- Comparison ops -------------------------------------------------

# CPython's rich-comparison codes for the four orderings.
_ORDER_LT = 0
_ORDER_LE = 1
_ORDER_GT = 4
_ORDER_GE = 5
# _builtin_order: neither operand's type defines the ordering (TypeError).
_ORDER_UNSUPPORTED = -2


# A user instance on either side asks its ordering dunders first; -1 leaves
# builtin fallback available, while -2 means both selected methods declined.
def _user_order(a, b, op: int) -> int:
    ta: int = _type_of(a)
    tb: int = _type_of(b)
    if _class_has_methods(a, ta) == 0 and _class_has_methods(b, tb) == 0:
        return -1
    return py_user_order_dispatch(a, b, op)


def _order_verdict(comparison: int, op: int) -> int:
    # A three-way result as the answer to ``op``; NaN answers False.
    if comparison == PY_OBJ_CMP_UNORDERED:
        return 0
    if op == _ORDER_LT:
        return 1 if comparison < 0 else 0
    if op == _ORDER_LE:
        return 1 if comparison <= 0 else 0
    if op == _ORDER_GT:
        return 1 if comparison > 0 else 0
    return 1 if comparison >= 0 else 0


def _is_number_tag(tag: int) -> int:
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL or tag == PY_TYPE_FLOAT:
        return 1
    return 0


def _bytes_orderable(ta: int, tb: int) -> int:
    # bytes orders only against bytes; bytearray against any buffer.
    if ta == PY_TYPE_BYTES and tb == PY_TYPE_BYTES:
        return 1
    if ta == PY_TYPE_BYTEARRAY and _is_bytes_like_tag(tb) != 0:
        return 1
    if tb == PY_TYPE_BYTEARRAY and _is_bytes_like_tag(ta) != 0:
        return 1
    return 0


def _order_message_append(message, length: int, text, count: int) -> int:
    index: int = 0
    while index < count:
        store_i8(message, length, load_i8(text, index))
        length = length + 1
        index = index + 1
    return length


def _order_message_type(message, length: int, obj) -> int:
    name = py_obj_type_name(obj)
    if ptr_is_null(name) == 0:
        count: int = py_str_byte_len(name)
        if count > 100:
            count = 100
        length = _order_message_append(message, length, py_str_utf8(name), count)
        py_decref(name)
    return length


@c_abi_export("py_raise_order_type_error")
def _order_type_error(a, b, op: int) -> None:
    # CPython: "'<' not supported between instances of 'int' and 'str'".
    message = stack_alloc(320)
    store_i8(message, 0, 39)
    store_i8(message, 1, 62 if op == _ORDER_GT or op == _ORDER_GE else 60)
    length: int = 2
    if op == _ORDER_LE or op == _ORDER_GE:
        store_i8(message, length, 61)
        length = length + 1
    middle = cstr("' not supported between instances of '")
    length = _order_message_append(message, length, middle, strlen(middle))
    length = _order_message_type(message, length, a)
    separator = cstr("' and '")
    length = _order_message_append(message, length, separator, 7)
    length = _order_message_type(message, length, b)
    store_i8(message, length, 39)
    store_i8(message, length + 1, 0)
    py_raise_owned(py_exc_new(3, message))


def _sequence_order(a, b, op: int, is_list: int) -> int:
    # CPython's tuple/list ordering: the first index whose items differ
    # (identity, then ==) decides with ``op`` itself; when one sequence is a
    # prefix of the other, the lengths decide. Lists are re-measured each
    # step because an item's __eq__ may resize them.
    index: int = 0
    verdict: int = -3
    while verdict == -3:
        if is_list != 0:
            index = pcc_list_same_run(a, b, index)
        length_a: int = py_list_len(a) if is_list != 0 else py_tuple_len(a)
        length_b: int = py_list_len(b) if is_list != 0 else py_tuple_len(b)
        if index >= length_a or index >= length_b:
            sizes: int = 0
            if length_a < length_b:
                sizes = -1
            elif length_a > length_b:
                sizes = 1
            verdict = _order_verdict(sizes, op)
        else:
            item_a = py_list_get(a, index) if is_list != 0 else py_tuple_get(a, index)
            item_b = py_list_get(b, index) if is_list != 0 else py_tuple_get(b, index)
            if ptr_eq(item_a, item_b) == 0:
                kind_a: int = PY_TYPE_NONE if ptr_is_null(item_a) != 0 else _type_of(item_a)
                kind_b: int = PY_TYPE_NONE if ptr_is_null(item_b) != 0 else _type_of(item_b)
                if (kind_a == PY_TYPE_STR and kind_b == PY_TYPE_STR) or (
                    _is_number_tag(kind_a) != 0 and _is_number_tag(kind_b) != 0
                ):
                    # == and the ordering agree with the three-way result.
                    comparison: int = _cmp_threeway(item_a, item_b)
                    if comparison != 0:
                        verdict = _order_verdict(comparison, op)
                elif py_stack_exhausted(cstr(" in comparison")) != 0:
                    verdict = -1
                else:
                    same: int = py_obj_eq(item_a, item_b)
                    if py_err_occurred() != 0:
                        verdict = -1
                    elif same == 0:
                        verdict = _obj_order(item_a, item_b, op)
                        if py_err_occurred() != 0:
                            verdict = -1
            # Both getters return a new reference.
            py_decref(item_a)
            py_decref(item_b)
            index = index + 1
    return verdict


def _is_compared_value(o) -> int:
    """Whether ``o`` is an exact number, text, bytes or container."""
    if ptr_is_null(o) != 0:
        return 0
    tag: int = _type_of(o)
    return 1 if tag <= PY_TYPE_SET or (tag >= PY_TYPE_COMPLEX and tag <= PY_TYPE_BYTEARRAY) else 0


def _order_payload(o):
    """What the comparison of a builtin type looks at for ``o``, borrowed:
    the value that an instance of a subclass holds, or ``o`` itself. NULL for
    an instance of any other class, and for a class."""
    tag: int = _type_of(o)
    if tag == PY_TYPE_CLASS:
        return null()
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return o
    if tag < PY_TYPE_CEXT_TAG_BASE:
        kept = null() if tag == PY_TYPE_VALUEBOX else py_instance_kept_value(o)
        return kept if _is_compared_value(kept) != 0 else null()
    payload = py_str_payload(o)
    if ptr_is_null(payload) != 0:
        payload = py_number_payload(o)
    if ptr_is_null(payload) != 0:
        payload = py_tuple_payload(o)
    if ptr_is_null(payload) != 0:
        payload = py_list_payload(o)
    if ptr_is_null(payload) != 0:
        payload = py_dict_payload(o)
    if ptr_is_null(payload) != 0:
        payload = py_set_payload(o)
    if ptr_is_null(payload) != 0:
        payload = py_bytes_payload(o)
    if ptr_is_null(payload) != 0:
        payload = py_bytearray_payload(o)
    return payload


def _type_compares(own: int, other: int, op: int) -> int:
    """Whether the comparison ``op`` of the builtin type with the tag ``own``
    answers for a value with the tag ``other``."""
    if own == other:
        return 1
    if own == PY_TYPE_INT or own == PY_TYPE_BOOL:
        return 1 if other == PY_TYPE_INT or other == PY_TYPE_BOOL else 0
    if own == PY_TYPE_FLOAT or own == PY_TYPE_COMPLEX:
        return _is_number_tag(other)
    if own == PY_TYPE_BYTEARRAY or (own == PY_TYPE_MEMORYVIEW and (op == 2 or op == 3)):
        return 1 if other == PY_TYPE_MEMORYVIEW or _is_bytes_like_tag(other) != 0 else 0
    return 0


def _payloads_compare(a, b, op: int, chosen: int) -> int:
    """``a <op> b`` (0..5) by the comparison of their builtin types, without
    a method written in Python: 1/0, 0 with an exception set, or
    _ORDER_UNSUPPORTED when no builtin type compares the two. ``chosen`` is 3
    when that of ``a`` is not to be asked and 4 when that of ``b`` is not."""
    left = _order_payload(a)
    right = _order_payload(b)
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
        return _ORDER_UNSUPPORTED
    if chosen == 3 and _type_compares(_type_of(right), _type_of(left), op) == 0:
        return _ORDER_UNSUPPORTED
    if chosen == 4 and _type_compares(_type_of(left), _type_of(right), op) == 0:
        return _ORDER_UNSUPPORTED
    if op == 2 or op == 3:
        equal: int = py_obj_eq_value(left, right)
        if py_err_occurred() != 0:
            return 0
        return equal if op == 2 else 1 - equal
    verdict: int = _builtin_order(left, right, op)
    return 0 if verdict == -1 else verdict


def _left_builtin_first(a, b, op: int) -> int:
    """The answer of the type of ``a``, an exact builtin value, where the
    method of ``b`` comes after it, or _ORDER_UNSUPPORTED. The dispatch asks
    the methods of the other builtin types in their turn; a complex number
    answers for numbers, a set or frozenset for the other of the two, and a
    bytearray or memoryview for bytes."""
    tag: int = _type_of(a)
    if tag == PY_TYPE_COMPLEX and (op == 2 or op == 3):
        number = py_number_payload(b)
        if ptr_is_null(number) == 0:
            equal: int = _complex_numeric_equal(a, number, _type_of(number))
            return equal if op == 2 else 1 - equal
    elif tag == PY_TYPE_SET:
        other = py_set_payload(b)
        if ptr_is_null(other) == 0:
            if ((load_i32(a, PYOBJECTHEADER_FLAGS_OFFSET) ^ load_i32(other, PYOBJECTHEADER_FLAGS_OFFSET)) & PY_FLAG_SET_FROZEN) != 0:
                return _payloads_compare(a, b, op, 0)
    elif tag == PY_TYPE_BYTEARRAY or (tag == PY_TYPE_MEMORYVIEW and (op == 2 or op == 3)):
        data = py_bytes_payload(b)
        if ptr_is_null(data) != 0 and tag == PY_TYPE_MEMORYVIEW:
            data = py_bytearray_payload(b)
        if ptr_is_null(data) == 0:
            return _payloads_compare(a, b, op, 0)
    return _ORDER_UNSUPPORTED


def _object_ne(o, other) -> int:
    """``object.__ne__(o, other)``: what the ``__eq__`` of the class answers,
    inverted; -1 when it has no answer, 0 with an exception set."""
    selected = stack_alloc(8)
    store_i64(selected, 0, 0)
    result = py_user_special_dispatch(o, cstr("__eq__"), other, null(), 1, 7, null(), selected)
    if ptr_is_null(result) != 0:
        return 0 if py_err_occurred() != 0 else -1
    truth: int = py_obj_truthy(result)
    py_decref(result)
    return 1 if truth == 0 else 0


def _compare_after_methods(a, b, op: int, chosen: int) -> int:
    """The truth of ``a <op> b`` when no method written in Python answered.
    ``chosen`` is what py_user_richcompare_dispatch said, or 2 when nothing
    is left to ask.

    An operand whose class has no such method still answers with that of a
    builtin type, or of ``object``. Language Reference 3.3.1: after both,
    ``==`` and ``!=`` go by identity and an ordering raises TypeError.
    pcc/proof/declined_compare.py."""
    if chosen != 2:
        inherited: int = _payloads_compare(a, b, op, chosen)
        if inherited != _ORDER_UNSUPPORTED:
            return inherited
        if op == 3:
            plain_a: int = ptr_is_null(_order_payload(a))
            plain_b: int = ptr_is_null(_order_payload(b))
            if chosen == 0 and plain_a != 0 and plain_b != 0:
                # A subclass's __eq__ comes first, as in py_obj_eq_value.
                equal: int = py_obj_eq_value(a, b)
                return 1 if equal == 0 and py_err_occurred() == 0 else 0
            differs: int = -1
            if chosen != 3 and plain_a != 0:
                differs = _object_ne(a, b)
            if differs < 0 and chosen != 4 and plain_b != 0:
                differs = _object_ne(b, a)
            if differs >= 0:
                return differs
    if op == 2:
        return 1 if ptr_eq(a, b) != 0 else 0
    if op == 3:
        return 1 if ptr_eq(a, b) == 0 else 0
    _order_type_error(a, b, op)
    return 0


def _builtin_order(a, b, op: int) -> int:
    """``a <op> b`` without user dunders: 1/0, -1 with an exception set, or
    _ORDER_UNSUPPORTED when neither type defines the ordering."""
    if ptr_is_null(a) != 0 or ptr_is_null(b) != 0:
        return _ORDER_UNSUPPORTED
    ta: int = _type_of(a)
    tb: int = _type_of(b)
    if ta == PY_TYPE_INSTANCE or ta >= PY_TYPE_USER_CLASS_START or (
        tb == PY_TYPE_INSTANCE or tb >= PY_TYPE_USER_CLASS_START
    ):
        payload_a = _order_payload(a)
        payload_b = _order_payload(b)
        if ptr_is_null(payload_a) != 0 or ptr_is_null(payload_b) != 0:
            return _ORDER_UNSUPPORTED
        return _builtin_order(payload_a, payload_b, op)
    if _is_number_tag(ta) != 0 and _is_number_tag(tb) != 0:
        return _order_verdict(_cmp_threeway(a, b), op)
    if ta == PY_TYPE_STR and tb == PY_TYPE_STR:
        return _order_verdict(_cmp_threeway(a, b), op)
    if _bytes_orderable(ta, tb) != 0:
        return _order_verdict(_bytes_cmp(a, b), op)
    if ta == PY_TYPE_TUPLE and tb == PY_TYPE_TUPLE:
        return _sequence_order(a, b, op, 0)
    if ta == PY_TYPE_LIST and tb == PY_TYPE_LIST:
        return _sequence_order(a, b, op, 1)
    if ta == PY_TYPE_SET and tb == PY_TYPE_SET:
        # Sets order by subset/superset (a partial order).
        if op == _ORDER_LT:
            return 1 if py_set_issubset(a, b) != 0 and py_set_len(a) < py_set_len(b) else 0
        if op == _ORDER_LE:
            return py_set_issubset(a, b)
        if op == _ORDER_GT:
            return 1 if py_set_issuperset(a, b) != 0 and py_set_len(a) > py_set_len(b) else 0
        return py_set_issuperset(a, b)
    return _ORDER_UNSUPPORTED


def _obj_order(a, b, op: int) -> int:
    """``a <op> b``: 1/0, or 0 with an exception set. As in CPython, the
    operands' methods answer first, then the builtin ordering; when none
    applies the comparison raises TypeError instead of answering."""
    # The builtin data types have no methods written in Python.
    if ptr_is_null(a) == 0 and ptr_is_null(b) == 0 and (_type_of(a) >= PY_TYPE_CLASS or _type_of(b) >= PY_TYPE_CLASS):
        if _one_is_instance(_type_of(a), _type_of(b)) != 0:
            ordered: int = _functions_compare(a, b, op)
            if ordered != _ORDER_UNSUPPORTED:
                return ordered
        if (
            pcc_capi_is_cext_type_tag(_type_of(a)) != 0
            or pcc_capi_is_cext_type_tag(_type_of(b)) != 0
        ):
            if pcc_capi_cext_richcompare_bool(a, b, op) > 0:
                return 1
            return 0
        if _slice_pair(a, b) != 0:
            return _slice_compare_bit(a, b, op)
        user: int = _left_builtin_first(a, b, op)
        if user != _ORDER_UNSUPPORTED:
            return user
        user = _user_order(a, b, op)
        if user >= 0:
            return user
        # Existing callback/TLS errors win.
        if py_err_occurred() != 0:
            return 0
        if _class_has_methods(a, _type_of(a)) != 0 or _class_has_methods(b, _type_of(b)) != 0:
            return _compare_after_methods(a, b, op, 0 if user == -1 else 0 - user)
    verdict: int = _builtin_order(a, b, op)
    if verdict == _ORDER_UNSUPPORTED:
        _order_type_error(a, b, op)
        return 0
    if verdict < 0:
        return 0
    return verdict


@c_abi_export("py_obj_lt")
def py_obj_lt(a, b) -> int:
    return _obj_order(a, b, _ORDER_LT)


@c_abi_export("py_obj_le")
def py_obj_le(a, b) -> int:
    return _obj_order(a, b, _ORDER_LE)


def _exact_int_operand(o) -> int:
    if ptr_is_null(o) != 0:
        return 1
    tag: int = _type_of(o)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        return 1
    return 0


@c_abi_export("py_int_compare")
def py_int_compare(a, b, op: int) -> int:
    """``a <op> b`` as 0 or 1 where an ``int`` annotation holds the values;
    op 0..5 is < <= == != > >= (Py_LT..Py_GE).

    Exact ints and bools compare by value. The annotation admits instances
    of int subclasses (docs/python-howto.md), whose class's rich comparison
    answers and whose result's truth counts. 0 with an error raised.
    """
    if _exact_int_operand(a) != 0 and _exact_int_operand(b) != 0:
        sign: int = py_int_cmp(a, b)
        if op == 0:
            return 1 if sign < 0 else 0
        if op == 1:
            return 1 if sign <= 0 else 0
        if op == 2:
            return 1 if sign == 0 else 0
        if op == 3:
            return 1 if sign != 0 else 0
        if op == 4:
            return 1 if sign > 0 else 0
        return 1 if sign >= 0 else 0
    if op == 2:
        return py_obj_eq_value(a, b)
    if op == 3:
        return py_obj_ne_value(a, b)
    return _obj_order(a, b, op)


@c_abi_export("py_obj_gt")
def py_obj_gt(a, b) -> int:
    return _obj_order(a, b, _ORDER_GT)


@c_abi_export("py_obj_ge")
def py_obj_ge(a, b) -> int:
    return _obj_order(a, b, _ORDER_GE)


def _owned_bool(truth: int):
    answer = global_load_ptr("py_False")
    if truth != 0:
        answer = global_load_ptr("py_True")
    py_incref(answer)
    return answer


@c_abi_export("py_obj_richcompare")
def py_obj_richcompare(a, b, op: int):
    """``a <op> b`` as a value, op 0..5 being < <= == != > >= (CPython's
    Py_LT..Py_GE): one new reference, or NULL with an exception.

    Language Reference 6.10.1 and 3.3.1: the comparison is whatever the
    selected rich comparison method returned, ``"eq"`` or a list included;
    only a boolean context takes its truth (py_obj_eq_value, py_obj_lt..).
    When every selected method returns NotImplemented, ``==``/``!=`` fall
    back to identity and an ordering raises TypeError; operands with no
    such method compare as the builtin comparison does, answering a bool.
    """
    if ptr_is_null(a) == 0 and ptr_is_null(b) == 0:
        ta: int = _type_of(a)
        tb: int = _type_of(b)
        if _one_is_instance(ta, tb) != 0:
            at_once = stack_alloc(8)
            direct = py_instances_compare_function(a, b, op, at_once)
            left_over: int = load_i64(at_once, 0)
            if left_over == 1:
                return direct
            if left_over != 0:
                verdict: int = _compare_declined(a, b, op, left_over)
                return null() if py_err_occurred() != 0 else _owned_bool(verdict)
        if pcc_capi_is_cext_type_tag(ta) != 0 or pcc_capi_is_cext_type_tag(tb) != 0:
            return pcc_capi_cext_richcompare_object(a, b, op)
        if (ta == PY_TYPE_INSTANCE or ta >= PY_TYPE_USER_CLASS_START) and _slice_pair(a, b) != 0:
            return _slice_richcompare(a, b, op)
        if _class_has_methods(a, ta) != 0 or _class_has_methods(b, tb) != 0:
            answer: int = _left_builtin_first(a, b, op)
            asked: int = 0
            if op == 3 and answer == _ORDER_UNSUPPORTED:
                asked = pcc_object_ne_comes_first(a, b)
                if asked > 0:
                    differs: int = _object_ne(a, b)
                    if differs >= 0:
                        answer = differs
            if answer == _ORDER_UNSUPPORTED and asked >= 0 and py_err_occurred() == 0:
                selected = stack_alloc(8)
                store_i64(selected, 0, 0)
                result = py_user_richcompare_dispatch(a, b, op, selected)
                chosen: int = load_i64(selected, 0)
                if chosen == 1:
                    return result
                if asked != 0:
                    chosen = 2
                if py_err_occurred() == 0:
                    answer = _compare_after_methods(a, b, op, chosen)
            if py_err_occurred() != 0:
                return null()
            return _owned_bool(answer)
    if op == 2 or op == 3:
        equal: int = py_obj_eq_value(a, b)
        if py_err_occurred() != 0:
            return null()
        if op == 3:
            return _owned_bool(1 if equal == 0 else 0)
        return _owned_bool(equal)
    ordered: int = _obj_order(a, b, op)
    if py_err_occurred() != 0:
        return null()
    return _owned_bool(ordered)


@c_abi_export("py_obj_compare_builtin_rooted")
def py_obj_compare_builtin_rooted(left_slot, right_slot, op: int) -> int:
    """0/1 for an exact numeric/string pair, -1 for the caller's leased path.

    Inputs remain in traced caller roots. These primitive implementations
    invoke neither Python callbacks nor managed allocation: bigint scratch
    copies use raw malloc. Runtime polls may run, but another collector cannot
    relocate a mutator parked inside runtime code. This is not a declaration
    that the transitive implementation contains no safepoints.
    """
    left = pcc_gc_load_borrowed_ptr(null(), left_slot)
    right = pcc_gc_load_borrowed_ptr(null(), right_slot)
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
        return -1
    left_type: int = _type_of(left)
    right_type: int = _type_of(right)
    primitive: int = 0
    if _is_number_tag(left_type) != 0 and _is_number_tag(right_type) != 0:
        primitive = 1
    elif left_type == PY_TYPE_STR and right_type == PY_TYPE_STR:
        primitive = 1
    if primitive == 0:
        return -1
    if (pcc_capi_is_cext_type_tag(left_type) != 0
            or pcc_capi_is_cext_type_tag(right_type) != 0):
        return -1
    # Use the existing comparison owners, including exact int/float order
    # and NaN handling. Py_EQ is 2 and Py_NE 3: for these builtin pairs
    # != is exactly the negation.
    if op == 2:
        return py_obj_eq_value(left, right)
    if op == 3:
        return 1 - py_obj_eq_value(left, right)
    if op == _ORDER_LT or op == _ORDER_LE or op == _ORDER_GT or op == _ORDER_GE:
        return _obj_order(left, right, op)
    return -1


@c_abi_export("py_obj_contains_builtin_rooted")
def py_obj_contains_builtin_rooted(container_slot, needle_slot) -> int:
    """Exact str membership from caller roots; -1 requests leased dispatch.

    As for rooted comparison, the byte-search implementation has runtime
    polls but no managed allocation or user callback. Do not mark it leaf.
    """
    container = pcc_gc_load_borrowed_ptr(null(), container_slot)
    needle = pcc_gc_load_borrowed_ptr(null(), needle_slot)
    if ptr_is_null(container) != 0 or ptr_is_null(needle) != 0:
        return -1
    if _type_of(container) != PY_TYPE_STR or _type_of(needle) != PY_TYPE_STR:
        return -1
    if pcc_capi_is_cext_type_tag(PY_TYPE_STR) != 0:
        return -1
    if py_str_contains(container, needle) != 0:
        return 1
    return 0


def _tuple_any_all_plain(source, want_all: int) -> int:
    """Answer from immutable, callback-free entries, or -1 to iterate.

    The caller owns the exact tuple. Reading a tagged integer or an
    immortal singleton needs no temporary owner. Limit the repeated work
    if an unfamiliar item requires ordinary iteration from the start.
    """
    if (load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0
            or load_i32(global_addr("pcc_gc_refcount_provenance_probe"), 0) != 0
            or load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) != 0
            or load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0
            or py_err_occurred() != 0):
        return -1
    count: int = load_i64(source, PYTUPLEOBJECT_LEN_OFFSET)
    if count < 0 or count > 512:
        return -1
    yes = global_load_ptr("py_True")
    no = global_load_ptr("py_False")
    none = global_load_ptr("py_None")
    index: int = 0
    while index < count:
        item = load_ptr(source, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
        truth: int = 0
        if is_tagged_int(item) != 0:
            truth = 1 if untag_int(item) != 0 else 0
        elif ptr_eq(item, yes) != 0:
            truth = 1
        elif ptr_eq(item, no) == 0 and ptr_eq(item, none) == 0:
            return -1
        if truth != want_all:
            return truth
        index = index + 1
    return want_all


@c_abi_export("py_builtin_any_all")
def py_builtin_any_all(iterable, want_all: int) -> int:
    """any(iterable) (``want_all`` 0) or all(iterable) (1): 1/0, -1 on error.

    CPython's iterator protocol with its short circuit: iteration stops at
    the first truthy (any) or falsy (all) item, so generators, sets, strings
    and user iterables are consumed exactly as far as CPython consumes them,
    and a non-iterable raises iter()'s TypeError.
    """
    if ptr_is_null(iterable) != 0:
        return -1
    if _type_of(iterable) == PY_TYPE_TUPLE:
        answer: int = _tuple_any_all_plain(iterable, want_all)
        if answer >= 0:
            return answer
    it = py_obj_iter(iterable)
    if ptr_is_null(it) != 0:
        return -1
    it_slot = stack_alloc(8)
    store_ptr(it_slot, 0, it)
    it_handle = null()
    result: int = want_all
    done: int = 0
    while done == 0:
        if ptr_is_null(it_handle) == 0:
            it = pcc_gc_load_ptr(null(), it_slot)
        item = py_obj_iter_next(it)
        if ptr_is_null(item) != 0:
            done = 1
            if py_err_occurred() != 0:
                if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) != 0:  # StopIteration
                    py_clear_exception()
                else:
                    result = -1
        else:
            truth: int = py_obj_truthy(item)
            py_decref(item)
            if py_err_occurred() != 0:
                result = -1
                done = 1
            elif want_all != 0 and truth == 0:
                result = 0
                done = 1
            elif want_all == 0 and truth != 0:
                result = 1
                done = 1
    if ptr_is_null(it_handle) == 0:
        it = pcc_gc_load_ptr(null(), it_slot)
        pcc_gc_scheduler_root_unregister_handle(it_handle)
    py_decref(it)
    return result


def _picks_other(kept, other, want_max: int) -> int:
    """Whether min() or max() goes on with ``other``: when it is strictly
    smaller or larger. -1 with the error of the comparison."""
    if (is_tagged_int(kept) == 0 and is_tagged_int(other) == 0
            and load_i32(kept, 8) == PY_TYPE_FLOAT and load_i32(other, 8) == PY_TYPE_FLOAT):
        first: float = load_f64(kept, 16)
        second: float = load_f64(other, 16)
        if want_max != 0:
            return 1 if second > first else 0
        return 1 if second < first else 0
    replace: int = _obj_order(other, kept, _ORDER_GT if want_max != 0 else _ORDER_LT)
    return -1 if py_err_occurred() != 0 else replace


@c_abi_export("py_obj_min_max_slots")
def py_obj_min_max_slots(sources, count: int, want_max: int):
    """NEW winner from at least two evaluated, rooted positional arguments.

    The caller owns each input until the result has an owner, including
    during arbitrary rich comparisons. Strict ordering keeps the first tie.
    """
    best = load_ptr(load_ptr(sources, 0), 0)
    better: int = 0
    index: int = 1
    while index < count:
        item = load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0)
        if is_tagged_int(item) != 0 and is_tagged_int(best) != 0:
            if want_max != 0:
                better = 1 if ptr_to_int(item) > ptr_to_int(best) else 0
            else:
                better = 1 if ptr_to_int(item) < ptr_to_int(best) else 0
        else:
            better = _picks_other(best, item, want_max)
            if better < 0:
                return null()
        if better != 0:
            best = item
        index = index + 1
    if is_tagged_int(best) == 0:
        py_incref(best)
    return best


def _items_failed() -> int:
    """Whether an iterator that gave no item failed: StopIteration is its end."""
    if py_err_occurred() == 0:
        return 0
    if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) == 0:  # PY_EXC_STOPITERATION
        return 1
    py_clear_exception()
    return 0


@c_abi_export("py_obj_min_max_args")
def py_obj_min_max_args(args, want_max: int):
    """min() or max() of the operands in the tuple ``args``: of what the only
    one gives, or of all of them."""
    count: int = load_i64(args, PYTUPLEOBJECT_LEN_OFFSET)
    if count == 0:
        few = cstr("max expected at least 1 argument, got 0")
        if want_max == 0:
            few = cstr("min expected at least 1 argument, got 0")
        py_raise_owned(py_exc_new(3, few))
        return null()
    return py_obj_min_max(load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET) if count == 1 else args, want_max)


@c_abi_export("py_obj_min_max")
def py_obj_min_max(iterable, want_max: int):
    """Return the minimum or maximum owned item from an iterable."""
    if ptr_is_null(iterable) != 0:
        return null()
    best = pcc_numbers_extreme_alone(iterable, want_max)
    if ptr_is_null(best) == 0:
        return best
    source = stack_alloc(8)
    cursor = stack_alloc(8)
    store_ptr(source, 0, py_obj_private_for_begin(iterable, cursor))
    if ptr_is_null(load_ptr(source, 0)) != 0:
        return null()
    best = py_obj_private_for_next(source, cursor)
    failed: int = 0
    if ptr_is_null(best) != 0:
        failed = _items_failed()
        if failed == 0:
            failed = 1
            py_decref(load_ptr(source, 0))
            store_ptr(source, 0, null())
            empty = cstr("max() iterable argument is empty")
            if want_max == 0:
                empty = cstr("min() iterable argument is empty")
            py_raise_owned(py_exc_new(2, empty))
    more: int = 1
    while failed == 0 and more != 0:
        element = py_obj_private_for_next(source, cursor)
        if ptr_is_null(element) != 0:
            failed = _items_failed()
            more = 0
        else:
            replace: int = _picks_other(best, element, want_max)
            if replace > 0:
                passed = best
                best = element
                element = passed
            elif replace < 0:
                failed = 1
            py_decref(element)
    py_decref(load_ptr(source, 0))
    if failed != 0:
        py_decref(best)
        return null()
    return best


# ---- sorted (insertion sort) — fixed break logic --------------------

# Sorted uses integer index buffers; every managed value lives in this frame.
_SORT_SOURCE = 0
_SORT_KEY = 1
_SORT_COMPARE = 2
_SORT_VALUES = 3
_SORT_KEYS = 4
_SORT_ARGS = 5
_SORT_ITEM = 6
_SORT_LEFT = 7
_SORT_RIGHT = 8
_SORT_REVERSE = 9
_SORT_ERROR = 10
_SORT_COUNT = 11
_SORT_BYTES = 8

define_global_i32("pcc_sorted_owned_map", 11)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_root_copy = extern("pcc_gc_root_copy", (c_ptr, c_ptr), c_int64)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_call_slots = extern("py_obj_call_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_obj_call_vector_borrowed_roots = extern(
    "py_obj_call_vector_borrowed_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_sort_words = extern("pcc_sort_words", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64), c_void)
pcc_sort_tagged_items = extern("pcc_sort_tagged_items", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
pcc_list_lock = extern("pcc_list_lock", (c_ptr,), c_void)
pcc_list_unlock = extern("pcc_list_unlock", (c_ptr,), c_void)
pcc_list_same_run = extern("pcc_list_same_run", (c_ptr, c_ptr, c_int64), c_int64)
pcc_gc_try_init_ptr_locked = extern("pcc_gc_try_init_ptr_locked", (c_ptr, c_ptr), c_int64)
pcc_gc_mode_lease_shard_index = extern("pcc_gc_mode_lease_shard_index", (c_ptr,), c_int64)
pcc_gc_mode_lease_reserve_shard = extern("pcc_gc_mode_lease_reserve_shard", (c_int64,), c_int64)
pcc_gc_mode_lease_release_shard = extern("pcc_gc_mode_lease_release_shard", (c_int64,), c_int64)


def _sorted_error(message) -> int:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, message))
    return -1


def _sorted_drop(slots, index: int) -> None:
    pcc_gc_store_root(ptr_add(slots, index * _SORT_BYTES), null())


def _sorted_adopt(slots, index: int) -> int:
    slot = ptr_add(slots, index * _SORT_BYTES)
    if ptr_is_null(load_ptr(slot, 0)) != 0:
        return _sorted_error(cstr("sorted: missing owned value"))
    if py_err_occurred() != 0:
        return -1
    return 0


def _sorted_copy(slots, index: int, source) -> int:
    if ptr_is_null(source) != 0:
        return 0
    if pcc_gc_root_copy(ptr_add(slots, index * _SORT_BYTES), source) < 0:
        return _sorted_error(cstr("sorted: cannot retain input"))
    return 0


def _sorted_arguments(slots, first, second) -> int:
    count: int = 1
    if ptr_is_null(second) == 0:
        count = 2
    arguments = ptr_add(slots, _SORT_ARGS * _SORT_BYTES)
    store_ptr(arguments, 0, py_tuple_new(count))
    if _sorted_adopt(slots, _SORT_ARGS) != 0:
        return -1
    py_tuple_set_item(load_ptr(arguments, 0), 0, load_ptr(first, 0))
    if py_err_occurred() != 0:
        return -1
    if count == 2:
        py_tuple_set_item(load_ptr(arguments, 0), 1, load_ptr(second, 0))
        if py_err_occurred() != 0:
            return -1
    return 0


def _sorted_prepare_keys(slots) -> int:
    values = ptr_add(slots, _SORT_VALUES * _SORT_BYTES)
    keys = ptr_add(slots, _SORT_KEYS * _SORT_BYTES)
    key = ptr_add(slots, _SORT_KEY * _SORT_BYTES)
    item = ptr_add(slots, _SORT_ITEM * _SORT_BYTES)
    result = ptr_add(slots, _SORT_LEFT * _SORT_BYTES)
    callable_key: int = 0
    if ptr_is_null(load_ptr(key, 0)) == 0:
        if _type_of(load_ptr(key, 0)) != PY_TYPE_NONE:
            callable_key = 1
    if callable_key == 0:
        return _sorted_copy(slots, _SORT_KEYS, values)
    n: int = py_list_len(load_ptr(values, 0))
    store_ptr(keys, 0, py_list_new(n))
    if _sorted_adopt(slots, _SORT_KEYS) != 0:
        return -1
    # The one argument of each key call is this frame's item slot; a key
    # function without a vector entry gets its argument tuple in the callee.
    sources = stack_alloc(8)
    store_ptr(sources, 0, item)
    # GC0 lists hold plain counted pointers.
    plain: int = 0
    if (load_i32(global_addr("pcc_gc_refcount_atomic"), 0) != 0
            and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0):
        plain = 1
    index: int = 0
    while index < n:
        store_ptr(item, 0, py_list_get(load_ptr(values, 0), index))
        if ptr_is_null(load_ptr(item, 0)) != 0:
            return _sorted_adopt(slots, _SORT_ITEM)
        if py_obj_call_vector_borrowed_roots(key, null(), sources, 1, result, 0) != 0:
            return -1
        if plain == 0 or _sorted_key_moved(load_ptr(keys, 0), result, index) == 0:
            if _sorted_adopt(slots, _SORT_LEFT) != 0:
                return -1
            py_list_append(load_ptr(keys, 0), load_ptr(result, 0))
            if py_err_occurred() != 0:
                return -1
            _sorted_drop(slots, _SORT_LEFT)
        _sorted_drop(slots, _SORT_ITEM)
        index = index + 1
    # A call starts by looking for a pending exception; this is for the last.
    return -1 if py_err_occurred() != 0 else 0


def _sorted_key_moved(keys, result, index: int) -> int:
    """Move the key in the root slot ``result`` to the end of ``keys``.

    ``keys`` is this sort's own list, made with room for every key, so the
    reference moves without a lock or a count. 0, with nothing done, when a
    key function that found the list through the collector changed it.
    """
    value = load_ptr(result, 0)
    if ptr_is_null(value) != 0:
        return 0
    if (load_i64(keys, PYLISTOBJECT_LENGTH_OFFSET) != index
            or load_i64(keys, PYLISTOBJECT_CAPACITY_OFFSET) <= index):
        return 0
    # The list names the key before the slot forgets it.
    store_ptr(load_ptr(keys, PYLISTOBJECT_ITEMS_OFFSET), index * C_POINTER_SIZE, value)
    store_i64(keys, PYLISTOBJECT_LENGTH_OFFSET, index + 1)
    store_ptr(result, 0, null())
    return 1


def _sorted_less(slots, first: int, second: int) -> int:
    """Whether the frame's compare callable orders one key before another:
    1/0, or -1 with an exception set."""
    keys = ptr_add(slots, _SORT_KEYS * _SORT_BYTES)
    left = ptr_add(slots, _SORT_LEFT * _SORT_BYTES)
    right = ptr_add(slots, _SORT_RIGHT * _SORT_BYTES)
    compare = ptr_add(slots, _SORT_COMPARE * _SORT_BYTES)
    item = ptr_add(slots, _SORT_ITEM * _SORT_BYTES)
    store_ptr(left, 0, py_list_get(load_ptr(keys, 0), first))
    if _sorted_adopt(slots, _SORT_LEFT) != 0:
        return -1
    store_ptr(right, 0, py_list_get(load_ptr(keys, 0), second))
    if _sorted_adopt(slots, _SORT_RIGHT) != 0:
        return -1
    if _sorted_arguments(slots, left, right) != 0:
        return -1
    if py_obj_call_slots(compare, ptr_add(slots, _SORT_ARGS * _SORT_BYTES), null(), item) != 0:
        return -1
    if _sorted_adopt(slots, _SORT_ITEM) != 0:
        return -1
    verdict: int = py_obj_truthy(load_ptr(item, 0))
    if py_err_occurred() != 0:
        return -1
    _sorted_drop(slots, _SORT_ITEM)
    _sorted_drop(slots, _SORT_ARGS)
    _sorted_drop(slots, _SORT_RIGHT)
    _sorted_drop(slots, _SORT_LEFT)
    return verdict


# CPython's listsort (Objects/listobject.c, 3.15.3) over the key index
# array: the same comparisons in the same order, so an inconsistent order
# (a NaN key) sorts exactly as CPython sorts it. ``order`` holds key
# indices; merges borrow ``scratch`` (at least count words) as temporary
# space. State block layout, one word each, then the pending-run stack:
_TIM_MIN_GALLOP = 0
_TIM_PENDING = 8
_TIM_LISTLEN = 16
_TIM_MR_E = 24
_TIM_MR_MASK = 32
_TIM_MR_CURRENT = 40
_TIM_RUN_BASES = 48
_TIM_RUN_LENGTHS = 560
_TIM_RUN_POWERS = 1072
_TIM_STATE_BYTES = 1584


# How the words of an order array compare (_tim_less's ``keyed``).
_KEYED_LIST = 0
_KEYED_CALLABLE = 1
_KEYED_PLAIN = 2


def _str_word(text, skipped: int) -> int:
    """Eight bytes of a str as a word that orders as they do, after
    ``skipped`` bytes, a multiple of eight.

    A shorter str is padded with zeros, so equal words settle nothing. The
    aligned load may pass the str's end but never its page.
    """
    size: int = load_i64(text, PYSTROBJECT_BYTE_LEN_OFFSET) - skipped
    if size <= 0:
        return -9223372036854775807 - 1
    word: int = load_i64(text, PYSTROBJECT_DATA_OFFSET + skipped)
    if size < 8:
        word = word & (logical_shift_left_i64(1, size * 8) - 1)
    word = (logical_shift_left_i64(word & 71777214294589695, 8)
            | (logical_shift_right_i64(word, 8) & 71777214294589695))
    word = (logical_shift_left_i64(word & 281470681808895, 16)
            | (logical_shift_right_i64(word, 16) & 281470681808895))
    word = logical_shift_left_i64(word, 32) | logical_shift_right_i64(word, 32)
    # Bytes order without a sign.
    return word ^ (-9223372036854775807 - 1)


def _float_word(number) -> int:
    """A float's bits as a word that orders as the float does; the lowest
    word for a NaN, which has no order. The zeros of both signs are equal."""
    bits: int = load_i64(number, PYFLOATOBJECT_VALUE_OFFSET)
    if (bits & 9223372036854775807) > 9218868437227405312:
        return -9223372036854775807 - 1
    if bits < 0:
        return -9223372036854775807 - 1 - bits
    return bits


def _key_words(keys, order, stride: int, kind: int, skipped: int, words, count: int, reverse: int) -> int:
    """Write a word that orders as the key does for each index in ``order``.

    ``keys`` is an array of objects; with a ``stride`` they are tuples, and
    the item at it is the key. Returns 0 when equal words are equal keys. For
    strs, of which the first ``skipped`` bytes are known to be the same, it
    returns how many the words settle. -1: a key is of another kind than
    ``kind`` or has no such word. A reverse sort gets the complements, which
    keeps equal keys in their order.
    """
    flip: int = 0 - reverse
    index: int = 0
    if kind == PY_TYPE_STR:
        same: int = 1
        while same != 0:
            index = 0
            left: int = 0
            differing: int = 0
            first: int = 0
            while index < count:
                key = load_ptr(keys, load_i64(order, index * 8) * 8)
                if stride != 0:
                    key = load_ptr(key, stride)
                if skipped == 0 and (ptr_is_null(key) != 0 or _type_of(key) != PY_TYPE_STR):
                    return -1
                word: int = _str_word(key, skipped) ^ flip
                if index == 0:
                    first = word
                differing = differing | (word ^ first)
                if load_i64(key, PYSTROBJECT_BYTE_LEN_OFFSET) > skipped + 8:
                    left = 1
                store_i64(words, index * 8, word)
                index = index + 1
            # What all strs begin with orders none of them.
            same = 1 if differing == 0 and left != 0 else 0
            skipped = skipped + 8
        return skipped
    if kind == PY_TYPE_FLOAT:
        while index < count:
            key = load_ptr(keys, load_i64(order, index * 8) * 8)
            if stride != 0:
                key = load_ptr(key, stride)
            if ptr_is_null(key) != 0 or _type_of(key) != PY_TYPE_FLOAT:
                return -1
            word = _float_word(key)
            if word == -9223372036854775807 - 1:
                return -1
            store_i64(words, index * 8, word ^ flip)
            index = index + 1
        return 0
    if kind == PY_TYPE_INT:
        while index < count:
            key = load_ptr(keys, load_i64(order, index * 8) * 8)
            if stride != 0:
                key = load_ptr(key, stride)
            if is_tagged_int(key) == 0:
                return -1
            store_i64(words, index * 8, ptr_to_int(key) ^ flip)
            index = index + 1
        return 0
    return -1


def _strs_alike(keys, order, count: int, settled: int) -> int:
    """Whether strs with the same first bytes, zeros after their end, are
    equal: they have one length, and it is not above ``settled``."""
    length: int = load_i64(load_ptr(keys, load_i64(order, 0) * 8), PYSTROBJECT_BYTE_LEN_OFFSET)
    if length > settled:
        return 0
    index: int = 1
    while index < count:
        if load_i64(load_ptr(keys, load_i64(order, index * 8) * 8), PYSTROBJECT_BYTE_LEN_OFFSET) != length:
            return 0
        index = index + 1
    return 1


# Keys that the first words leave together get so many further ones, if they
# are more than a few. Then they are compared.
_WORD_LEVELS = 8
_WORD_GROUP = 8


def _order_by_words(keys, order, scratch, words, spare, count: int, reverse: int, place: int, levels: int) -> int:
    """Order the indices in ``order`` as a stable sort of the objects in
    ``keys``, without a callback: 1, 0 with nothing moved when the keys are of
    kinds that have no words, or -1 when a comparison may need a callback.

    ``place`` is where the words of the keys begin: at an item of tuples, or
    after so many bytes of strs. The other arrays have room for ``count``
    words each.
    """
    lead = load_ptr(keys, load_i64(order, 0) * 8)
    if ptr_is_null(lead) != 0:
        return 0
    kind: int = _type_of(lead)
    stride: int = 0
    if kind == PY_TYPE_TUPLE:
        stride = PYTUPLEOBJECT_ITEMS_OFFSET + place
        index: int = 0
        while index < count:
            key = load_ptr(keys, load_i64(order, index * 8) * 8)
            if (ptr_is_null(key) != 0 or _type_of(key) != PY_TYPE_TUPLE
                    or load_i64(key, PYTUPLEOBJECT_LEN_OFFSET) * 8 <= place):
                return 0
            index = index + 1
        lead = load_ptr(lead, stride)
        if ptr_is_null(lead) != 0:
            return 0
        kind = _type_of(lead)
    settled: int = _key_words(keys, order, stride, kind, 0 if stride != 0 else place, words, count, reverse)
    if settled < 0:
        return 0
    pcc_sort_words(words, order, spare, scratch, count)
    if settled == 0 and stride == 0:
        return 1
    start: int = 0
    while start < count:
        word: int = load_i64(words, start * 8)
        end: int = start + 1
        while end < count and load_i64(words, end * 8) == word:
            end = end + 1
        size: int = end - start
        group = ptr_add(order, start * 8)
        done: int = 0
        if size == 1 or (stride == 0 and _strs_alike(keys, group, size, settled) != 0):
            done = 1
        elif size > _WORD_GROUP and levels > 0 and (stride == 0 or settled == 0):
            done = _order_by_words(keys, group, scratch, ptr_add(words, start * 8), spare, size, reverse,
                    settled if stride == 0 else place + 8, levels - 1)
        if done == 0 and _tim_sort_indices(keys, _KEYED_PLAIN, group, scratch, size, reverse) < 0:
            done = -1
        if done < 0:
            return -1
        start = end
    return 1


def _first_order(order, count: int) -> None:
    index: int = 0
    while index < count:
        store_i64(order, index * 8, index)
        index = index + 1


def _tim_less(slots, keyed: int, first: int, second: int) -> int:
    # ``first`` < ``second``: 1/0, or -1 with an exception set. They are key
    # indices. Without a compare callable (0), ``slots`` is the private list
    # of keys, which owns both of them for the whole sort; with one (1), it
    # is sorted()'s root frame. Plain keys (2) are an array of objects; -1
    # then says that their comparison may run a callback, without an exception.
    if keyed == _KEYED_PLAIN:
        return _plain_less(load_ptr(slots, first * 8), load_ptr(slots, second * 8))
    if keyed == 0:
        items = load_ptr(slots, PYLISTOBJECT_ITEMS_OFFSET)
        left = load_ptr(items, first * 8)
        right = load_ptr(items, second * 8)
        if is_tagged_int(left) != 0 and is_tagged_int(right) != 0:
            return 1 if ptr_to_int(left) < ptr_to_int(right) else 0
        plain: int = _plain_less(left, right)
        if plain >= 0:
            return plain
        return _sort_before(left, right)
    return _sorted_less(slots, first, second)


def _tim_reverse(order, start: int, count: int) -> None:
    low: int = start
    high: int = start + count - 1
    while low < high:
        held: int = load_i64(order, low * 8)
        store_i64(order, low * 8, load_i64(order, high * 8))
        store_i64(order, high * 8, held)
        low = low + 1
        high = high - 1


def _tim_binarysort(slots, keyed: int, order, start: int, count: int, ok: int) -> int:
    # Stable binary insertion of order[start + ok:start + count].
    if ok == 0:
        ok = 1
    while ok < count:
        pivot: int = load_i64(order, (start + ok) * 8)
        low: int = 0
        high: int = ok
        while low < high:
            middle: int = (low + high) >> 1
            less: int = _tim_less(slots, keyed, pivot, load_i64(order, (start + middle) * 8))
            if less < 0:
                return -1
            if less != 0:
                high = middle
            else:
                low = middle + 1
        move: int = ok
        while move > low:
            store_i64(order, (start + move) * 8, load_i64(order, (start + move - 1) * 8))
            move = move - 1
        store_i64(order, (start + low) * 8, pivot)
        ok = ok + 1
    return 0


def _tim_count_run(slots, keyed: int, order, start: int, remaining: int) -> int:
    # The run at start, made ascending in place; -1 with an exception set.
    n: int = 1
    scanning: int = 1
    while scanning != 0 and n < remaining:
        smaller: int = _tim_less(slots, keyed, load_i64(order, (start + n) * 8),
                                    load_i64(order, (start + n - 1) * 8))
        if smaller < 0:
            return -1
        if smaller != 0:
            scanning = 0
        else:
            n = n + 1
    if n == remaining:
        return n
    if n > 1:
        rising: int = _tim_less(slots, keyed, load_i64(order, start * 8),
                                   load_i64(order, (start + n - 1) * 8))
        if rising < 0:
            return -1
        if rising != 0:
            return n
        # The ascending prefix is all equal: continue it as a descending run.
        _tim_reverse(order, start, n)
    n = n + 1
    # Equal stretches of the descending run are reversed as they end, so the
    # final whole-run reversal restores their original order.
    equal: int = 0
    descending: int = 1
    while descending != 0 and n < remaining:
        smaller = _tim_less(slots, keyed, load_i64(order, (start + n) * 8),
                               load_i64(order, (start + n - 1) * 8))
        if smaller < 0:
            return -1
        if smaller != 0:
            if equal != 0:
                equal = equal + 1
                _tim_reverse(order, start + n - equal, equal)
                equal = 0
            n = n + 1
        else:
            larger: int = _tim_less(slots, keyed, load_i64(order, (start + n - 1) * 8),
                                       load_i64(order, (start + n) * 8))
            if larger < 0:
                return -1
            if larger != 0:
                descending = 0
            else:
                equal = equal + 1
                n = n + 1
    if equal != 0:
        equal = equal + 1
        _tim_reverse(order, start + n - equal, equal)
    _tim_reverse(order, start, n)
    # The reversed run may continue with a naturally ascending suffix.
    extending: int = 1
    while extending != 0 and n < remaining:
        smaller = _tim_less(slots, keyed, load_i64(order, (start + n) * 8),
                               load_i64(order, (start + n - 1) * 8))
        if smaller < 0:
            return -1
        if smaller != 0:
            extending = 0
        else:
            n = n + 1
    return n


def _tim_gallop_left(slots, keyed: int, key: int, array, start: int, n: int, hint: int) -> int:
    # k in 0..n with array[k-1] < key <= array[k] over array[start:start+n].
    last: int = 0
    ofs: int = 1
    less: int = _tim_less(slots, keyed, load_i64(array, (start + hint) * 8), key)
    if less < 0:
        return -1
    if less != 0:
        maximum: int = n - hint
        going: int = 1
        while going != 0 and ofs < maximum:
            less = _tim_less(slots, keyed, load_i64(array, (start + hint + ofs) * 8), key)
            if less < 0:
                return -1
            if less != 0:
                last = ofs
                ofs = (ofs << 1) + 1
            else:
                going = 0
        if ofs > maximum:
            ofs = maximum
        last = last + hint
        ofs = ofs + hint
    else:
        maximum = hint + 1
        going = 1
        while going != 0 and ofs < maximum:
            less = _tim_less(slots, keyed, load_i64(array, (start + hint - ofs) * 8), key)
            if less < 0:
                return -1
            if less != 0:
                going = 0
            else:
                last = ofs
                ofs = (ofs << 1) + 1
        if ofs > maximum:
            ofs = maximum
        previous: int = last
        last = hint - ofs
        ofs = hint - previous
    last = last + 1
    while last < ofs:
        middle: int = last + ((ofs - last) >> 1)
        less = _tim_less(slots, keyed, load_i64(array, (start + middle) * 8), key)
        if less < 0:
            return -1
        if less != 0:
            last = middle + 1
        else:
            ofs = middle
    return ofs


def _tim_gallop_right(slots, keyed: int, key: int, array, start: int, n: int, hint: int) -> int:
    # k in 0..n with array[k-1] <= key < array[k] over array[start:start+n].
    last: int = 0
    ofs: int = 1
    less: int = _tim_less(slots, keyed, key, load_i64(array, (start + hint) * 8))
    if less < 0:
        return -1
    if less != 0:
        maximum: int = hint + 1
        going: int = 1
        while going != 0 and ofs < maximum:
            less = _tim_less(slots, keyed, key, load_i64(array, (start + hint - ofs) * 8))
            if less < 0:
                return -1
            if less != 0:
                last = ofs
                ofs = (ofs << 1) + 1
            else:
                going = 0
        if ofs > maximum:
            ofs = maximum
        previous: int = last
        last = hint - ofs
        ofs = hint - previous
    else:
        maximum = n - hint
        going = 1
        while going != 0 and ofs < maximum:
            less = _tim_less(slots, keyed, key, load_i64(array, (start + hint + ofs) * 8))
            if less < 0:
                return -1
            if less != 0:
                going = 0
            else:
                last = ofs
                ofs = (ofs << 1) + 1
        if ofs > maximum:
            ofs = maximum
        last = last + hint
        ofs = ofs + hint
    last = last + 1
    while last < ofs:
        middle: int = last + ((ofs - last) >> 1)
        less = _tim_less(slots, keyed, key, load_i64(array, (start + middle) * 8))
        if less < 0:
            return -1
        if less != 0:
            ofs = middle
        else:
            last = middle + 1
    return ofs


def _tim_merge_lo(slots, keyed: int, order, scratch, state, a_start: int, na: int, b_start: int, nb: int) -> int:
    # Merge with run A (na <= nb) copied to scratch; fill from the left.
    memmove(scratch, ptr_add(order, a_start * 8), na * 8)
    dest: int = a_start
    pa: int = 0
    pb: int = b_start
    store_i64(order, dest * 8, load_i64(order, pb * 8))
    dest = dest + 1
    pb = pb + 1
    nb = nb - 1
    # outcome: 0 merging, 1 done, 2 copy B then A's last, 3 failed.
    outcome: int = 0
    if nb == 0:
        outcome = 1
    elif na == 1:
        outcome = 2
    min_gallop: int = load_i64(state, _TIM_MIN_GALLOP)
    while outcome == 0:
        acount: int = 0
        bcount: int = 0
        straight: int = 1
        while outcome == 0 and straight != 0:
            less: int = _tim_less(slots, keyed, load_i64(order, pb * 8), load_i64(scratch, pa * 8))
            if less < 0:
                outcome = 3
            elif less != 0:
                store_i64(order, dest * 8, load_i64(order, pb * 8))
                dest = dest + 1
                pb = pb + 1
                bcount = bcount + 1
                acount = 0
                nb = nb - 1
                if nb == 0:
                    outcome = 1
                elif bcount >= min_gallop:
                    straight = 0
            else:
                store_i64(order, dest * 8, load_i64(scratch, pa * 8))
                dest = dest + 1
                pa = pa + 1
                acount = acount + 1
                bcount = 0
                na = na - 1
                if na == 1:
                    outcome = 2
                elif acount >= min_gallop:
                    straight = 0
        if outcome == 0:
            min_gallop = min_gallop + 1
            galloping: int = 1
            while outcome == 0 and galloping != 0:
                if min_gallop > 1:
                    min_gallop = min_gallop - 1
                store_i64(state, _TIM_MIN_GALLOP, min_gallop)
                k: int = _tim_gallop_right(slots, keyed, load_i64(order, pb * 8), scratch, pa, na, 0)
                acount = k
                if k < 0:
                    outcome = 3
                elif k != 0:
                    memmove(ptr_add(order, dest * 8), ptr_add(scratch, pa * 8), k * 8)
                    dest = dest + k
                    pa = pa + k
                    na = na - k
                    if na == 1:
                        outcome = 2
                    elif na == 0:
                        outcome = 1
                if outcome == 0:
                    store_i64(order, dest * 8, load_i64(order, pb * 8))
                    dest = dest + 1
                    pb = pb + 1
                    nb = nb - 1
                    if nb == 0:
                        outcome = 1
                if outcome == 0:
                    k = _tim_gallop_left(slots, keyed, load_i64(scratch, pa * 8), order, pb, nb, 0)
                    bcount = k
                    if k < 0:
                        outcome = 3
                    elif k != 0:
                        memmove(ptr_add(order, dest * 8), ptr_add(order, pb * 8), k * 8)
                        dest = dest + k
                        pb = pb + k
                        nb = nb - k
                        if nb == 0:
                            outcome = 1
                if outcome == 0:
                    store_i64(order, dest * 8, load_i64(scratch, pa * 8))
                    dest = dest + 1
                    pa = pa + 1
                    na = na - 1
                    if na == 1:
                        outcome = 2
                if outcome == 0 and acount < 7 and bcount < 7:
                    galloping = 0
            if outcome == 0:
                # Penalize leaving galloping mode.
                min_gallop = min_gallop + 1
                store_i64(state, _TIM_MIN_GALLOP, min_gallop)
    if outcome == 2:
        # A's last element belongs at the end of the merge.
        memmove(ptr_add(order, dest * 8), ptr_add(order, pb * 8), nb * 8)
        store_i64(order, (dest + nb) * 8, load_i64(scratch, pa * 8))
        return 0
    if na != 0:
        memmove(ptr_add(order, dest * 8), ptr_add(scratch, pa * 8), na * 8)
    return 0 if outcome == 1 else -1


def _tim_merge_hi(slots, keyed: int, order, scratch, state, a_start: int, na: int, b_start: int, nb: int) -> int:
    # Merge with run B (na >= nb) copied to scratch; fill from the right.
    memmove(scratch, ptr_add(order, b_start * 8), nb * 8)
    dest: int = b_start + nb - 1
    pa: int = a_start + na - 1
    pb: int = nb - 1
    store_i64(order, dest * 8, load_i64(order, pa * 8))
    dest = dest - 1
    pa = pa - 1
    na = na - 1
    # outcome: 0 merging, 1 done, 2 copy A then B's first, 3 failed.
    outcome: int = 0
    if na == 0:
        outcome = 1
    elif nb == 1:
        outcome = 2
    min_gallop: int = load_i64(state, _TIM_MIN_GALLOP)
    while outcome == 0:
        acount: int = 0
        bcount: int = 0
        straight: int = 1
        while outcome == 0 and straight != 0:
            less: int = _tim_less(slots, keyed, load_i64(scratch, pb * 8), load_i64(order, pa * 8))
            if less < 0:
                outcome = 3
            elif less != 0:
                store_i64(order, dest * 8, load_i64(order, pa * 8))
                dest = dest - 1
                pa = pa - 1
                acount = acount + 1
                bcount = 0
                na = na - 1
                if na == 0:
                    outcome = 1
                elif acount >= min_gallop:
                    straight = 0
            else:
                store_i64(order, dest * 8, load_i64(scratch, pb * 8))
                dest = dest - 1
                pb = pb - 1
                bcount = bcount + 1
                acount = 0
                nb = nb - 1
                if nb == 1:
                    outcome = 2
                elif bcount >= min_gallop:
                    straight = 0
        if outcome == 0:
            min_gallop = min_gallop + 1
            galloping: int = 1
            while outcome == 0 and galloping != 0:
                if min_gallop > 1:
                    min_gallop = min_gallop - 1
                store_i64(state, _TIM_MIN_GALLOP, min_gallop)
                k: int = _tim_gallop_right(slots, keyed, load_i64(scratch, pb * 8), order, a_start, na, na - 1)
                if k < 0:
                    outcome = 3
                if outcome == 0:
                    k = na - k
                    acount = k
                    if k != 0:
                        dest = dest - k
                        pa = pa - k
                        memmove(ptr_add(order, (dest + 1) * 8), ptr_add(order, (pa + 1) * 8), k * 8)
                        na = na - k
                        if na == 0:
                            outcome = 1
                if outcome == 0:
                    store_i64(order, dest * 8, load_i64(scratch, pb * 8))
                    dest = dest - 1
                    pb = pb - 1
                    nb = nb - 1
                    if nb == 1:
                        outcome = 2
                if outcome == 0:
                    k = _tim_gallop_left(slots, keyed, load_i64(order, pa * 8), scratch, 0, nb, nb - 1)
                    if k < 0:
                        outcome = 3
                if outcome == 0:
                    k = nb - k
                    bcount = k
                    if k != 0:
                        dest = dest - k
                        pb = pb - k
                        memmove(ptr_add(order, (dest + 1) * 8), ptr_add(scratch, (pb + 1) * 8), k * 8)
                        nb = nb - k
                        if nb == 1:
                            outcome = 2
                        elif nb == 0:
                            outcome = 1
                if outcome == 0:
                    store_i64(order, dest * 8, load_i64(order, pa * 8))
                    dest = dest - 1
                    pa = pa - 1
                    na = na - 1
                    if na == 0:
                        outcome = 1
                if outcome == 0 and acount < 7 and bcount < 7:
                    galloping = 0
            if outcome == 0:
                min_gallop = min_gallop + 1
                store_i64(state, _TIM_MIN_GALLOP, min_gallop)
    if outcome == 2:
        # B's first element belongs at the front of the merge.
        memmove(ptr_add(order, (dest + 1 - na) * 8), ptr_add(order, (pa + 1 - na) * 8), na * 8)
        dest = dest - na
        store_i64(order, dest * 8, load_i64(scratch, pb * 8))
        return 0
    if nb != 0:
        memmove(ptr_add(order, (dest - (nb - 1)) * 8), scratch, nb * 8)
    return 0 if outcome == 1 else -1


def _tim_merge_at(slots, keyed: int, order, scratch, state, i: int) -> int:
    # Merge pending runs i and i + 1 (i is the second- or third-to-last).
    bases = ptr_add(state, _TIM_RUN_BASES)
    lengths = ptr_add(state, _TIM_RUN_LENGTHS)
    powers = ptr_add(state, _TIM_RUN_POWERS)
    pending: int = load_i64(state, _TIM_PENDING)
    a_start: int = load_i64(bases, i * 8)
    na: int = load_i64(lengths, i * 8)
    b_start: int = load_i64(bases, (i + 1) * 8)
    nb: int = load_i64(lengths, (i + 1) * 8)
    store_i64(lengths, i * 8, na + nb)
    if i == pending - 3:
        store_i64(bases, (i + 1) * 8, load_i64(bases, (i + 2) * 8))
        store_i64(lengths, (i + 1) * 8, load_i64(lengths, (i + 2) * 8))
        store_i64(powers, (i + 1) * 8, load_i64(powers, (i + 2) * 8))
    store_i64(state, _TIM_PENDING, pending - 1)
    # Elements of A before B's first are already in place.
    k: int = _tim_gallop_right(slots, keyed, load_i64(order, b_start * 8), order, a_start, na, 0)
    if k < 0:
        return -1
    a_start = a_start + k
    na = na - k
    if na == 0:
        return 0
    # Elements of B after A's last are already in place.
    nb = _tim_gallop_left(slots, keyed, load_i64(order, (a_start + na - 1) * 8), order, b_start, nb, nb - 1)
    if nb <= 0:
        return nb
    if na <= nb:
        return _tim_merge_lo(slots, keyed, order, scratch, state, a_start, na, b_start, nb)
    return _tim_merge_hi(slots, keyed, order, scratch, state, a_start, na, b_start, nb)


def _tim_power(s1: int, n1: int, n2: int, n: int) -> int:
    # The powersort depth of the boundary between runs at s1 (powerloop).
    result: int = 0
    a: int = 2 * s1 + n1
    b: int = a + n1 + n2
    looping: int = 1
    while looping != 0:
        result = result + 1
        if a >= n:
            a = a - n
            b = b - n
        elif b >= n:
            looping = 0
        if looping != 0:
            a = a << 1
            b = b << 1
    return result


def _tim_found_new_run(slots, keyed: int, order, scratch, state, n2: int) -> int:
    pending: int = load_i64(state, _TIM_PENDING)
    if pending == 0:
        return 0
    bases = ptr_add(state, _TIM_RUN_BASES)
    lengths = ptr_add(state, _TIM_RUN_LENGTHS)
    powers = ptr_add(state, _TIM_RUN_POWERS)
    power: int = _tim_power(load_i64(bases, (pending - 1) * 8), load_i64(lengths, (pending - 1) * 8),
                            n2, load_i64(state, _TIM_LISTLEN))
    while pending > 1 and load_i64(powers, (pending - 2) * 8) > power:
        if _tim_merge_at(slots, keyed, order, scratch, state, pending - 2) < 0:
            return -1
        pending = load_i64(state, _TIM_PENDING)
    store_i64(powers, (pending - 1) * 8, power)
    return 0


def _sorted_merge_indices(slots, keyed: int, order, scratch, count: int, reverse: int) -> int:
    """Sort the indices in ``order`` by their keys; 0, or -1 with an
    exception set. Leaves the permutation in ``order`` and in ``scratch``
    (_sorted_reorder_values).
    """
    if keyed == _KEYED_LIST:
        words = malloc(count * 16)
        done: int = 0
        if ptr_is_null(words) == 0:
            done = _order_by_words(load_ptr(slots, PYLISTOBJECT_ITEMS_OFFSET), order, scratch, words,
                    ptr_add(words, count * 8), count, reverse, 0, _WORD_LEVELS)
            free(words)
        if done > 0:
            memmove(scratch, order, count * 8)
            return 0
        _first_order(order, count)
    return _tim_sort_indices(slots, keyed, order, scratch, count, reverse)


def _tim_sort_indices(slots, keyed: int, order, scratch, count: int, reverse: int) -> int:
    if reverse != 0:
        # Stable reverse sort: sort the reversed list, then reverse it back.
        _tim_reverse(order, 0, count)
    state = stack_alloc(_TIM_STATE_BYTES)
    store_i64(state, _TIM_MIN_GALLOP, 7)
    store_i64(state, _TIM_PENDING, 0)
    store_i64(state, _TIM_LISTLEN, count)
    mr_e: int = 0
    while (count >> mr_e) >= 64:
        mr_e = mr_e + 1
    store_i64(state, _TIM_MR_E, mr_e)
    store_i64(state, _TIM_MR_MASK, (1 << mr_e) - 1)
    store_i64(state, _TIM_MR_CURRENT, 0)
    low: int = 0
    remaining: int = count
    while remaining > 0:
        n: int = _tim_count_run(slots, keyed, order, low, remaining)
        if n < 0:
            return -1
        current: int = load_i64(state, _TIM_MR_CURRENT) + count
        minrun: int = current >> mr_e
        store_i64(state, _TIM_MR_CURRENT, current & load_i64(state, _TIM_MR_MASK))
        if n < minrun:
            force: int = minrun
            if remaining <= minrun:
                force = remaining
            if _tim_binarysort(slots, keyed, order, low, force, n) < 0:
                return -1
            n = force
        if _tim_found_new_run(slots, keyed, order, scratch, state, n) < 0:
            return -1
        pending: int = load_i64(state, _TIM_PENDING)
        store_i64(state, _TIM_RUN_BASES + pending * 8, low)
        store_i64(state, _TIM_RUN_LENGTHS + pending * 8, n)
        store_i64(state, _TIM_PENDING, pending + 1)
        low = low + n
        remaining = remaining - n
    pending = load_i64(state, _TIM_PENDING)
    while pending > 1:
        at: int = pending - 2
        if at > 0 and load_i64(state, _TIM_RUN_LENGTHS + (at - 1) * 8) < load_i64(state, _TIM_RUN_LENGTHS + (at + 1) * 8):
            at = at - 1
        if _tim_merge_at(slots, keyed, order, scratch, state, at) < 0:
            return -1
        pending = load_i64(state, _TIM_PENDING)
    if reverse != 0:
        _tim_reverse(order, 0, count)
    memmove(scratch, order, count * 8)
    return 0


def _sorted_reorder_values(values, pairs, scratch, count: int, capacity: int) -> int:
    # The final merge leaves the same permutation in order and scratch. Read
    # each scratch index before replacing it with the corresponding object.
    # Reuse order's larger allocation for old-slot/new-slot pairs, indexed by
    # OLD index.
    # The values list keeps all element owners: no per-element retain/drop,
    # and no managed pointer is live solely in an unregistered raw buffer.
    pcc_py_gc_minor_graph_lock()
    owner = pcc_gc_load_ptr(null(), values)
    if (load_i64(owner, PYLISTOBJECT_LENGTH_OFFSET) != count
            or load_i64(owner, PYLISTOBJECT_CAPACITY_OFFSET) != capacity):
        pcc_py_gc_minor_graph_unlock()
        return _sorted_error(cstr("sorted: work list changed during comparison"))
    old_items = load_ptr(owner, PYLISTOBJECT_ITEMS_OFFSET)
    if ptr_is_null(old_items) != 0:
        pcc_py_gc_minor_graph_unlock()
        return _sorted_error(cstr("sorted: missing work list payload"))
    index: int = 0
    while index < count:
        old_index: int = load_i64(scratch, index * _SORT_BYTES)
        old_slot = ptr_add(old_items, old_index * _SORT_BYTES)
        new_slot = ptr_add(scratch, index * _SORT_BYTES)
        store_ptr(new_slot, 0, pcc_gc_load_ptr(owner, old_slot))
        store_ptr(pairs, old_index * 2 * _SORT_BYTES, old_slot)
        store_ptr(pairs, old_index * 2 * _SORT_BYTES + _SORT_BYTES, new_slot)
        index = index + 1
    memset(ptr_add(scratch, count * _SORT_BYTES), 0, (capacity - count) * _SORT_BYTES)
    retargeted: int = 1
    index = 0
    while index < count:
        new_slot = ptr_add(scratch, index * _SORT_BYTES)
        index = index + 1
    old_inline: int = ptr_eq(old_items, ptr_add(owner, PYLISTOBJECT_SIZE))
    store_ptr(owner, PYLISTOBJECT_ITEMS_OFFSET, scratch)
    if old_inline != 0:
        memset(old_items, 0, 4 * C_POINTER_SIZE)
    pcc_py_gc_minor_graph_unlock()
    if old_inline == 0:
        free(old_items)
    return 0


def _plain_less(left, right) -> int:
    """``left < right`` when no callback can decide it: 1 or 0, else -1.

    Exact str and int/bool/float pairs order by value; exact tuples of
    those order by the first differing item, then by length, as
    _sequence_order does. Anything else needs the comparison protocol, and
    so does a NaN: unordered values make the result depend on the sorting
    algorithm, which this path does not share with the general one.
    """
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
        return -1
    kind_left: int = _type_of(left)
    kind_right: int = _type_of(right)
    if kind_left == PY_TYPE_STR and kind_right == PY_TYPE_STR:
        if ptr_eq(left, right) != 0:
            return 0
        return 1 if _str_threeway(left, right) < 0 else 0
    if _is_number_tag(kind_left) != 0 and _is_number_tag(kind_right) != 0:
        plain: int = _cmp_threeway(left, right)
        if plain == PY_OBJ_CMP_UNORDERED:
            return -1
        return 1 if plain < 0 else 0
    if kind_left != PY_TYPE_TUPLE or kind_right != PY_TYPE_TUPLE:
        return -1
    length_left: int = load_i64(left, PYTUPLEOBJECT_LEN_OFFSET)
    length_right: int = load_i64(right, PYTUPLEOBJECT_LEN_OFFSET)
    verdict: int = -2
    index: int = 0
    while verdict == -2:
        if index >= length_left or index >= length_right:
            verdict = 1 if length_left < length_right else 0
        else:
            item_left = load_ptr(left, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
            item_right = load_ptr(right, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
            if ptr_eq(item_left, item_right) == 0:
                if ptr_is_null(item_left) != 0 or ptr_is_null(item_right) != 0:
                    verdict = -1
                else:
                    item_kind_left: int = _type_of(item_left)
                    item_kind_right: int = _type_of(item_right)
                    if (item_kind_left == PY_TYPE_STR and item_kind_right == PY_TYPE_STR) or (
                        _is_number_tag(item_kind_left) != 0 and _is_number_tag(item_kind_right) != 0
                    ):
                        comparison: int = _cmp_threeway(item_left, item_right)
                        if comparison == PY_OBJ_CMP_UNORDERED:
                            verdict = -1
                        elif comparison != 0:
                            verdict = 1 if comparison < 0 else 0
                    else:
                        verdict = -1
            index = index + 1
    return verdict


# The lists up to this length need no memory beside the stack to be sorted.
_SORT_STACK_COUNT = 64
# With other threads one holds a list's lock to sort this many items, which
# takes a few milliseconds. The general protocol, which shows them an empty
# list meanwhile, sorts a longer one.
_SORT_SHARED_COUNT = 65536


def _sort_items(items, count: int, reverse: int, work, room: int) -> int:
    """Sort an array of objects in place when that runs no callback: 1, or 0
    with the array unchanged. ``work`` has ``room`` bytes: 32 for each item,
    or 8, which small ints need. The array is that of a private list, or the
    caller holds the list's lock; it has the same owners before and after."""
    if is_tagged_int(load_ptr(items, 0)) != 0 and pcc_sort_tagged_items(items, work, count, reverse) != 0:
        return 1
    if room < count * 32:
        return 0
    scratch = ptr_add(work, count * 8)
    _first_order(work, count)
    done: int = _order_by_words(items, work, scratch, ptr_add(work, count * 16), ptr_add(work, count * 24), count,
            reverse, 0, _WORD_LEVELS)
    if done == 0:
        done = 1 + _tim_sort_indices(items, _KEYED_PLAIN, work, scratch, count, reverse)
    if done <= 0:
        return 0
    index: int = 0
    while index < count:
        store_ptr(scratch, index * 8, load_ptr(items, load_i64(work, index * 8) * 8))
        index = index + 1
    memmove(items, scratch, count * 8)
    return 1


def _sort_list(lst, reverse: int, shared: int) -> int:
    """_sort_items for a list, in one transaction of it when it is
    ``shared``. 1, or 0 with the list unchanged."""
    stacked = stack_alloc(_SORT_STACK_COUNT * 32)
    share: int = 8
    while True:
        if shared != 0:
            pcc_list_lock(lst)
        count: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
        if count > 1 and is_tagged_int(load_ptr(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), 0)) == 0:
            share = 32
        if shared != 0:
            pcc_list_unlock(lst)
        if count < 2:
            return 1
        if shared != 0 and count > _SORT_SHARED_COUNT and load_i32(global_addr("pcc_sole_thread"), 0) != 1:
            return 0
        work = stacked
        room: int = _SORT_STACK_COUNT * 32
        if count * share > room:
            # Other threads may append meanwhile.
            room = (count + (count >> 3) * shared) * share
            work = malloc(room)
            if ptr_is_null(work) != 0:
                return 0
        if shared != 0:
            pcc_list_lock(lst)
        count = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
        # Without an answer the list outgrew the memory: again, with more.
        done: int = -1
        if count < 2:
            done = 1
        elif count * share <= room:
            done = _sort_items(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), count, reverse, work, room)
        if shared != 0:
            pcc_list_unlock(lst)
        if ptr_eq(work, stacked) == 0:
            free(work)
        if done > 0 or (done == 0 and share == 32):
            return done
        if done == 0:
            share = 32
    return 0


@c_abi_export("pcc_list_sort_plain")
def pcc_list_sort_plain(lst, reverse: int) -> int:
    """list.sort() without a key where no comparison runs a callback: 1, or 0
    with the list unchanged when the general protocol must sort it.

    One transaction of the list permutes the owners that it has, as
    list.reverse does: no count changes, and no thread sees a part of it.
    """
    if (load_i32(global_addr('pcc_gc_list_container_mode'), 0) == 0
            or load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) != 0
            or ptr_is_null(lst) != 0 or _type_of(lst) != PY_TYPE_LIST):
        return 0
    return _sort_list(lst, reverse, 1)


def _sorted_gc0(source_slot, reverse: int, result_slot) -> int:
    """GC0 sorted() of a list or tuple whose order needs no callback.

    The sorted list is private until it is published, GC0 never relocates
    and its cycle collector derives roots from reference counts, so the copy
    is retained in one transaction under the source's list lock
    (pcc_gc_try_init_ptr_locked) and sorted in place without slot roots or
    leases (_sort_list). One mode-lease reservation keeps a backend switch out. A comparison that may run a callback, a
    refused retain or an unexpected source releases the copy: nothing
    observable has happened and the general protocol starts over. Returns 1
    with the list in result_slot, 0 when the general protocol must run, -1
    with an exception after an allocation failure.
    """
    if (load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) != 0 or load_i32(global_addr('pcc_gc_refcount_atomic'), 0) == 0):
        return 0
    source = load_ptr(source_slot, 0)
    if ptr_is_null(source) != 0 or is_tagged_int(source) != 0:
        return 0
    kind: int = _type_of(source)
    if kind != PY_TYPE_LIST and kind != PY_TYPE_TUPLE:
        return 0
    # The reservation only fences a collector switch, which no thread can
    # start once an object exists (pcc_gc_set_backend refuses it).
    shard: int = pcc_gc_mode_lease_shard_index(source)
    reserved: int = 0
    if atomic_load_i32(global_addr("pcc_gc_backend_frozen"), 0, "acquire") == 0:
        if pcc_gc_mode_lease_reserve_shard(shard) != 0:
            return 0
        reserved = 1
    status: int = 1
    # A switch may have completed between the gate and the reservation.
    if load_i32(global_addr('pcc_gc_refcount_atomic'), 0) == 0:
        status = 0
    out = null()
    if status == 1:
        hint: int = 0
        if kind == PY_TYPE_LIST:
            hint = load_i64(source, PYLISTOBJECT_LENGTH_OFFSET)
        else:
            hint = load_i64(source, PYTUPLEOBJECT_LEN_OFFSET)
        out = py_list_new(hint)
        if ptr_is_null(out) != 0:
            status = -1
    count: int = 0
    if status == 1:
        pcc_list_lock(source)
        source_items = ptr_add(source, PYTUPLEOBJECT_ITEMS_OFFSET)
        if kind == PY_TYPE_LIST:
            count = load_i64(source, PYLISTOBJECT_LENGTH_OFFSET)
            source_items = load_ptr(source, PYLISTOBJECT_ITEMS_OFFSET)
        else:
            count = load_i64(source, PYTUPLEOBJECT_LEN_OFFSET)
        if count < 0 or count > load_i64(out, PYLISTOBJECT_CAPACITY_OFFSET):
            status = 0
        out_items = load_ptr(out, PYLISTOBJECT_ITEMS_OFFSET)
        copied: int = 0
        while status == 1 and copied < count:
            if pcc_gc_try_init_ptr_locked(
                ptr_add(out_items, copied * C_POINTER_SIZE),
                ptr_add(source_items, copied * C_POINTER_SIZE),
            ) == 0:
                status = 0
            else:
                copied = copied + 1
                store_i64(out, PYLISTOBJECT_LENGTH_OFFSET, copied)
        pcc_list_unlock(source)
    if status == 1:
        status = _sort_list(out, reverse, 0)
    if status == 1:
        store_ptr(result_slot, 0, out)
    elif ptr_is_null(out) == 0:
        py_decref(out)
    if status < 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("sorted: out of memory")))
    if reserved != 0 and pcc_gc_mode_lease_release_shard(shard) != 0:
        pcc_platform_abort()
        return -1
    return status


@c_abi_export("py_obj_sorted_slots")
def py_obj_sorted_slots(source_slot, key_slot, compare_slot, reverse: int, result_slot) -> int:
    if (ptr_is_null(key_slot) != 0 and ptr_is_null(compare_slot) != 0
            and ptr_is_null(source_slot) == 0 and ptr_is_null(result_slot) == 0
            and ptr_is_null(load_ptr(result_slot, 0)) != 0):
        fast: int = _sorted_gc0(source_slot, reverse, result_slot)
        if fast > 0:
            return 0
        if fast < 0:
            return -1
    return _sorted_slots_body(source_slot, key_slot, compare_slot, reverse, null(), result_slot)


@c_abi_export("py_obj_sorted_reverse_slots")
def py_obj_sorted_reverse_slots(source_slot, key_slot, compare_slot, reverse_slot, result_slot) -> int:
    return _sorted_slots_body(source_slot, key_slot, compare_slot, 0, reverse_slot, result_slot)


def _sorted_slots_body(source_slot, key_slot, compare_slot, reverse: int, reverse_slot, result_slot) -> int:
    if ptr_is_null(source_slot) != 0 or ptr_is_null(result_slot) != 0:
        return _sorted_error(cstr("sorted: missing source or result root"))
    if ptr_is_null(load_ptr(result_slot, 0)) == 0:
        return _sorted_error(cstr("sorted: result root must be empty"))
    slots = stack_alloc(_SORT_COUNT * _SORT_BYTES)
    memset(slots, 0, _SORT_COUNT * _SORT_BYTES)
    pcc_gc_frame_enter(global_addr("pcc_sorted_owned_map"), slots)
    status: int = _sorted_copy(slots, _SORT_SOURCE, source_slot)
    if status == 0:
        status = _sorted_copy(slots, _SORT_KEY, key_slot)
    if status == 0:
        status = _sorted_copy(slots, _SORT_COMPARE, compare_slot)
    if status == 0:
        status = _sorted_copy(slots, _SORT_REVERSE, reverse_slot)
    source = ptr_add(slots, _SORT_SOURCE * _SORT_BYTES)
    values = ptr_add(slots, _SORT_VALUES * _SORT_BYTES)
    error = ptr_add(slots, _SORT_ERROR * _SORT_BYTES)
    if status == 0:
        store_ptr(values, 0, py_list_new(0))
        status = _sorted_adopt(slots, _SORT_VALUES)
    if status == 0:
        py_list_extend(load_ptr(values, 0), load_ptr(source, 0))
        if py_err_occurred() != 0:
            status = -1
    if status == 0 and ptr_is_null(reverse_slot) == 0:
        # CPython sorted constructs its new list before list.sort parses and
        # truth-tests reverse. Iterator failures therefore take precedence,
        # and a truth callback sees the input snapshot already completed.
        reverse = py_obj_truthy(load_ptr(slots, _SORT_REVERSE * _SORT_BYTES))
        if py_err_occurred() != 0:
            status = -1
    if status == 0:
        status = _sorted_prepare_keys(slots)
    count: int = 0
    capacity: int = 0
    order = null()
    scratch = null()
    if status == 0:
        pcc_py_gc_minor_graph_lock()
        owner = pcc_gc_load_ptr(null(), values)
        count = load_i64(owner, PYLISTOBJECT_LENGTH_OFFSET)
        capacity = load_i64(owner, PYLISTOBJECT_CAPACITY_OFFSET)
        pcc_py_gc_minor_graph_unlock()
        if (count < 0 or count > 576460752303423487 or capacity < count
                or capacity > 1152921504606846975):
            status = _sorted_error(cstr("sorted: index buffer is too large"))
        elif count > 1:
            order = malloc(count * 2 * _SORT_BYTES)
            # This buffer becomes the list payload after the final merge.
            scratch = malloc(capacity * _SORT_BYTES)
            if ptr_is_null(order) != 0 or ptr_is_null(scratch) != 0:
                status = _sorted_error(cstr("sorted: cannot allocate index buffer"))
    if status == 0 and count > 1:
        index = 0
        while index < count:
            store_i64(order, index * _SORT_BYTES, index)
            index = index + 1
        if ptr_is_null(load_ptr(slots, _SORT_COMPARE * _SORT_BYTES)) == 0:
            status = _sorted_merge_indices(slots, 1, order, scratch, count, reverse)
        else:
            status = _sorted_merge_indices(
                load_ptr(slots, _SORT_KEYS * _SORT_BYTES), 0, order, scratch, count, reverse)
        if status == 0:
            status = _sorted_reorder_values(values, order, scratch, count, capacity)
            if status == 0:
                scratch = null()  # The values list now owns this allocation.
    if status == 0:
        status = pcc_gc_root_move(result_slot, values)
        if status != 0:
            _sorted_error(cstr("sorted: cannot transfer result owner"))
    py_tls_exc_swap_slot(error)
    free(scratch)
    free(order)
    index = _SORT_ERROR - 1
    while index >= 0:
        _sorted_drop(slots, index)
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(slots)
    return status


def _sort_before(left, right) -> int:
    """``left < right`` for py_obj_sorted: 1/0, or -1 with an exception set.
    Same-kind str and number pairs skip the protocol dispatch."""
    if ptr_is_null(left) == 0 and ptr_is_null(right) == 0:
        kind_left: int = _type_of(left)
        kind_right: int = _type_of(right)
        if (kind_left == PY_TYPE_STR and kind_right == PY_TYPE_STR) or (
            _is_number_tag(kind_left) != 0 and _is_number_tag(kind_right) != 0
        ):
            return 1 if _cmp_threeway(left, right) == -1 else 0
    verdict: int = _obj_order(left, right, _ORDER_LT)
    if py_err_occurred() != 0:
        return -1
    return verdict


def _sorted_release_list(items) -> None:
    # Balanced slot clears, then the owner itself (see the merge below).
    count: int = py_list_len(items)
    index: int = 0
    while index < count:
        py_list_set(items, index, null())
        index = index + 1
    store_i64(items, 16, 0)
    py_decref(items)


def _sorted_permute_work_list(work, order, positions, count: int) -> None:
    """Rearrange a private work list's elements into ``order`` in place.

    Each element keeps its one reference; slots are rewritten inside one
    graph transaction, each through the slot write barrier, so a collector
    never observes a half-permuted list. ``positions`` is count words of
    scratch.
    """
    pcc_py_gc_minor_graph_lock()
    items = load_ptr(work, PYLISTOBJECT_ITEMS_OFFSET)
    index: int = 0
    while index < count:
        source = ptr_add(items, load_i64(order, index * 8) * 8)
        store_ptr(positions, index * 8, pcc_gc_load_ptr(work, source))
        index = index + 1
    index = 0
    while index < count:
        slot = ptr_add(items, index * 8)
        store_ptr(slot, 0, load_ptr(positions, index * 8))
        index = index + 1
    pcc_py_gc_minor_graph_unlock()


@c_abi_export("py_list_sort_by_keys")
def py_list_sort_by_keys(values, keys, reverse: int) -> int:
    """Rearrange the list ``values`` by the parallel list ``keys``.

    For ``list.sort(key=...)`` whose key the compiler evaluated itself. Both
    lists are private to that sort. Keys compare with ``<`` alone, and equal
    keys keep their items' order, for reverse=True too. Returns 0, or -1 with
    the exception a comparison raised and ``values`` unchanged.
    """
    count: int = py_list_len(values)
    if py_list_len(keys) != count:
        py_raise_owned(py_exc_new(2, cstr("list.sort lost a key")))
        return -1
    if count < 2:
        return 0
    order = malloc(count * 8)
    scratch = malloc(count * 8)
    status: int = -1
    if ptr_is_null(order) != 0 or ptr_is_null(scratch) != 0:
        py_raise_owned(py_exc_new(19, cstr("list.sort: out of memory")))
    else:
        index: int = 0
        while index < count:
            store_i64(order, index * 8, index)
            index = index + 1
        status = _sorted_merge_indices(keys, _KEYED_LIST, order, scratch, count, reverse)
        if status == 0:
            _sorted_permute_work_list(values, order, scratch, count)
    free(scratch)
    free(order)
    return status


@c_abi_export("py_obj_sorted")
def py_obj_sorted(x):
    if ptr_is_null(x) != 0:
        return null()
    x_slot = stack_alloc(8)
    store_ptr(x_slot, 0, x)
    x_handle = null()
    n: int = py_obj_len(x)
    if ptr_is_null(x_handle) == 0:
        x = pcc_gc_load_ptr(null(), x_slot)
    # py_obj_len is a sizing hint only; a custom iterator (no __len__) raises
    # from it, and a pending exception would abort the iterator loop below
    # (yielding []). Clear it — the iterator branch handles length-less srcs.
    if py_err_occurred() != 0:
        py_clear_exception()
        n = 0
    out = py_list_new(n)
    if ptr_is_null(out) != 0:
        if ptr_is_null(x_handle) == 0:
            pcc_gc_scheduler_root_unregister_handle(x_handle)
        return null()
    listed = py_dict_view_list(x)
    if ptr_is_null(listed) == 0:
        # A dict view: sort the list of its items.
        py_decref(out)
        out = listed
    elif _type_of(x) == PY_TYPE_DICT:
        # dict -> sort its keys. py_obj_getitem(dict, int) would look up the
        # int as a KEY (returns NULL -> [<null>,...]); use py_dict_keys instead.
        # (The C py_obj_sorted uses the iterator protocol for all non-indexables;
        # the port handles the common dict case here — generator/range in
        # default mode still fall to the indexable else-path, a follow-on.)
        keys = py_dict_keys(x)
        if ptr_is_null(keys) == 0:
            nk: int = py_list_len(keys)
            ki: int = 0
            while ki < nk:
                el = py_list_get(keys, ki)
                py_list_append(out, el)
                py_decref(el)
                ki = ki + 1
            py_decref(keys)
    else:
        # General length-less iterable (custom __iter__/__next__ class,
        # generator, range): use the iterator protocol — matching the C
        # py_obj_sorted. The old index-based py_obj_len + py_obj_getitem
        # path yielded [] for anything without __len__/__getitem__.
        it = py_obj_iter(x)
        if ptr_is_null(it) == 0:
            it_slot = stack_alloc(8)
            store_ptr(it_slot, 0, it)
            it_handle = null()
            it_done: int = 0
            while it_done == 0:
                if ptr_is_null(it_handle) == 0:
                    it = pcc_gc_load_ptr(null(), it_slot)
                el = py_obj_iter_next(it)
                if ptr_is_null(it_handle) == 0:
                    it = pcc_gc_load_ptr(null(), it_slot)
                if ptr_is_null(el) != 0:
                    if py_err_occurred() != 0:
                        cur = py_current_exception()
                        stop = py_exc_builtin_class(8)
                        if py_exc_matches(cur, stop) != 0:
                            py_clear_exception()
                    it_done = 1
                else:
                    py_list_append(out, el)
                    py_decref(el)
            if ptr_is_null(it_handle) == 0:
                it = pcc_gc_load_ptr(null(), it_slot)
                pcc_gc_scheduler_root_unregister_handle(it_handle)
            py_decref(it)
    m: int = py_list_len(out)
    if m > 1:
        # CPython's listsort over an index array (_sorted_merge_indices),
        # comparing the private work list's own elements, so an
        # inconsistent order (NaN) and ties come out as CPython orders them.
        order = malloc(m * 8)
        positions = malloc(m * 8)
        if ptr_is_null(order) == 0 and ptr_is_null(positions) == 0:
            oi: int = 0
            while oi < m:
                store_i64(order, oi * 8, oi)
                oi = oi + 1
            status: int = _sorted_merge_indices(out, 0, order, positions, m, 0)
            if status == 0:
                _sorted_permute_work_list(out, order, positions, m)
            free(positions)
            free(order)
            if status != 0:
                # A comparison raised: release the work list, propagate.
                _sorted_release_list(out)
                if ptr_is_null(x_handle) == 0:
                    pcc_gc_scheduler_root_unregister_handle(x_handle)
                return null()
            if ptr_is_null(x_handle) == 0:
                pcc_gc_scheduler_root_unregister_handle(x_handle)
            return out
        free(positions)
        free(order)
        # malloc-failure fallback: original insertion sort.
        insertion_failed: int = 0
        j: int = 1
        while j < m:
            cur = py_list_get(out, j)
            k: int = j
            # Use a `done` flag in the loop condition (NOT mutating
            # k=0) — earlier port mutated k=0 to "break" then
            # unconditionally wrote cur to out[k].
            done: int = 0
            while k > 0 and done == 0:
                prev = py_list_get(out, k - 1)
                before: int = _sort_before(cur, prev)
                if before <= 0:
                    py_decref(prev)
                    done = 1
                    if before < 0:
                        insertion_failed = 1
                else:
                    py_list_set(out, k, prev)
                    py_decref(prev)
                    k = k - 1
            py_list_set(out, k, cur)
            py_decref(cur)
            j = j + 1
            if insertion_failed != 0:
                j = m
        if insertion_failed != 0:
            py_decref(out)
            if ptr_is_null(x_handle) == 0:
                pcc_gc_scheduler_root_unregister_handle(x_handle)
            return null()
    if ptr_is_null(x_handle) == 0:
        pcc_gc_scheduler_root_unregister_handle(x_handle)
    return out


# ---- Membership -----------------------------------------------------

def _iterated_contains(container, item) -> int:
    """Membership without a ``__contains__`` (Language Reference 6.10.2):
    whether an item that ``iter(container)`` yields is ``item`` or equals it.
    The iterator is consumed up to that item, and an object that is not
    iterable raises TypeError. 0 with the exception set on failure."""
    iterator = py_obj_iter(container)
    if ptr_is_null(iterator) != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) != 0:  # TypeError
            py_clear_exception()
            py_raise_type_named_error(
                cstr("argument of type '"), container, cstr("' is not a container or iterable"))
        return 0
    found: int = 0
    done: int = 0
    while done == 0:
        element = py_obj_iter_next(iterator)
        if ptr_is_null(element) != 0:
            done = 1
            if py_err_occurred() != 0:
                if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) != 0:  # StopIteration
                    py_clear_exception()
        else:
            found = py_obj_eq(element, item)
            py_decref(element)
            if py_err_occurred() != 0:
                found = 0
                done = 1
            elif found != 0:
                done = 1
    py_decref(iterator)
    return found


@c_abi_export("py_obj_contains_borrowed")
def py_obj_contains_borrowed(container_slot, needle) -> int:
    """``needle in container`` for a stable borrowed parameter's slot.

    The needle is permanent image storage (a literal). A str container
    searched for a str runs no user code, gate or callback, so one borrowed
    load serves with no retain. Any other container keeps the retain the
    generic membership lowering places around py_obj_contains.
    """
    container = pcc_gc_load_borrowed_ptr(null(), container_slot)
    if (ptr_is_null(container) == 0 and is_tagged_int(container) == 0
            and is_tagged_int(needle) == 0
            and load_i32(container, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR
            and load_i32(needle, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR):
        return 1 if py_str_contains(container, needle) != 0 else 0
    held = pcc_gc_retain(container)
    result: int = py_obj_contains(held, needle)
    pcc_gc_release(held)
    return result


def _bytes_contains_item(container, item) -> int:
    """_Py_bytes_contains: a byte by its index value, or a run of bytes. 0
    with the error set for any other item."""
    tag: int = _type_of(item)
    if (tag != PY_TYPE_INT and tag != PY_TYPE_BOOL and tag != PY_TYPE_BYTES
            and tag != PY_TYPE_BYTEARRAY and tag != PY_TYPE_MEMORYVIEW):
        indexed: int = py_obj_has_index(item)
        if py_err_occurred() != 0:
            return 0
        if indexed != 0:
            number = py_obj_index(item)
            if ptr_is_null(number) != 0:
                return 0
            found: int = py_bytes_find(container, number)
            py_decref(number)
            return 1 if found >= 0 else 0
        if ptr_is_null(py_bytes_payload(item)) != 0:
            if py_err_occurred() == 0:
                py_raise_type_named_error(cstr("a bytes-like object is required, not '"), item, cstr("'"))
            return 0
    return 1 if py_bytes_find(container, item) >= 0 else 0


def _tuple_has_plain(container, item, count: int) -> int:
    """Whether a tuple has the str or small int ``item``: 1 or 0, and -1 when
    an item is there that only py_obj_eq can compare with it.

    The items of a tuple do not change, so none needs a reference of its own
    here. A str equals a str with the same bytes, a small int only itself, a
    float or a bool that has its value, and neither equals the other kind or
    None. pcc/proof/plain_contains.py: the answers of the ordinary scan."""
    small: int = is_tagged_int(item)
    if small == 0 and load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        return -1
    index: int = 0
    while index < count:
        other = load_ptr(container, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
        if ptr_eq(other, item) != 0:
            return 1
        if is_tagged_int(other) == 0:
            if ptr_is_null(other) != 0:
                return -1
            tag: int = load_i32(other, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            if tag == PY_TYPE_STR:
                if (small == 0 and load_i64(other, PYSTROBJECT_BYTE_LEN_OFFSET) == load_i64(item, PYSTROBJECT_BYTE_LEN_OFFSET)
                        and py_str_eq(other, item) != 0):
                    return 1
            elif tag != PY_TYPE_NONE:
                return -1
        index = index + 1
    return 0


@c_abi_export("py_obj_contains")
def py_obj_contains(container, item) -> int:
    if ptr_is_null(container) != 0:
        return 0
    tag: int = _type_of(container)
    if tag == PY_TYPE_LIST:                      # LIST
        if py_list_contains(container, item) != 0:
            return 1
        return 0
    if tag == PY_TYPE_TUPLE:                      # TUPLE — linear scan via py_obj_eq
        n: int = py_tuple_len(container)
        if ptr_is_null(item) == 0:
            plain: int = _tuple_has_plain(container, item, n)
            if plain >= 0:
                return plain
        i: int = 0
        while i < n:
            el = py_tuple_get(container, i)
            equal: int = py_obj_eq(el, item)
            py_decref(el)
            if py_err_occurred() != 0:
                return 0
            if equal != 0:
                return 1
            i = i + 1
        return 0
    if tag == PY_TYPE_DICT:                      # DICT
        if py_dict_contains(container, item) != 0:
            return 1
        return 0
    if tag == PY_TYPE_SET:                      # SET
        if py_set_contains(container, item) != 0:
            return 1
        return 0
    if tag == PY_TYPE_STR:                      # STR
        # A str subclass item is searched by its value; any other item
        # raises PyUnicode_Contains's TypeError (0 with the error set).
        return 1 if py_str_contains_item(container, item) > 0 else 0
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return _bytes_contains_item(container, item)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        # A C extension type answers through its sq_contains slot.  Its tags
        # lie above PY_TYPE_USER_CLASS_START, so this precedes the
        # __contains__ lookup, which still serves a type without the slot.
        cext_contains: int = pcc_capi_cext_object_contains(container, item)
        if cext_contains >= 0:
            return cext_contains
        if cext_contains == -1:
            return 0  # the slot's exception stays set
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START or tag == PY_TYPE_CLASS:
        view: int = py_dict_view_kind(container)
        if view >= 0:
            return py_dict_view_contains(container, view, item)
        if py_range_is(container) != 0:
            return 1 if py_range_contains(container, item) > 0 else 0
        # ``item in cls`` calls the metaclass's __contains__ (enum classes).
        selected = stack_alloc(8)
        store_i64(selected, 0, 0)
        answer: int = py_user_contains_dispatch(container, item, selected)
        if load_i64(selected, 0) != 0:
            if py_err_occurred() != 0 and py_obj_special_state(container, cstr("__contains__")) == 2:
                # ``__contains__ = None`` opts out, without the iteration below.
                py_clear_exception()
                py_raise_type_named_error(cstr("'"), container, cstr("' object is not a container"))
            return answer
        if py_err_occurred() != 0:
            return 0
    return _iterated_contains(container, item)


# ---- slice: compared and hashed as (start, stop, step) --------------------

py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)


def _slice_instance(o) -> int:
    """Whether ``o`` is a slice: an instance of the runtime's slice class.
    Compares the class pointer only; no slice exists before that class."""
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return 0
    cls = global_load_ptr("pcc_slice_cls")
    if ptr_is_null(cls) != 0:
        return 0
    return ptr_eq(pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET)), cls)


def _slice_pair(a, b) -> int:
    if _slice_instance(a) == 0:
        return 0
    return _slice_instance(b)


def _slice_key(s):
    """CPython compares and hashes a slice as the tuple (start, stop, step):
    that tuple as a NEW reference, or NULL with an exception."""
    key = py_tuple_new(3)
    if ptr_is_null(key) != 0:
        return null()
    index: int = 0
    while index < 3:
        name = cstr("start")
        if index == 1:
            name = cstr("stop")
        elif index == 2:
            name = cstr("step")
        value = py_obj_getattr(s, name)
        if ptr_is_null(value) != 0:
            py_decref(key)
            return null()
        py_tuple_set_item(key, index, value)
        py_decref(value)
        index = index + 1
    return key


def _slice_hash(s) -> int:
    """CPython's slice_hash: tuple_hash's xxHash lanes over start, stop and
    step, without the length term tuple_hash adds last."""
    key = _slice_key(s)
    if ptr_is_null(key) != 0:
        return -1
    h: int = 2870177450012600261
    index: int = 0
    while index < 3:
        item = py_tuple_get(key, index)
        lane: int = py_obj_hash(item)
        py_decref(item)
        if py_err_occurred() != 0:
            py_decref(key)
            return -1
        h = h + lane * -4417276706812531889
        h = logical_shift_left_i64(h, 31) | logical_shift_right_i64(h, 33)
        h = h * -7046029288634856825
        index = index + 1
    py_decref(key)
    if h == -1:
        return 1546275796
    return h


def _slice_richcompare(a, b, op: int):
    """``a <op> b`` for two slices: their bound tuples' comparison, a NEW
    reference or NULL with an exception."""
    key_a = _slice_key(a)
    if ptr_is_null(key_a) != 0:
        return null()
    key_b = _slice_key(b)
    if ptr_is_null(key_b) != 0:
        py_decref(key_a)
        return null()
    result = py_obj_richcompare(key_a, key_b, op)
    py_decref(key_a)
    py_decref(key_b)
    return result


def _slice_compare_bit(a, b, op: int) -> int:
    """The truth of ``a <op> b`` for two slices: 1/0, or 0 with an exception."""
    result = _slice_richcompare(a, b, op)
    if ptr_is_null(result) != 0:
        return 0
    truth: int = 0
    if ptr_eq(result, global_load_ptr("py_True")) != 0:
        truth = 1
    py_decref(result)
    return truth
