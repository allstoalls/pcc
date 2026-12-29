"""pcc-Python runtime ported from the removed C file py_str_accessors.c.

PyStrObject accessors and small string helpers. Most helpers are byte-level;
py_str_len and py_str_find preserve Python's codepoint-visible semantics.

PyStrObject layout (from py_internal.h):
    offset  0   PyObjectHeader   (16 bytes)
    offset 16   byte_len         (i64)
    offset 24   cp_len           (i64, -1 if not yet computed)
    offset 32   hash             (i64, -1 if not yet computed)
    offset 40   data[]           (UTF-8 bytes + NUL, flexible array)
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYBYTESOBJECT_BYTE_LEN_OFFSET,
    PYBYTESOBJECT_DATA_OFFSET,
    PYLISTOBJECT_ITEMS_OFFSET,
    PYLISTOBJECT_LENGTH_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_CP_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYSTROBJECT_HASH_OFFSET,
    PYSTROBJECT_SIZE,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
    PY_FLAG_GC_MALLOC_ALLOC,
    PY_FLAG_GC_PINNED,
    PY_FLAG_IMMORTAL,
    PY_FLAG_STR_APPENDED,
    PY_FLAG_STR_INSTANCE_VALUE,
    PY_FLAG_STR_INTERNED,
    PY_FLAG_STR_OFFSETS,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_DICT,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i64,
    cstr,
    define_global_i64,
    define_global_null_ptr_array,
    define_global_ptr_null,
    define_global_i32,
    define_global_i64_array,
    stack_alloc,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    memmove,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
    untag_int,
    wrapping_mul_i64,
)

py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_str_exact_copy = extern("py_str_exact_copy", (c_ptr,), c_ptr)
_codepoint_printable = extern("pcc_codepoint_printable", (c_int64,), c_int64)


@c_abi_export("py_str_check")
def py_str_check(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        return 1
    return 0 if ptr_is_null(py_str_payload(value)) != 0 else 1

py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_unicode_encode_error = extern("py_unicode_encode_error", (c_ptr, c_ptr, c_int64, c_int64, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
pcc_list_lock = extern("pcc_list_lock", (c_ptr,), c_void)
pcc_list_unlock = extern("pcc_list_unlock", (c_ptr,), c_void)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_loop_source = extern("py_list_loop_source", (c_ptr,), c_ptr)
py_list_items_source = extern("py_list_items_source", (c_ptr,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
pcc_list_append_new = extern("pcc_list_append_new", (c_ptr, c_ptr), c_void)
py_list_reverse = extern("py_list_reverse", (c_ptr,), c_void)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_call_method1 = extern("py_obj_call_method1", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_mem_alloc = extern("py_mem_alloc", (c_int64,), c_ptr)
py_mem_free = extern("py_mem_free", (c_ptr,), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_raise_argument_error = extern("py_raise_argument_error", (c_ptr, c_ptr), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_subscript = extern("py_obj_subscript", (c_ptr, c_ptr), c_ptr)
py_obj_getitem = extern("py_obj_getitem", (c_ptr, c_ptr), c_ptr)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_items = extern("py_dict_items", (c_ptr,), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_pointer_register = extern("pcc_gc_pointer_register", (c_ptr,), c_int64)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_root_take = extern("pcc_gc_store_root_take", (c_ptr, c_ptr), c_void)
malloc_usable_size = extern("malloc_usable_size", (c_ptr,), c_int64)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_obj_inplace_op = extern("py_obj_inplace_op", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_debug_bad_str_concat = extern(
    "pcc_debug_bad_str_concat",
    (c_ptr, c_ptr, c_int64, c_int64),
    c_void,
)


def _str_alloc(byte_len: int):
    # Local replica of py_str_alloc — alloc PyStrObject sized for
    # byte_len + NUL. PyStrObject = 40 bytes.
    if byte_len < 0:
        return null()
    if byte_len > 9223372036854775807 - 41:
        return null()
    s = pcc_gc_alloc(PYSTROBJECT_SIZE + byte_len + 1, PY_TYPE_STR, 0)
    if ptr_is_null(s) != 0:
        return null()
    store_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET, byte_len)  # byte_len
    store_i64(s, PYSTROBJECT_CP_LEN_OFFSET, -1)  # cp_len
    store_i64(s, PYSTROBJECT_HASH_OFFSET, -1)  # hash
    store_i8(s, PYSTROBJECT_DATA_OFFSET + byte_len, 0)  # NUL terminator
    return s


# str whitespace (str.isspace, str.strip(), str.split()) is every code point
# whose bidirectional type is WS, B or S or whose category is Zs: the ASCII
# controls 0x09-0x0D and 0x1C-0x1F, the space, U+0085, U+00A0, U+1680,
# U+2000-U+200A, U+2028, U+2029, U+202F, U+205F and U+3000. bytes use the
# ASCII six alone. The helpers below read UTF-8 and give the byte width of
# the whitespace code point at a position, or 0.
def _utf8_ws_width(data, i: int, n: int) -> int:
    """Width of the whitespace code point starting at byte ``i``."""
    c: int = load_i8(data, i) & 0xFF
    if c < 0x80:
        if c == 32 or (c >= 9 and c <= 13) or (c >= 28 and c <= 31):
            return 1
        return 0
    if c == 0xC2:
        if i + 1 < n:
            second: int = load_i8(data, i + 1) & 0xFF
            if second == 0x85 or second == 0xA0:
                return 2
        return 0
    if i + 2 >= n:
        return 0
    if c != 0xE1 and c != 0xE2 and c != 0xE3:
        return 0
    return _utf8_ws3(c, load_i8(data, i + 1) & 0xFF, load_i8(data, i + 2) & 0xFF)


def _utf8_ws3(first: int, second: int, third: int) -> int:
    # U+1680 E1 9A 80; U+2000-U+200A E2 80 80-8A; U+2028/9 E2 80 A8/A9;
    # U+202F E2 80 AF; U+205F E2 81 9F; U+3000 E3 80 80.
    if first == 0xE1:
        if second == 0x9A and third == 0x80:
            return 3
        return 0
    if first == 0xE3:
        if second == 0x80 and third == 0x80:
            return 3
        return 0
    if second == 0x80:
        if (third >= 0x80 and third <= 0x8A) or third == 0xA8 or third == 0xA9 or third == 0xAF:
            return 3
        return 0
    if second == 0x81 and third == 0x9F:
        return 3
    return 0


def _utf8_ws_width_before(data, end: int) -> int:
    """Width of the whitespace code point ending just before byte ``end``.
    UTF-8 continuation bytes never start a code point, so a match of a
    whole encoding is the code point there."""
    c: int = load_i8(data, end - 1) & 0xFF
    if c < 0x80:
        if c == 32 or (c >= 9 and c <= 13) or (c >= 28 and c <= 31):
            return 1
        return 0
    if end >= 2 and (load_i8(data, end - 2) & 0xFF) == 0xC2 and (c == 0x85 or c == 0xA0):
        return 2
    if end >= 3:
        first: int = load_i8(data, end - 3) & 0xFF
        if first == 0xE1 or first == 0xE2 or first == 0xE3:
            return _utf8_ws3(first, load_i8(data, end - 2) & 0xFF, c)
    return 0


def _utf8_non_ws_width(data, i: int, n: int) -> int:
    """Width of the code point at byte ``i`` when it is not whitespace."""
    c: int = load_i8(data, i) & 0xFF
    width: int = 1
    if c >= 0xF0:
        width = 4
    elif c >= 0xE0:
        width = 3
    elif c >= 0xC0:
        width = 2
    if i + width > n:
        width = n - i
    return width


def _utf8_char_width_before(data, end: int) -> int:
    """Width of the code point ending just before byte ``end``."""
    width: int = 1
    while width < 4 and width < end and (load_i8(data, end - width) & 0xC0) == 0x80:
        width = width + 1
    return width


# The platform C library's comparison and search, as CPython's own string
# equality and single-character search use them: a compiled byte loop paid
# a load, compare and branch per byte. memcmp returns a C int.
_memcmp = extern("memcmp", (c_ptr, c_ptr, c_int64), c_int32)


# A weak directory for exact, immutable strings. Each raw node stores the
# string, next node and hash. The one collector never moves these leaves.
# The last release must unlink under the same lock before freeing the bytes.
_INTERN_VALUE = 0
_INTERN_NEXT = 8
_INTERN_HASH = 16
_INTERN_BYTES = 24
define_global_null_ptr_array("pcc_interned_strings", 1024)
define_global_i64("pcc_interned_strings_lock", 0)
_intern_hash = extern("pcc_name_bytes_hash", (c_ptr, c_int64), c_int64)
_no_park_enter = extern("pcc_thread_no_park_enter", (), c_void)
_no_park_exit = extern("pcc_thread_no_park_exit", (), c_void)


def _intern_lock() -> None:
    _no_park_enter()
    lock = global_addr("pcc_interned_strings_lock")
    while atomic_cas_i64(lock, 0, 0, 1, "acquire", "relaxed") != 0:
        pass


def _intern_unlock() -> None:
    atomic_store_i64(global_addr("pcc_interned_strings_lock"), 0, 0, "release")
    _no_park_exit()


def _intern_take_live(value) -> int:
    # A terminal decref can precede the unlink. Never resurrect its owner.
    if load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL:
        return 1
    count: i64 = i64(atomic_load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, "acquire"))
    while count > 0:
        old: i64 = i64(atomic_cas_i64(
            value, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count + 1, "acquire", "relaxed",
        ))
        if old == count:
            return 1
        count = old
    return 0


@c_abi_export("py_str_intern")
def py_str_intern(value):
    """Return a NEW reference. Allocation failure leaves the input unchanged."""
    if ptr_is_null(value) or is_tagged_int(value) or load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        return null()
    if atomic_load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET, "acquire") & PY_FLAG_STR_INTERNED:
        py_incref(value)
        return value
    size: int = load_i64(value, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = ptr_add(value, PYSTROBJECT_DATA_OFFSET)
    key: int = _intern_hash(data, size)
    bucket = ptr_add(global_addr("pcc_interned_strings"), (key & 1023) * 8)
    spare = malloc(_INTERN_BYTES)
    _intern_lock()
    node = load_ptr(bucket, 0)
    while ptr_is_null(node) == 0:
        if load_i64(node, _INTERN_HASH) == key:
            prior = load_ptr(node, _INTERN_VALUE)
            if (load_i64(prior, PYSTROBJECT_BYTE_LEN_OFFSET) == size
                    and _memcmp(data, ptr_add(prior, PYSTROBJECT_DATA_OFFSET), size) == 0
                    and _intern_take_live(prior)):
                _intern_unlock()
                free(spare)
                return prior
        node = load_ptr(node, _INTERN_NEXT)
    if ptr_is_null(spare) == 0:
        store_ptr(spare, _INTERN_VALUE, value)
        store_ptr(spare, _INTERN_NEXT, load_ptr(bucket, 0))
        store_i64(spare, _INTERN_HASH, key)
        store_ptr(bucket, 0, spare)
        if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
            atomic_rmw_i32("or", value, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_STR_INTERNED, "release")
    _intern_unlock()
    py_incref(value)
    return value


@c_abi_export("py_str_forget_interned")
def py_str_forget_interned(value) -> None:
    size: int = load_i64(value, PYSTROBJECT_BYTE_LEN_OFFSET)
    key: int = _intern_hash(ptr_add(value, PYSTROBJECT_DATA_OFFSET), size)
    link = ptr_add(global_addr("pcc_interned_strings"), (key & 1023) * 8)
    _intern_lock()
    node = load_ptr(link, 0)
    while ptr_is_null(node) == 0:
        # A new equal string can already be present. Retire by identity.
        if ptr_eq(load_ptr(node, _INTERN_VALUE), value):
            store_ptr(link, 0, load_ptr(node, _INTERN_NEXT))
            break
        link = ptr_add(node, _INTERN_NEXT)
        node = load_ptr(link, 0)
    _intern_unlock()
    free(node)
_memchr = extern("memchr", (c_ptr, c_int32, c_int64), c_ptr)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_ascii_image_char = extern("pcc_ascii_image_char", (c_int64,), c_ptr)
pcc_ascii_image_text = extern("pcc_ascii_image_text", (c_ptr, c_int64), c_ptr)

_unicode_is_alpha = extern("_PyUnicode_IsAlpha", (c_int32,), c_int32)
_unicode_is_xid_start = extern("_PyUnicode_IsXidStart", (c_int32,), c_int32)
_unicode_is_xid_continue = extern("_PyUnicode_IsXidContinue", (c_int32,), c_int32)
_unicode_is_decimal = extern("_PyUnicode_IsDecimalDigit", (c_int32,), c_int32)
_unicode_to_decimal = extern("_PyUnicode_ToDecimalDigit", (c_int32,), c_int32)
_unicode_is_digit = extern("_PyUnicode_IsDigit", (c_int32,), c_int32)
_unicode_is_numeric = extern("_PyUnicode_IsNumeric", (c_int32,), c_int32)
_unicode_is_lower = extern("_PyUnicode_IsLowercase", (c_int32,), c_int32)
_unicode_is_upper = extern("_PyUnicode_IsUppercase", (c_int32,), c_int32)
_unicode_is_title = extern("_PyUnicode_IsTitlecase", (c_int32,), c_int32)
_unicode_is_case_ignorable = extern("pcc_unicode_is_case_ignorable", (c_int32,), c_int32)
_unicode_to_lower = extern("_PyUnicode_ToLowercase", (c_int32,), c_int32)


def _utf8_decode_non_ascii(data, i: int, n: int) -> int:
    # Decode a multibyte (generalized UTF-8, including lone surrogates) code
    # point starting at byte i (where b0 >= 0x80). Returns (cp << 3) | width
    # with width in {2, 3, 4}, or 0 if malformed/truncated.
    b0: int = load_i8(data, i) & 0xFF
    if (b0 & 224) == 192:
        if i + 1 >= n:
            return 0
        b1: int = load_i8(data, i + 1) & 0xFF
        return ((((b0 & 31) << 6) | (b1 & 63)) << 3) | 2
    if (b0 & 240) == 224:
        if i + 2 >= n:
            return 0
        b1_3: int = load_i8(data, i + 1) & 0xFF
        b2_3: int = load_i8(data, i + 2) & 0xFF
        return ((((b0 & 15) << 12) | ((b1_3 & 63) << 6) | (b2_3 & 63)) << 3) | 3
    if (b0 & 248) == 240:
        if i + 3 >= n:
            return 0
        b1_4: int = load_i8(data, i + 1) & 0xFF
        b2_4: int = load_i8(data, i + 2) & 0xFF
        b3_4: int = load_i8(data, i + 3) & 0xFF
        return (
            (
                ((b0 & 7) << 18)
                | ((b1_4 & 63) << 12)
                | ((b2_4 & 63) << 6)
                | (b3_4 & 63)
            )
            << 3
        ) | 4
    return 0


def _bytes_eq(a, b, n: int) -> int:
    # 1 if the n bytes at a and b are equal, 0 otherwise.
    if n <= 0:
        return 1
    if _memcmp(a, b, n) != 0:
        return 0
    return 1


@c_abi_export("pcc_ascii_run")
def pcc_ascii_run(data, count: int) -> int:
    """How many of the first ``count`` bytes come before one of 128 or more."""
    end: i64 = i64(count)
    at: i64 = 0
    while at + 32 <= end:
        first: i64 = i64(load_i64(data, at))
        second: i64 = i64(load_i64(data, at + 8))
        third: i64 = i64(load_i64(data, at + 16))
        fourth: i64 = i64(load_i64(data, at + 24))
        if ((first | second | third | fourth) & -9187201950435737472) != 0:
            break
        at = at + 32
    while at + 8 <= end:
        word: i64 = i64(load_i64(data, at))
        if (word & -9187201950435737472) != 0:
            break
        at = at + 8
    while at < end and (load_i8(data, at) & 0x80) == 0:
        at = at + 1
    return int(at)


def _utf8_codepoint_count(data, byte_len: int) -> int:
    """How many characters begin in these bytes."""
    end: i64 = i64(byte_len)
    count: i64 = 0
    at: i64 = 0
    while at + 32 <= end:
        first: i64 = i64(load_i64(data, at))
        second: i64 = i64(load_i64(data, at + 8))
        third: i64 = i64(load_i64(data, at + 16))
        fourth: i64 = i64(load_i64(data, at + 24))
        if ((first | second | third | fourth) & -9187201950435737472) == 0:
            # Only ASCII: pcc/proof/character_count.py.
            count = count + 32
        else:
            count = count + _utf8_word_starts(first) + _utf8_word_starts(second) + _utf8_word_starts(third) + _utf8_word_starts(fourth)
        at = at + 32
    while at + 8 <= end:
        count = count + _utf8_word_starts(i64(load_i64(data, at)))
        at = at + 8
    while at < end:
        if (load_i8(data, at) & 0xC0) != 0x80:
            count = count + 1
        at = at + 1
    return int(count)


def _utf8_word_starts(word: i64) -> i64:
    # A byte 10xxxxxx continues a character. The product adds the eight flags
    # up in its highest byte.
    more: i64 = (word >> 7) & ((word >> 6) ^ -1) & 72340172838076673
    total: i64 = i64(wrapping_mul_i64(more, 72340172838076673))
    return 8 - (total >> 56)


def _utf8_skip(data, start: int, byte_len: int, count: int) -> int:
    """The byte offset ``count`` characters after the one that begins at
    ``start``, or byte_len where the text ends first."""
    end: i64 = i64(byte_len)
    at: i64 = i64(start)
    left: i64 = i64(count)
    while at + 8 <= end:
        starts: i64 = _utf8_word_starts(i64(load_i64(data, at)))
        if starts > left:
            break
        left = left - starts
        at = at + 8
    while at < end:
        if (load_i8(data, at) & 0xC0) != 0x80:
            if left == 0:
                return int(at)
            left = left - 1
        at = at + 1
    return byte_len


@c_abi_export("pcc_byte_find")
def pcc_byte_find(hay, hay_len: int, need, need_len: int) -> int:
    return _byte_find(hay, hay_len, need, need_len)


@c_abi_export("pcc_byte_rfind")
def pcc_byte_rfind(hay, hay_len: int, need, need_len: int) -> int:
    return _byte_rfind(hay, hay_len, need, need_len)


def _byte_find(hay, hay_len: int, need, need_len: int) -> int:
    """The first offset of need in hay, or -1: memchr finds each candidate
    first byte, memcmp checks the rest."""
    if need_len == 0:
        return 0
    if need_len > hay_len:
        return -1
    last: int = hay_len - need_len
    first_need: int = load_i8(need, 0) & 0xFF
    i: int = 0
    while i <= last:
        found = _memchr(ptr_add(hay, i), first_need, last - i + 1)
        if ptr_is_null(found) != 0:
            return -1
        i = ptr_to_int(found) - ptr_to_int(hay)
        if need_len == 1 or _bytes_eq(ptr_add(found, 1), ptr_add(need, 1), need_len - 1) != 0:
            return i
        i = i + 1
    return -1


def _bytes_that_differ(word: i64, repeated: i64) -> i64:
    """The top bit of each byte in which ``word`` is not like ``repeated``.

    A byte of the difference is zero exactly where its low seven bits plus
    127 leave its top bit clear and that bit was clear before; no sum
    carries into the next byte.
    """
    differ: i64 = word ^ repeated
    return (((differ & 9187201950435737471) + 9187201950435737471) | differ) & -9187201950435737472


def _byte_before(data, byte: int, count: int) -> int:
    """The place of the last ``byte`` in the first ``count`` bytes, or -1."""
    repeated: i64 = i64(wrapping_mul_i64(byte, 72340172838076673))
    at: i64 = i64(count)
    while at >= 8:
        apart: i64 = _bytes_that_differ(i64(load_i64(data, at - 8)), repeated)
        if apart != -9187201950435737472:
            break
        at = at - 8
    while at > 0:
        at = at - 1
        if (load_i8(data, at) & 0xFF) == byte:
            return int(at)
    return -1


@c_abi_export("pcc_byte_count")
def pcc_byte_count(data, count: int, byte: int) -> int:
    """How often ``byte`` is among the first ``count`` bytes at ``data``."""
    repeated: i64 = i64(wrapping_mul_i64(byte, 72340172838076673))
    end: i64 = i64(count)
    total: i64 = 0
    at: i64 = 0
    while at + 8 <= end:
        # Each byte of ``sums`` counts the hits of one column of at most 255
        # words, so no column carries into the next one.
        sums: i64 = 0
        stop: i64 = at + 2040
        if stop > end - 7:
            stop = end - 7
        while at < stop:
            differ: i64 = _bytes_that_differ(i64(load_i64(data, at)), repeated)
            sums = sums + (((differ >> 7) & 72340172838076673) ^ 72340172838076673)
            at = at + 8
        pairs: i64 = (sums & 71777214294589695) + ((sums >> 8) & 71777214294589695)
        lanes: i64 = i64(wrapping_mul_i64(pairs, 281479271743489))
        total = total + ((lanes >> 48) & 65535)
    while at < end:
        if (load_i8(data, at) & 0xFF) == byte:
            total = total + 1
        at = at + 1
    return int(total)


@c_abi_export("pcc_hex_digits")
def pcc_hex_digits(target, data, count: int) -> None:
    """The two lowercase digits of each of ``count`` bytes."""
    end: i64 = i64(count)
    at: i64 = 0
    while at + 4 <= end:
        # A byte in each 16 bits, then its high half before its low half.
        spread: i64 = i64(load_i32(data, at))
        spread = spread & 4294967295
        spread = (spread | (spread << 16)) & 281470681808895
        spread = (spread | (spread << 8)) & 71777214294589695
        halves: i64 = ((spread >> 4) & 4222189076152335) | ((spread & 4222189076152335) << 8)
        # 48 to 57 for a digit, 39 more from ten on.
        letters: i64 = ((halves + 434041037028460038) >> 4) & 72340172838076673
        store_i64(target, at + at, halves + 3472328296227680304 + letters * 39)
        at = at + 4
    while at < end:
        byte: int = load_i8(data, at) & 0xFF
        high: int = byte >> 4
        low: int = byte & 15
        store_i8(target, at + at, 48 + high if high < 10 else 87 + high)
        store_i8(target, at + at + 1, 48 + low if low < 10 else 87 + low)
        at = at + 1


@c_abi_export("pcc_hex_run")
def pcc_hex_run(target, data, count: int) -> int:
    """Store the bytes of the hexadecimal digits at ``data``, eight digits at
    a time up to a group that has another character; how many were read."""
    end: i64 = i64(count)
    at: i64 = 0
    while at + 8 <= end:
        word: i64 = i64(load_i64(data, at))
        if (word & -9187201950435737472) != 0:
            break
        # The top bit of a byte from 48 to 57, and of one from 97 to 102 once
        # an upper case letter is a lower case one.
        digits: i64 = (word + 5787213827046133840) & ~(word + 5063812098665367110)
        lower: i64 = word | 2314885530818453536
        letters: i64 = (lower + 2242545357980376863) & ~(lower + 1808504320951916825) & -9187201950435737472
        if ((digits | letters) & -9187201950435737472) != -9187201950435737472:
            break
        halves: i64 = (word & 1085102592571150095) + ((letters >> 7) & 72340172838076673) * 9
        pairs: i64 = ((halves << 4) | (halves >> 8)) & 71777214294589695
        pairs = (pairs | (pairs >> 8)) & 281470681808895
        pairs = pairs | (pairs >> 16)
        store_i32(target, at >> 1, pairs & 4294967295)
        at = at + 8
    return int(at)


@c_abi_export("pcc_byte_occurrences")
def pcc_byte_occurrences(hay, hay_len: int, need, need_len: int) -> int:
    """How often ``need``, at least one byte, is in hay without overlapping."""
    if need_len == 1:
        return pcc_byte_count(hay, hay_len, load_i8(need, 0) & 0xFF)
    count: int = 0
    at: int = 0
    while True:
        found: int = _byte_find(ptr_add(hay, at), hay_len - at, need, need_len)
        if found < 0:
            return count
        count = count + 1
        at = at + found + need_len


def _byte_rfind(hay, hay_len: int, need, need_len: int) -> int:
    if need_len == 0:
        return hay_len
    if need_len > hay_len:
        return -1
    first_need: int = load_i8(need, 0) & 0xFF
    before: int = hay_len - need_len + 1
    while before > 0:
        before = _byte_before(hay, first_need, before)
        if before < 0:
            return -1
        if need_len == 1 or _bytes_eq(ptr_add(hay, before + 1), ptr_add(need, 1), need_len - 1) != 0:
            return before
    return -1


def _stringlike_data(o):
    if ptr_is_null(o) != 0:
        return null()
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_STR:
        return ptr_add(o, PYSTROBJECT_DATA_OFFSET)
    if tag == PY_TYPE_BYTEARRAY:
        return py_bytes_data_ptr(o)
    if tag == PY_TYPE_BYTES:
        return ptr_add(o, PYBYTESOBJECT_DATA_OFFSET)
    return null()


def _stringlike_len(o) -> int:
    if ptr_is_null(o) != 0:
        return 0
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_STR or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return load_i64(o, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    return 0


def _name_block_start(offsets, index: int) -> int:
    # scripts/generate_unicode_name_data.py packs little-endian 24-bit offsets.
    pos: int = index * 3
    return ((load_i8(offsets, pos) & 255)
            | ((load_i8(offsets, pos + 1) & 255) << 8)
            | ((load_i8(offsets, pos + 2) & 255) << 16))


def _name_code(data, pos: int, end: int) -> int:
    """One hexadecimal scalar. Leave sequences and malformed records to the caller."""
    point: int = 0
    first: int = pos
    while pos < end:
        digit: int = load_i8(data, pos) & 255
        if digit == 59:
            if pos > first and point <= 1114111:
                return point
            return -2
        if pos - first >= 6:
            return -2
        if digit >= 48 and digit <= 57:
            point = point * 16 + digit - 48
        elif digit >= 65 and digit <= 70:
            point = point * 16 + digit - 55
        else:
            return -2
        pos = pos + 1
    return -2


def _name_block_search(key, length: int, offsets, blocks: int, data, size: int) -> int:
    """Search sorted front-coded Unicode names without building intermediate bytes."""
    lo: int = 0
    hi: int = blocks
    while lo < hi:
        mid: int = (lo + hi) // 2
        start: int = _name_block_start(offsets, mid) + 1
        if start >= size:
            return -2
        head = ptr_add(data, start)
        separator = _memchr(head, 58, size - start)
        if ptr_is_null(separator):
            return -2
        width: int = ptr_to_int(separator) - ptr_to_int(head)
        order: int = _memcmp(head, key, width if width < length else length)
        if order < 0 or (order == 0 and width <= length):
            lo = mid + 1
        else:
            hi = mid
    if lo == 0:
        return -1
    pos: int = _name_block_start(offsets, lo - 1)
    if lo < blocks:
        limit: int = _name_block_start(offsets, lo)
        if limit > size or limit <= pos:
            return -2
        size = limit
    # Earlier names compare below key. If this name shares more than the
    # matched prefix, it inherits that mismatch. If it shares less, the
    # first differing byte has already passed the key in sorted order.
    matched: int = 0
    while pos < size:
        shared: int = (load_i8(data, pos) & 255) - 32
        if shared < 0:
            return -2
        if shared < matched:
            return -1
        pos = pos + 1
        if shared == matched:
            while pos < size:
                ch: int = load_i8(data, pos) & 255
                if ch == 58:
                    if matched == length:
                        return _name_code(data, pos + 1, size)
                    break
                if matched == length:
                    return -1
                wanted: int = load_i8(key, matched) & 255
                if ch > wanted:
                    return -1
                if ch < wanted:
                    break
                matched = matched + 1
                pos = pos + 1
        stop = _memchr(ptr_add(data, pos), 59, size - pos)
        if ptr_is_null(stop):
            return -2
        pos = ptr_to_int(stop) - ptr_to_int(data) + 1
    return -1


def _jamo_index(table, count: int, spelling: int) -> int:
    """Index of a four-byte, space-padded Jamo short name."""
    i: int = 0
    while i < count:
        if load_i32(table, i * 4) == spelling:
            return i
        i = i + 1
    return -1


def _hangul_syllable_code(data, length: int) -> int:
    """Invert the Unicode Standard section 3.12 syllable name algorithm."""
    prefix = cstr("HANGUL SYLLABLE ")
    i: int = 0
    while i < 16:
        letter: int = load_i8(data, i) & 255
        if 97 <= letter <= 122:
            letter = letter - 32
        if letter != load_i8(prefix, i):
            return -1
        i = i + 1
    # Leading and trailing consonants can be empty. Only the medial
    # component contains A, E, I, O, U, W or Y, so the split is unique.
    parts = stack_alloc(12)
    memset(parts, 32, 12)
    part: int = 0
    used: int = 0
    while i < length:
        letter = load_i8(data, i) & 223
        if letter < 65 or letter > 90:
            return -1
        if (letter == 65 or letter == 69 or letter == 73 or letter == 79
                or letter == 85 or letter == 87 or letter == 89):
            if part == 8:
                return -1
            if part == 0:
                part = 4
                used = 0
        elif part == 4:
            part = 8
            used = 0
        if used >= 3:
            return -1
        store_i8(parts, part + used, letter)
        used = used + 1
        i = i + 1
    # Both operands are read in native byte order. The blank leading
    # entry at index 11 is IEUNG, the blank trailing entry means no coda.
    leading = cstr("G   GG  N   D   DD  R   M   B   BB  S   SS      J   JJ  C   K   T   P   H   ")
    medial = cstr("A   AE  YA  YAE EO  E   YEO YE  O   WA  WAE OE  YO  U   WEO WE  WI  YU  EU  YI  I   ")
    trailing = cstr("    G   GG  GS  N   NJ  NH  D   L   LG  LM  LB  LS  LT  LP  LH  M   B   BS  S   SS  NG  J   C   K   T   P   H   ")
    l_index: int = _jamo_index(leading, 19, load_i32(parts, 0))
    v_index: int = _jamo_index(medial, 21, load_i32(parts, 4))
    t_index: int = _jamo_index(trailing, 28, load_i32(parts, 8))
    if l_index < 0 or v_index < 0 or t_index < 0:
        return -1
    return 0xAC00 + (l_index * 21 + v_index) * 28 + t_index


@c_abi_export("pcc_unicode_range_code")
def pcc_unicode_range_code(key, ranges) -> int:
    """Read an algorithmic Unicode name directly from exact str or bytes.

    The generated (prefix, first, last) tuples are sorted by code point.
    Parse the suffix first, then compare only the matching range's prefix.
    Return -1 for the ordinary decoder, including subclasses and aliases.
    """
    if ptr_is_null(key) or ptr_is_null(ranges) or _type_of(ranges) != PY_TYPE_TUPLE:
        return -1
    tag: int = _type_of(key)
    if tag != PY_TYPE_STR and tag != PY_TYPE_BYTES:
        return -1
    length: int = _stringlike_len(key)
    if length < 6 or length > 256:
        return -1
    data = _stringlike_data(key)
    if 17 <= length <= 23 and (load_i8(data, 0) & 223) == 72:
        return _hangul_syllable_code(data, length)
    start: int = length - 4
    while start >= length - 6 and start > 1 and load_i8(data, start - 1) != 45:
        start = start - 1
    if start <= 1 or start < length - 6 or load_i8(data, start) == 48:
        return -1
    point: int = 0
    i: int = start
    while i < length:
        digit: int = load_i8(data, i) & 255
        if 48 <= digit <= 57:
            point = point * 16 + digit - 48
        elif 65 <= digit <= 70:
            point = point * 16 + digit - 55
        elif 97 <= digit <= 102:
            point = point * 16 + digit - 87
        else:
            return -1
        i = i + 1
    count: int = load_i64(ranges, PYTUPLEOBJECT_LEN_OFFSET)
    index: int = 0
    while index < count:
        row = load_ptr(ranges, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
        if ptr_is_null(row) or _type_of(row) != PY_TYPE_TUPLE or load_i64(row, PYTUPLEOBJECT_LEN_OFFSET) != 3:
            return -1
        first = load_ptr(row, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE)
        last = load_ptr(row, PYTUPLEOBJECT_ITEMS_OFFSET + 2 * C_POINTER_SIZE)
        if not is_tagged_int(first) or not is_tagged_int(last) or point < untag_int(first):
            return -1
        if point <= untag_int(last):
            prefix = load_ptr(row, PYTUPLEOBJECT_ITEMS_OFFSET)
            if ptr_is_null(prefix) or _type_of(prefix) != PY_TYPE_STR or _stringlike_len(prefix) != start:
                return -1
            expected = _stringlike_data(prefix)
            i = 0
            while i < start:
                letter: int = load_i8(data, i) & 255
                if 97 <= letter <= 122:
                    letter = letter - 32
                if letter != load_i8(expected, i):
                    return -1
                i = i + 1
            return point
        index = index + 1
    return -1


@c_abi_export("pcc_unicode_range_lookup")
def pcc_unicode_range_lookup(key, ranges):
    """Return the character directly, or None for the ordinary name decoder."""
    point: int = pcc_unicode_range_code(key, ranges)
    if point >= 0:
        return py_chr_from_i64(point)
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


@c_abi_export("pcc_unicode_name_code")
def pcc_unicode_name_code(key, offsets, data) -> int:
    """Exact bytes only. -1 means absent, -2 asks for the general decoder."""
    if (ptr_is_null(key) or ptr_is_null(offsets) or ptr_is_null(data)
            or _type_of(key) != PY_TYPE_BYTES or _type_of(offsets) != PY_TYPE_BYTES
            or _type_of(data) != PY_TYPE_BYTES):
        return -2
    byte_count: int = _stringlike_len(offsets)
    if byte_count % 3 != 0:
        return -2
    return _name_block_search(
        _stringlike_data(key), _stringlike_len(key), _stringlike_data(offsets), byte_count // 3,
        _stringlike_data(data), _stringlike_len(data),
    )


def _byte_offset_to_cp_offset(s, byte_off: int) -> int:
    if byte_off <= 0:
        return 0
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if byte_off >= n:
        byte_off = n
    # All-ASCII fast path.  A codepoint count equal to the byte length means
    # every byte is its own codepoint, so the byte offset IS the codepoint
    # offset and no scan is needed.  The count itself is cached on the object
    # by _str_cp_len, so this is O(1) after the first call.
    #
    # Without it, every str.find()/index()/rfind() on a long string pays a scan
    # from the start just to convert the result -- making find O(n) beyond its
    # own search.  Measured: replacing a character loop with repeated find()
    # calls was 6.4x FASTER on CPython and 6.2x SLOWER under pcc1 (65 ms ->
    # 405 ms on a 286 KB module), because N finds became O(N^2).  IR text,
    # source text and symbol names are pure ASCII, so this path is the common
    # case for the compiler's own workload.
    cp_len: int = _str_cp_len(s)
    if cp_len == n:
        return byte_off
    if byte_off == n:
        return cp_len
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    if byte_off <= _OFFSETS_GROUP * 4 or n < _OFFSETS_MIN_BYTES:
        return _utf8_codepoint_count(data, byte_off)
    offsets = _str_offsets(s, n, cp_len)
    if ptr_is_null(offsets) != 0:
        return _utf8_codepoint_count(data, byte_off)
    group: int = 0
    last: int = (cp_len - 1) >> _OFFSETS_SHIFT
    while group < last:
        middle: int = (group + last + 1) >> 1
        if load_i32(offsets, 8 + middle * 4) <= byte_off:
            group = middle
        else:
            last = middle - 1
    start: int = load_i32(offsets, 8 + group * 4)
    return (group << _OFFSETS_SHIFT) + _utf8_codepoint_count(ptr_add(data, start), byte_off - start)


# A long str that is not ASCII records where every 32nd character begins, so
# s[i] and the conversions between byte and character positions do not count
# from the first byte each time. The first position that needs the record
# makes it, in one block: the character count, then a 32-bit byte offset for
# each group of 32 characters. Its negated address takes the place of the
# count in the CP_LEN field, and PY_FLAG_STR_OFFSETS has the deallocator free
# it. Once published it does not change: another thread may be reading it.
_OFFSETS_SHIFT = 5
_OFFSETS_GROUP = 32
_OFFSETS_MIN_BYTES = 256


def _str_known_cp_len(s) -> int:
    """The character count, or -1 while nobody has counted."""
    state: int = atomic_load_i64(s, PYSTROBJECT_CP_LEN_OFFSET, "acquire")
    if state >= -1:
        return state
    return load_i64(int_to_ptr(0 - state), 0)


def _str_cp_len(s) -> int:
    cp: int = load_i64(s, PYSTROBJECT_CP_LEN_OFFSET)
    if cp >= 0:
        return cp
    return _str_count_cp(s)


def _str_count_cp(s) -> int:
    cp: int = _str_known_cp_len(s)
    if cp >= 0:
        return cp
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    cp = _utf8_codepoint_count(ptr_add(s, PYSTROBJECT_DATA_OFFSET), byte_len)
    if byte_len < _OFFSETS_MIN_BYTES:
        store_i64(s, PYSTROBJECT_CP_LEN_OFFSET, cp)
    else:
        # Another thread may have counted and published offsets meanwhile.
        atomic_cas_i64(s, PYSTROBJECT_CP_LEN_OFFSET, -1, cp, "acq_rel", "acquire")
    return cp


def _str_offsets(s, byte_len: int, cp_len: int):
    """The offsets of a counted str, or null when there cannot be any."""
    state: int = atomic_load_i64(s, PYSTROBJECT_CP_LEN_OFFSET, "acquire")
    if state < -1:
        return int_to_ptr(0 - state)
    if byte_len > 2147483647:
        return null()
    groups: int = (cp_len + _OFFSETS_GROUP - 1) >> _OFFSETS_SHIFT
    offsets = malloc(8 + groups * 4)
    if ptr_is_null(offsets) != 0:
        return null()
    store_i64(offsets, 0, cp_len)
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    at: int = 0
    group: int = 0
    while group < groups:
        store_i32(offsets, 8 + group * 4, at)
        at = _utf8_skip(data, at, byte_len, _OFFSETS_GROUP)
        group = group + 1
    if (load_i32(s, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        atomic_rmw_i32("or", s, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_STR_OFFSETS, "release")
    observed: int = atomic_cas_i64(
        s, PYSTROBJECT_CP_LEN_OFFSET, cp_len, 0 - ptr_to_int(offsets), "acq_rel", "acquire"
    )
    if observed == cp_len:
        return offsets
    # Another thread was first.
    free(offsets)
    if observed < -1:
        return int_to_ptr(0 - observed)
    return null()


@c_abi_export("py_str_byte_offset")
def _utf8_byte_offset_for_codepoint(s, cp_idx: int) -> int:
    """Where character ``cp_idx`` begins; the byte length past the last one."""
    if cp_idx <= 0:
        return 0
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    cp_len: int = _str_cp_len(s)
    if cp_idx >= cp_len:
        return byte_len
    # Once the count has proved an ASCII-only string, codepoint offsets are
    # byte offsets. The parser/lexer index source text by position.
    if cp_len == byte_len:
        return cp_idx
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    left: int = cp_len - cp_idx
    if left <= _OFFSETS_GROUP:
        # s[-1], s[:-1] and a look at the end of a text being built.
        at: int = byte_len
        while left > 0:
            at = at - 1
            if (load_i8(data, at) & 0xC0) != 0x80:
                left = left - 1
        return at
    if cp_idx > _OFFSETS_GROUP and byte_len >= _OFFSETS_MIN_BYTES:
        offsets = _str_offsets(s, byte_len, cp_len)
        if ptr_is_null(offsets) == 0:
            start: int = load_i32(offsets, 8 + (cp_idx >> _OFFSETS_SHIFT) * 4)
            return _utf8_skip(data, start, byte_len, cp_idx & (_OFFSETS_GROUP - 1))
    return _utf8_skip(data, 0, byte_len, cp_idx)


def _utf8_codepoint_byte_len(s, byte_off: int) -> int:
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if byte_off < 0:
        return 0
    if byte_off >= byte_len:
        return 0
    b: int = load_i8(ptr_add(s, PYSTROBJECT_DATA_OFFSET), byte_off) & 0xFF
    if (b & 128) == 0:
        return 1
    if (b & 224) == 192:
        return 2
    if (b & 240) == 224:
        return 3
    if (b & 248) == 240:
        return 4
    return 1


def _clamp_slice_index(i: int, cp_len: int) -> int:
    if i < 0:
        i = i + cp_len
        if i < 0:
            i = 0
    elif i > cp_len:
        i = cp_len
    return i


def _normalise_index(i: int, cp_len: int) -> int:
    if i < 0:
        i = i + cp_len
    if i < 0 or i >= cp_len:
        return -1
    return i


def _is_none_or_null(obj) -> int:
    if ptr_is_null(obj) != 0:
        return 1
    if ptr_eq(obj, global_load_ptr("py_None")) != 0:
        return 1
    return 0


def _str_copy(s):
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    cp_len: int = _str_known_cp_len(s)
    out = _str_alloc(n)
    if ptr_is_null(out) == 0:
        memmove(ptr_add(out, PYSTROBJECT_DATA_OFFSET), ptr_add(s, PYSTROBJECT_DATA_OFFSET), n)
        store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, cp_len)
    return out


@c_abi_export("py_str_instance_value")
def py_str_instance_value(text):
    """NEW str with the characters of ``text`` for an instance of a str
    subclass to keep. A program never gets this object itself."""
    out = _str_copy(text)
    if ptr_is_null(out) == 0:
        store_i32(out, PYOBJECTHEADER_FLAGS_OFFSET,
                  load_i32(out, PYOBJECTHEADER_FLAGS_OFFSET) | PY_FLAG_STR_INSTANCE_VALUE)
    return out


@c_abi_export("py_str_unchanged")
def py_str_unchanged(s):
    """NEW result of an operation that changes nothing in ``s``: ``s`` itself,
    and a copy of the str that an instance of a subclass keeps (CPython's
    unicode_result_unchanged)."""
    if (load_i32(s, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_STR_INSTANCE_VALUE) != 0:
        return _str_copy(s)
    py_incref(s)
    return s


def _str_from_range(data, n: int):
    if n <= 1:
        shared = pcc_ascii_image_text(data, n)
        if ptr_is_null(shared) == 0:
            return shared
    out = _str_alloc(n)
    if ptr_is_null(out) != 0:
        return null()
    if n > 0:
        memmove(ptr_add(out, PYSTROBJECT_DATA_OFFSET), data, n)
    return out


def _type_of(obj) -> int:
    if is_tagged_int(obj) != 0:
        return PY_TYPE_INT
    return load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _int_or_default(obj, default_value: int) -> int:
    if ptr_is_null(obj) != 0:
        return default_value
    if ptr_eq(obj, global_load_ptr("py_None")) != 0:
        return default_value
    if _type_of(obj) == PY_TYPE_INT:
        return py_int_value_i64(obj)
    return default_value


@c_abi_export("py_str_byte_len")
def py_str_byte_len(s) -> int:
    if ptr_is_null(s) == 0 and _type_of(s) != PY_TYPE_STR:
        s = py_str_payload(s)
    if ptr_is_null(s) != 0:
        return 0
    return load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)


@c_abi_export("py_str_utf8")
def py_str_utf8(s):
    if ptr_is_null(s) != 0:
        return null()
    return ptr_add(s, PYSTROBJECT_DATA_OFFSET)


@c_abi_export("pcc_capi_str_utf8_pinned")
def pcc_capi_str_utf8_pinned(s):
    # The one collector never moves s, so its UTF-8 bytes stay put while the
    # caller holds a reference; nothing is pinned (item 2 (d)). A str
    # subclass instance (PyUnicode_DATA) gives the bytes of the str it holds.
    payload = py_str_payload(s)
    if ptr_is_null(payload) == 0:
        return py_str_utf8(payload)
    return py_str_utf8(s)


@c_abi_export("py_str_len")
def py_str_len(s) -> int:
    if ptr_is_null(s) != 0:
        return 0
    cp: int = load_i64(s, PYSTROBJECT_CP_LEN_OFFSET)
    if cp >= 0:
        return cp
    return _str_count_cp(s)


@c_abi_export("py_str_ord")
def py_str_ord(s) -> int:
    if ptr_is_null(s) != 0:
        return -1
    return _utf8_ord_at_byte(s, 0)


def _utf8_ord_at_byte(s, byte_off: int) -> int:
    # This byte decoder assembles at most 21 payload bits. Explicit machine
    # intermediates keep cold multibyte expressions from creating boxed
    # integer roots on the ASCII path. Its public int-shaped ABI, bounds,
    # truncation and continuation-byte masking remain unchanged.
    offset: i64 = i64(byte_off)
    byte_len: i64 = i64(load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET))
    if offset < 0:
        return -1
    if offset >= byte_len:
        return -1
    remaining: i64 = byte_len - offset
    data = ptr_add(ptr_add(s, PYSTROBJECT_DATA_OFFSET), offset)
    b0: i64 = i64(load_i8(data, 0))
    b0 = b0 & 255
    if b0 < 128:
        return int(b0)
    if (b0 & 224) == 192:
        if remaining < 2:
            return -1
        b1_two: i64 = i64(load_i8(data, 1))
        return int(((b0 & 31) << 6) | (b1_two & 63))
    if (b0 & 240) == 224:
        if remaining < 3:
            return -1
        b1_three: i64 = i64(load_i8(data, 1))
        b2_three: i64 = i64(load_i8(data, 2))
        return int(((b0 & 15) << 12) | ((b1_three & 63) << 6) | (b2_three & 63))
    if (b0 & 248) == 240:
        if remaining < 4:
            return -1
        b1_four: i64 = i64(load_i8(data, 1))
        b2_four: i64 = i64(load_i8(data, 2))
        b3_four: i64 = i64(load_i8(data, 3))
        return int(
            ((b0 & 7) << 18)
            | ((b1_four & 63) << 12)
            | ((b2_four & 63) << 6)
            | (b3_four & 63)
        )
    return -1


@c_abi_export("py_str_ord_at_i64")
def py_str_ord_at_i64(s, idx: int) -> int:
    if ptr_is_null(s) != 0:
        return -1
    cp_len: int = _str_cp_len(s)
    real: int = _normalise_index(idx, cp_len)
    if real < 0:
        return -1
    if load_i64(s, PYSTROBJECT_CP_LEN_OFFSET) == load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET):
        return load_i8(ptr_add(s, PYSTROBJECT_DATA_OFFSET), real) & 255
    bo: int = _utf8_byte_offset_for_codepoint(s, real)
    return _utf8_ord_at_byte(s, bo)


@c_abi_export("py_str_byte_at_i64")
def py_str_byte_at_i64(s, idx: int) -> int:
    if ptr_is_null(s) != 0:
        return -1
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if idx < 0:
        return -1
    if idx >= byte_len:
        return -1
    return load_i8(ptr_add(s, PYSTROBJECT_DATA_OFFSET), idx) & 255


def _encode_name_equal(obj, expected: c_ptr, size: int) -> int:
    if load_i64(obj, PYSTROBJECT_BYTE_LEN_OFFSET) != size:
        return 0
    data = ptr_add(obj, PYSTROBJECT_DATA_OFFSET)
    index: int = 0
    while index < size:
        if (load_i8(data, index) & 255) != (load_i8(expected, index) & 255):
            return 0
        index = index + 1
    return 1


def _encode_codec_equal(obj, expected: c_ptr, size: int) -> int:
    # codecs.normalize_encoding: lowercase ASCII, collapse punctuation to an
    # underscore and drop leading/trailing separators. Dots are significant.
    data = ptr_add(obj, PYSTROBJECT_DATA_OFFSET)
    length: int = load_i64(obj, PYSTROBJECT_BYTE_LEN_OFFSET)
    index: int = 0
    output: int = 0
    separator: int = 0
    dotted_alias: int = 0
    while index < length:
        char: int = load_i8(data, index) & 255
        if char >= 65 and char <= 90:
            char = char + 32
        if (char >= 97 and char <= 122) or (char >= 48 and char <= 57) or char == 46:
            if separator != 0 and output != 0:
                if output >= size or load_i8(expected, output) != 95:
                    return 0
                output = output + 1
            separator = 0
            if char == 46 and output < size and load_i8(expected, output) == 95:
                char = 95
                dotted_alias = 1
            if output >= size or (load_i8(expected, output) & 255) != char:
                return 0
            output = output + 1
        else:
            separator = 1
        index = index + 1
    if output == size:
        if dotted_alias != 0:
            return _codec_name_listed(_codec_dotted_aliases(), expected, size)
        return 1
    return 0


# BEGIN GENERATED CODEC NAMES (scripts/gen_codec_names.py)
# CPython 3.15.3: 493 text codec names, 18 binary transforms.
def _codec_text_names():
    return cstr(" 037 1026 1125 1140 1250 1251 1252 1253 1254 1255 1256 1257 1258 273 424 437 500 646 775 850 852 855 857 858 860 861 862 863 864 865 866 869 874 8859 932 936 949 950 ansi_x3.4_1968 ansi_x3.4_1986 ansi_x3_4_1968 arabic ascii asmo_708 big5 big5_hkscs big5_tw big5hkscs ccsid00858 ccsid01140 charmap chinese cp00858 cp01140 cp037 cp1006 cp1026 cp1051 cp1125 cp1140 cp1250 cp1251 cp1252 cp1253 cp1254 cp1255 cp1256 cp1257 cp1258 cp1361 cp154 cp273 cp367 cp424 cp437 cp500 cp65001 cp720 cp737 cp775 cp819 cp850 cp852 cp855 cp856 cp857 cp858 cp860 cp861 cp862 cp863 cp864 cp865 cp866 cp866u cp869 cp874 cp875 cp932 cp936 cp949 cp950 cp_gr cp_is csascii csbig5 csbig5hkscs cseuckr cseucpkdfmtjapanese csgb18030 csgb2312 csgbk cshproman8 csibm00858 csibm01140 csibm037 csibm1026 csibm273 csibm424 csibm500 csibm855 csibm857 csibm858 csibm860 csibm861 csibm863 csibm864 csibm865 csibm866 csibm869 csiso2022jp csiso2022jp2 csiso2022kr csiso58gb231280 csiso885913 csiso885914 csiso885915 csiso885916 csiso88598e csiso88598i csisolatin1 csisolatin2 csisolatin3 csisolatin4 csisolatin5 csisolatin6 csisolatinarabic csisolatincyrillic csisolatingreek csisolatinhebrew cskoi8r cskoi8u csksc56011987 cskz1048 csmacintosh cspc775baltic cspc850multilingual cspc862latinhebrew cspc8codepage437 cspcp852 csptcp154 csshiftjis cstis620 csunicode11utf7 csutf16 csutf16be csutf16le csutf32 csutf32be csutf32le csutf7 csutf8 cswindows1250 cswindows1251 cswindows1252 cswindows1253 cswindows1254 cswindows1255 cswindows1256 cswindows1257 cswindows1258 cswindows31j cswindows874 cyrillic cyrillic_asian ebcdic_cp_be ebcdic_cp_ca ebcdic_cp_ch ebcdic_cp_he ebcdic_cp_nl ebcdic_cp_us ebcdic_cp_wt ebcdic_us_37_euro ecma_114 ecma_118 elot_928 euc_cn euc_jis2004 euc_jis_2004 euc_jisx0213 euc_jp euc_kr euccn eucgb2312_cn eucjis2004 eucjisx0213 eucjp euckr gb18030 gb18030_2000 gb2312 gb2312_1980 gb2312_80 gb_2312_80 gbk greek greek8 hebrew hkscs hp_roman8 hz hz_gb hz_gb_2312 hzgb ibm00858 ibm01140 ibm037 ibm039 ibm1026 ibm1051 ibm1125 ibm1140 ibm273 ibm367 ibm424 ibm437 ibm500 ibm775 ibm819 ibm850 ibm852 ibm855 ibm857 ibm858 ibm860 ibm861 ibm862 ibm863 ibm864 ibm865 ibm866 ibm869 idna iso2022_jp iso2022_jp_1 iso2022_jp_2 iso2022_jp_2004 iso2022_jp_3 iso2022_jp_ext iso2022_kr iso2022jp iso2022jp_1 iso2022jp_2 iso2022jp_2004 iso2022jp_3 iso2022jp_ext iso2022kr iso646_us iso8859 iso8859_1 iso8859_10 iso8859_11 iso8859_13 iso8859_14 iso8859_15 iso8859_16 iso8859_2 iso8859_3 iso8859_4 iso8859_5 iso8859_6 iso8859_7 iso8859_8 iso8859_9 iso_2022_jp iso_2022_jp_1 iso_2022_jp_2 iso_2022_jp_2004 iso_2022_jp_3 iso_2022_jp_ext iso_2022_kr iso_646.irv_1991 iso_8859_1 iso_8859_10 iso_8859_10_1992 iso_8859_11 iso_8859_11_2001 iso_8859_13 iso_8859_14 iso_8859_14_1998 iso_8859_15 iso_8859_16 iso_8859_16_2001 iso_8859_1_1987 iso_8859_2 iso_8859_2_1987 iso_8859_3 iso_8859_3_1988 iso_8859_4 iso_8859_4_1988 iso_8859_5 iso_8859_5_1988 iso_8859_6 iso_8859_6_1987 iso_8859_7 iso_8859_7_1987 iso_8859_8 iso_8859_8_1988 iso_8859_8_e iso_8859_8_i iso_8859_9 iso_8859_9_1989 iso_celtic iso_ir_100 iso_ir_101 iso_ir_109 iso_ir_110 iso_ir_126 iso_ir_127 iso_ir_138 iso_ir_144 iso_ir_148 iso_ir_149 iso_ir_157 iso_ir_166 iso_ir_199 iso_ir_226 iso_ir_58 iso_ir_6 jisx0213 johab koi8_r koi8_t koi8_u korean ks_c_5601 ks_c_5601_1987 ks_c_5601_1989 ks_x_1001 ksc5601 ksc_5601 ksx1001 kz1048 kz_1048 l1 l10 l2 l3 l4 l5 l6 l7 l8 l9 latin latin1 latin10 latin2 latin3 latin4 latin5 latin6 latin7 latin8 latin9 latin_1 latin_10 latin_2 latin_3 latin_4 latin_5 latin_6 latin_7 latin_8 latin_9 mac mac_arabic mac_centeuro mac_croatian mac_cyrillic mac_farsi mac_greek mac_iceland mac_latin2 mac_roman mac_romanian mac_turkish maccentraleurope maccyrillic macgreek maciceland macintosh maclatin2 macroman macturkish ms1361 ms874 ms932 ms936 ms949 ms950 ms_kanji mskanji palmos pc_multilingual_850_euro pt154 ptcp154 punycode r8 raw_unicode_escape rk1048 roman8 ruscii s_jis s_jis_2004 s_jisx0213 shift_jis shift_jis_2004 shift_jisx0213 shiftjis shiftjis2004 shiftjisx0213 sjis sjis_2004 sjisx0213 strk1048_2002 thai tis620 tis_620 tis_620_0 tis_620_2529_0 tis_620_2529_1 u16 u32 u7 u8 u_jis uhc ujis undefined unicode_1_1_utf_7 unicode_escape unicodebigunmarked unicodelittleunmarked us us_ascii utf utf16 utf32 utf7 utf8 utf8_sig utf8_ucs2 utf8_ucs4 utf_16 utf_16_be utf_16_le utf_16be utf_16le utf_32 utf_32_be utf_32_le utf_32be utf_32le utf_7 utf_8 utf_8_sig windows_1250 windows_1251 windows_1252 windows_1253 windows_1254 windows_1255 windows_1256 windows_1257 windows_1258 windows_31j windows_874 windows_936 x_mac_japanese x_mac_korean x_mac_simp_chinese x_mac_trad_chinese ")


def _codec_binary_names():
    return cstr(" base64 base64_codec base_64 bz2 bz2_codec hex hex_codec quopri quopri_codec quoted_printable quotedprintable rot13 rot_13 uu uu_codec zip zlib zlib_codec ")


def _codec_dotted_aliases():
    return cstr(" ansi_x3_4_1968 asmo_708 base_64 big5_hkscs big5_tw cp_gr cp_is cyrillic_asian ebcdic_cp_be ebcdic_cp_ca ebcdic_cp_ch ebcdic_cp_he ebcdic_cp_nl ebcdic_cp_us ebcdic_cp_wt ebcdic_us_37_euro ecma_114 ecma_118 elot_928 euc_cn euc_jis2004 eucgb2312_cn gb18030_2000 gb2312_1980 gb2312_80 gb_2312_80 hz_gb hz_gb_2312 iso2022jp_1 iso2022jp_2 iso2022jp_2004 iso2022jp_3 iso2022jp_ext iso646_us iso8859_1 iso_2022_jp iso_2022_jp_1 iso_2022_jp_2 iso_2022_jp_2004 iso_2022_jp_3 iso_2022_jp_ext iso_2022_kr iso_8859_1 iso_8859_10 iso_8859_10_1992 iso_8859_11 iso_8859_11_2001 iso_8859_13 iso_8859_14 iso_8859_14_1998 iso_8859_15 iso_8859_16 iso_8859_16_2001 iso_8859_1_1987 iso_8859_2 iso_8859_2_1987 iso_8859_3 iso_8859_3_1988 iso_8859_4 iso_8859_4_1988 iso_8859_5 iso_8859_5_1988 iso_8859_6 iso_8859_6_1987 iso_8859_7 iso_8859_7_1987 iso_8859_8 iso_8859_8_1988 iso_8859_8_e iso_8859_8_i iso_8859_9 iso_8859_9_1989 iso_celtic iso_ir_100 iso_ir_101 iso_ir_109 iso_ir_110 iso_ir_126 iso_ir_127 iso_ir_138 iso_ir_144 iso_ir_148 iso_ir_149 iso_ir_157 iso_ir_166 iso_ir_199 iso_ir_226 iso_ir_58 iso_ir_6 ks_c_5601 ks_c_5601_1987 ks_c_5601_1989 ks_x_1001 ksc_5601 kz_1048 latin_10 latin_2 latin_3 latin_4 latin_5 latin_6 latin_7 latin_8 latin_9 mac_centeuro ms_kanji pc_multilingual_850_euro quoted_printable s_jis s_jis_2004 s_jisx0213 sjis_2004 strk1048_2002 tis_620_0 tis_620_2529_0 tis_620_2529_1 u_jis unicode_1_1_utf_7 us_ascii utf8_sig utf8_ucs2 utf8_ucs4 utf_16be utf_16le utf_32be utf_32le windows_1250 windows_1251 windows_1252 windows_1253 windows_1254 windows_1255 windows_1256 windows_1257 windows_1258 windows_31j windows_874 windows_936 x_mac_japanese x_mac_korean x_mac_simp_chinese x_mac_trad_chinese ")
# END GENERATED CODEC NAMES


def _codec_normalize(obj, buffer, capacity: int) -> int:
    """codecs.normalize_encoding of a lowercased name into ``buffer``: its
    length, or -1 when it does not fit (no CPython codec name is that long)."""
    data = ptr_add(obj, PYSTROBJECT_DATA_OFFSET)
    length: int = load_i64(obj, PYSTROBJECT_BYTE_LEN_OFFSET)
    index: int = 0
    output: int = 0
    separator: int = 0
    while index < length:
        char: int = load_i8(data, index) & 255
        if char >= 65 and char <= 90:
            char = char + 32
        if (char >= 97 and char <= 122) or (char >= 48 and char <= 57) or char == 46:
            if separator != 0 and output != 0:
                if output >= capacity:
                    return -1
                store_i8(buffer, output, 95)
                output = output + 1
            separator = 0
            if output >= capacity:
                return -1
            store_i8(buffer, output, char)
            output = output + 1
        else:
            separator = 1
        index = index + 1
    return output


def _codec_name_listed(table, name, length: int) -> int:
    """Whether ``name`` (``length`` bytes) is a word of a space-separated
    table that starts and ends with a space."""
    index: int = 0
    while load_i8(table, index) != 0:
        if load_i8(table, index) == 32:
            offset: int = 0
            matched: int = 1
            while offset < length and matched != 0:
                if load_i8(table, index + 1 + offset) != load_i8(name, offset):
                    matched = 0
                offset = offset + 1
            if matched != 0 and load_i8(table, index + 1 + length) == 32:
                return 1
        index = index + 1
    return 0


def _codec_kind(name, length: int) -> int:
    """0 unknown to CPython, 1 a text codec, 2 a binary transform; as
    encodings.search_function, also with dots read as underscores."""
    if length <= 0:
        return 0
    if _codec_name_listed(_codec_binary_names(), name, length) != 0:
        return 2
    if _codec_name_listed(_codec_text_names(), name, length) != 0:
        return 1
    index: int = 0
    dotted: int = 0
    while index < length:
        if load_i8(name, index) == 46:
            store_i8(name, index, 95)
            dotted = 1
        index = index + 1
    if dotted == 0 or _codec_name_listed(_codec_dotted_aliases(), name, length) == 0:
        return 0
    if _codec_name_listed(_codec_binary_names(), name, length) != 0:
        return 2
    if _codec_name_listed(_codec_text_names(), name, length) != 0:
        return 1
    return 0


def _codec_lookup_error(encoding, direction: int) -> None:
    """The error for a codec name without a native codec, as CPython's
    codec lookup reports it: LookupError "unknown encoding: X" for a name
    that is no codec, LookupError "'X' is not a text encoding" for a binary
    transform (``direction`` 1 encode, 2 decode adds the codecs function to
    use; 0, open(), adds nothing) and NotImplementedError for a CPython text
    codec the native runtime does not implement."""
    normalized = stack_alloc(72)
    kind: int = _codec_kind(normalized, _codec_normalize(encoding, normalized, 64))
    message = stack_alloc(320)
    at: int = 0
    prefix = cstr("unknown encoding: ")
    if kind == 1:
        prefix = cstr("native text codec '")
    elif kind == 2:
        prefix = cstr("'")
    while load_i8(prefix, at) != 0:
        store_i8(message, at, load_i8(prefix, at))
        at = at + 1
    data = ptr_add(encoding, PYSTROBJECT_DATA_OFFSET)
    length: int = load_i64(encoding, PYSTROBJECT_BYTE_LEN_OFFSET)
    if length > 200:
        length = 200
    index: int = 0
    while index < length:
        store_i8(message, at, load_i8(data, index))
        at = at + 1
        index = index + 1
    suffix = cstr("")
    if kind == 1:
        suffix = cstr("' is not implemented")
    elif kind == 2:
        if direction == 1:
            suffix = cstr("' is not a text encoding; use codecs.encode() to handle arbitrary codecs")
        elif direction == 2:
            suffix = cstr("' is not a text encoding; use codecs.decode() to handle arbitrary codecs")
        else:
            suffix = cstr("' is not a text encoding")
    index = 0
    while load_i8(suffix, index) != 0:
        store_i8(message, at, load_i8(suffix, index))
        at = at + 1
        index = index + 1
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(11 if kind == 1 else 13, message))


def _codec_common_spelling(encoding) -> int:
    """The codec id of an exact common spelling, or -1.

    Normalization compares a name against every candidate spelling in turn,
    about twenty before Latin-1 matches, on each encode and decode. These
    spellings normalize to utf_8, ascii and latin_1/iso8859_1 themselves,
    so their bytes decide the codec at once; any other spelling, case or
    punctuation keeps the normalizing comparison below.
    """
    length: int = load_i64(encoding, PYSTROBJECT_BYTE_LEN_OFFSET)
    if length == 5:
        if _encode_name_equal(encoding, cstr("utf-8"), 5) != 0:
            return 0
        if _encode_name_equal(encoding, cstr("ascii"), 5) != 0:
            return 1
    elif length == 4:
        if _encode_name_equal(encoding, cstr("utf8"), 4) != 0:
            return 0
    elif length == 7:
        if _encode_name_equal(encoding, cstr("latin-1"), 7) != 0:
            return 2
    elif length == 6:
        if _encode_name_equal(encoding, cstr("latin1"), 6) != 0:
            return 2
    elif length == 10:
        if _encode_name_equal(encoding, cstr("iso-8859-1"), 10) != 0:
            return 2
    return -1


def _encode_codec_id(encoding) -> int:
    if ptr_is_null(encoding):
        return 0
    common: int = _codec_common_spelling(encoding)
    if common >= 0:
        return common
    if (_encode_codec_equal(encoding, cstr("utf_8"), 5)
        or _encode_codec_equal(encoding, cstr("utf8"), 4)
        or _encode_codec_equal(encoding, cstr("csutf8"), 6)
        or _encode_codec_equal(encoding, cstr("utf8_ucs2"), 9)
        or _encode_codec_equal(encoding, cstr("utf8_ucs4"), 9)
        or _encode_codec_equal(encoding, cstr("utf"), 3)
        or _encode_codec_equal(encoding, cstr("u8"), 2)
        or _encode_codec_equal(encoding, cstr("cp65001"), 7)):
        return 0
    if (_encode_codec_equal(encoding, cstr("ascii"), 5)
        or _encode_codec_equal(encoding, cstr("us_ascii"), 8)
        or _encode_codec_equal(encoding, cstr("646"), 3)
        or _encode_codec_equal(encoding, cstr("ansi_x3_4_1968"), 14)
        or _encode_codec_equal(encoding, cstr("csascii"), 7)
        or _encode_codec_equal(encoding, cstr("iso_ir_6"), 8)
        or _encode_codec_equal(encoding, cstr("us"), 2)
        or _encode_codec_equal(encoding, cstr("ansi_x3.4_1968"), 14)
        or _encode_codec_equal(encoding, cstr("ansi_x3.4_1986"), 14)
        or _encode_codec_equal(encoding, cstr("cp367"), 5)
        or _encode_codec_equal(encoding, cstr("ibm367"), 6)
        or _encode_codec_equal(encoding, cstr("iso646_us"), 9)
        or _encode_codec_equal(encoding, cstr("iso_646.irv_1991"), 16)):
        return 1
    if (_encode_codec_equal(encoding, cstr("latin_1"), 7)
        or _encode_codec_equal(encoding, cstr("latin1"), 6)
        or _encode_codec_equal(encoding, cstr("8859"), 4)
        or _encode_codec_equal(encoding, cstr("iso8859"), 7)
        or _encode_codec_equal(encoding, cstr("latin"), 5)
        or _encode_codec_equal(encoding, cstr("l1"), 2)
        or _encode_codec_equal(encoding, cstr("iso8859_1"), 9)
        or _encode_codec_equal(encoding, cstr("iso_8859_1"), 10)
        or _encode_codec_equal(encoding, cstr("iso_8859_1_1987"), 15)
        or _encode_codec_equal(encoding, cstr("iso_ir_100"), 10)
        or _encode_codec_equal(encoding, cstr("cp819"), 5)
        or _encode_codec_equal(encoding, cstr("ibm819"), 6)
        or _encode_codec_equal(encoding, cstr("csisolatin1"), 11)):
        return 2
    if (_encode_codec_equal(encoding, cstr("utf_16_le"), 9)
        or _encode_codec_equal(encoding, cstr("utf_16le"), 8)
        or _encode_codec_equal(encoding, cstr("csutf16le"), 9)
        or _encode_codec_equal(encoding, cstr("unicodelittleunmarked"), 21)):
        return 3
    if (_encode_codec_equal(encoding, cstr("utf_16_be"), 9)
        or _encode_codec_equal(encoding, cstr("utf_16be"), 8)
        or _encode_codec_equal(encoding, cstr("csutf16be"), 9)
        or _encode_codec_equal(encoding, cstr("unicodebigunmarked"), 18)):
        return 4
    if (_encode_codec_equal(encoding, cstr("utf_8_sig"), 9)
        or _encode_codec_equal(encoding, cstr("utf8_sig"), 8)):
        # UTF-8 behind a signature, the bytes EF BB BF.
        return 5
    return -1


def _encode_error_id(errors) -> int:
    if ptr_is_null(errors):
        return 0
    if _encode_name_equal(errors, cstr("strict"), 6):
        return 0
    if _encode_name_equal(errors, cstr("ignore"), 6):
        return 1
    if _encode_name_equal(errors, cstr("replace"), 7):
        return 2
    if _encode_name_equal(errors, cstr("surrogateescape"), 15):
        return 3
    if _encode_name_equal(errors, cstr("surrogatepass"), 13):
        return 4
    if _encode_name_equal(errors, cstr("backslashreplace"), 16):
        return 5
    if _encode_name_equal(errors, cstr("xmlcharrefreplace"), 17):
        return 6
    if _encode_name_equal(errors, cstr("namereplace"), 11):
        return 7
    return -1



@c_abi_export("py_text_codec_id")
def py_text_codec_id(encoding) -> int:
    if _encode_validate_name(encoding) == 0:
        return -1
    codec: int = _encode_codec_id(encoding)
    if codec < 0:
        _codec_lookup_error(encoding, 0)
    elif codec == 3 or codec == 4:
        # TextIO has a separate packed codec/state/seek contract. Do not
        # accidentally interpret a new bytes codec as its single-byte profile.
        py_raise_owned(py_exc_new(11, cstr("native UTF-16 text-file state is not implemented")))
        return -1
    return codec


@c_abi_export("py_text_decode_codec_id")
def py_text_decode_codec_id(encoding) -> int:
    """py_text_codec_id for a decode: a binary transform names
    codecs.decode() in its LookupError, as bytes.decode() reports it."""
    if _encode_validate_named(encoding, cstr("decode() argument 'encoding' must be str, not ")) == 0:
        return -1
    codec: int = _encode_codec_id(encoding)
    if codec < 0:
        _codec_lookup_error(encoding, 2)
    return codec


@c_abi_export("py_text_error_id")
def py_text_error_id(errors) -> int:
    if _encode_validate_name(errors) == 0:
        return -1
    # Like CPython, an unknown handler is an error only when first needed.
    return _encode_error_id(errors)


@c_abi_export("py_text_decode_error_id")
def py_text_decode_error_id(errors) -> int:
    """py_text_error_id for bytes.decode(), with its argument's TypeError."""
    if _encode_validate_named(errors, cstr("decode() argument 'errors' must be str, not ")) == 0:
        return -1
    return _encode_error_id(errors)

def _encode_width(cp: int) -> int:
    if cp < 128:
        return 1
    if cp < 2048:
        return 2
    if cp < 65536:
        return 3
    return 4


def _encode_invalid(cp: int, codec: int) -> int:
    if codec == 0 or codec == 3 or codec == 4:
        if cp >= 55296 and cp <= 57343:
            return 1
        return 0
    if codec == 1:
        return 1 if cp > 127 else 0
    return 1 if cp > 255 else 0


def _encode_raise_unicode(s, codec: int, byte_at: int, start: int) -> None:
    if codec == 3 or codec == 4:
        # CPython's UTF-16 encoder invokes the handler for one surrogate at
        # a time, unlike the contiguous invalid runs of its other codecs.
        py_unicode_encode_error(s, cstr("utf-16-le") if codec == 3 else cstr("utf-16-be"), start, start + 1, cstr("surrogates not allowed"))
        return
    end: int = start
    length: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    while byte_at < length:
        cp: int = _utf8_ord_at_byte(s, byte_at)
        if _encode_invalid(cp, codec) == 0:
            break
        byte_at = byte_at + _encode_width(cp)
        end = end + 1
    if codec == 0:
        py_unicode_encode_error(s, cstr("utf-8"), start, end, cstr("surrogates not allowed"))
    elif codec == 1:
        py_unicode_encode_error(s, cstr("ascii"), start, end, cstr("ordinal not in range(128)"))
    else:
        py_unicode_encode_error(s, cstr("latin-1"), start, end, cstr("ordinal not in range(256)"))


def _encode_validate_named(name, prefix) -> int:
    """_encode_validate_name raising ``prefix`` + the type's name."""
    if ptr_is_null(name) == 0 and (
            is_tagged_int(name) or load_i32(name, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR):
        py_raise_argument_error(prefix, name)
        return 0
    return _encode_validate_name(name)


def _encode_validate_name(name) -> int:
    if ptr_is_null(name):
        return 1
    if is_tagged_int(name) or load_i32(name, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("encode() argument must be str")))
        return 0
    length: int = load_i64(name, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = ptr_add(name, PYSTROBJECT_DATA_OFFSET)
    byte_at: int = 0
    index: int = 0
    while byte_at < length:
        # A nonzero ASCII byte is one code point that is neither NUL nor a
        # surrogate; decode only the other bytes.
        first: int = load_i8(data, byte_at) & 255
        if first != 0 and first < 128:
            byte_at = byte_at + 1
            index = index + 1
            continue
        cp: int = _utf8_ord_at_byte(name, byte_at)
        if cp == 0:
            py_raise_owned(py_exc_new(2, cstr("embedded null character")))
            return 0
        if cp >= 55296 and cp <= 57343:
            _encode_raise_unicode(name, 0, byte_at, index)
            return 0
        byte_at = byte_at + _encode_width(cp)
        index = index + 1
    return 1


def _encode_utf16_word(output, at: int, word: int, codec: int) -> int:
    if codec == 3:
        store_i8(output, at, word & 255)
        store_i8(output, at + 1, (word >> 8) & 255)
    else:
        store_i8(output, at, (word >> 8) & 255)
        store_i8(output, at + 1, word & 255)
    return at + 2


def _str_encode_utf16(s, codec: int, mode: int):
    length: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    scale: int = 20 if mode == 5 or mode == 6 or mode == 7 else 2
    if length > (9223372036854775807 - 1) // scale:
        py_raise_owned(py_exc_new(15, cstr("encoded string is too long")))
        return null()
    output = malloc(length * scale + 1)
    if ptr_is_null(output):
        py_raise_owned(py_exc_new(19, cstr("cannot allocate encoded string")))
        return null()
    at: int = 0
    index: int = 0
    used: int = 0
    while at < length:
        cp: int = _utf8_ord_at_byte(s, at)
        width: int = _encode_width(cp)
        if cp < 55296 or cp > 57343 or mode == 4:
            if cp >= 65536:
                scalar: int = cp - 65536
                used = _encode_utf16_word(output, used, 55296 | (scalar >> 10), codec)
                used = _encode_utf16_word(output, used, 56320 | (scalar & 1023), codec)
            else:
                used = _encode_utf16_word(output, used, cp, codec)
        elif mode == 1:
            pass
        elif mode == 2:
            used = _encode_utf16_word(output, used, 63, codec)
        elif mode == 5 or mode == 7:
            # Surrogates have no Unicode character names, so namereplace
            # selects the same backslash form as backslashreplace here.
            used = _encode_utf16_word(output, used, 92, codec)
            used = _encode_utf16_word(output, used, 117, codec)
            shift: int = 12
            while shift >= 0:
                digit: int = (cp >> shift) & 15
                used = _encode_utf16_word(output, used, 48 + digit if digit < 10 else 87 + digit, codec)
                shift = shift - 4
        elif mode == 6:
            used = _encode_utf16_word(output, used, 38, codec)
            used = _encode_utf16_word(output, used, 35, codec)
            divisor: int = 10000
            while divisor > 0:
                used = _encode_utf16_word(output, used, 48 + ((cp // divisor) % 10), codec)
                divisor = divisor // 10
            used = _encode_utf16_word(output, used, 59, codec)
        else:
            free(output)
            if mode < 0:
                py_raise_owned(py_exc_new(13, cstr("unknown error handler name")))
            else:
                _encode_raise_unicode(s, codec, at, index)
            return null()
        at = at + width
        index = index + 1
    result = py_bytes_new(output, used)
    free(output)
    return result


def _str_encode_codec(s, codec: int, mode: int):
    # The guarded exports hold a counted address lease for s throughout this
    # body, including malloc, character helpers, error construction and the
    # result allocation. Scratch storage is independent of the moving GC.
    if ptr_is_null(s) or is_tagged_int(s) or load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("encode() requires str")))
        return null()
    if codec == 3 or codec == 4:
        return _str_encode_utf16(s, codec, mode)
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    capacity: int = byte_len
    if mode == 5 or mode == 6:
        if byte_len > 922337203685477580:
            py_raise_owned(py_exc_new(15, cstr("encoded string is too long")))
            return null()
        capacity = byte_len * 10
    # An ASCII string's code points are its stored bytes, and utf-8, ascii
    # and latin-1 all encode them to exactly those bytes; no character can
    # fail, so the error handler is never consulted. An unknown code point
    # count (-1) is resolved by scanning the bytes.
    cp_len: int = _str_known_cp_len(s)
    if cp_len == byte_len or (cp_len < 0 and py_str_isascii(s) != 0):
        return py_bytes_new(ptr_add(s, PYSTROBJECT_DATA_OFFSET), byte_len)
    buf = malloc(capacity + 1)
    if ptr_is_null(buf):
        py_raise_owned(py_exc_new(19, cstr("cannot allocate encoded string")))
        return null()
    raw = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    byte_at: int = 0
    index: int = 0
    output: int = 0
    while byte_at < byte_len:
        cp: int = _utf8_ord_at_byte(s, byte_at)
        width: int = _encode_width(cp)
        invalid: int = _encode_invalid(cp, codec)
        if invalid == 0 or (codec == 0 and mode == 4):
            if codec == 0:
                step: int = 0
                while step < width:
                    store_i8(buf, output, load_i8(raw, byte_at + step))
                    output = output + 1
                    step = step + 1
            else:
                store_i8(buf, output, cp)
                output = output + 1
        elif mode == 1:
            pass
        elif mode == 2:
            store_i8(buf, output, 63)
            output = output + 1
        elif mode == 3 and cp >= 56448 and cp <= 56575:
            store_i8(buf, output, cp - 56320)
            output = output + 1
        elif mode == 5:
            store_i8(buf, output, 92)
            digits: int = 4
            marker: int = 117
            if cp < 256:
                digits = 2
                marker = 120
            elif cp >= 65536:
                digits = 8
                marker = 85
            store_i8(buf, output + 1, marker)
            output = output + 2
            shift: int = (digits - 1) * 4
            while shift >= 0:
                digit: int = (cp >> shift) & 15
                store_i8(buf, output, 48 + digit if digit < 10 else 87 + digit)
                output = output + 1
                shift = shift - 4
        elif mode == 6:
            store_i8(buf, output, 38)
            store_i8(buf, output + 1, 35)
            output = output + 2
            divisor: int = 1
            while divisor <= cp // 10:
                divisor = divisor * 10
            while divisor > 0:
                store_i8(buf, output, 48 + ((cp // divisor) % 10))
                output = output + 1
                divisor = divisor // 10
            store_i8(buf, output, 59)
            output = output + 1
        else:
            free(buf)
            if mode == -1:
                py_raise_owned(py_exc_new(13, cstr("unknown error handler name")))
            elif mode == 7:
                py_raise_owned(py_exc_new(11, cstr("pcc-native namereplace requires Unicode character names")))
            else:
                _encode_raise_unicode(s, codec, byte_at, index)
            return null()
        byte_at = byte_at + width
        index = index + 1
    result = py_bytes_new(buf, output)
    free(buf)
    return result


def _str_encode_signed(s, mode: int):
    """UTF-8 behind its signature, the utf-8-sig codec's output."""
    encoded = _str_encode_codec(s, 0, mode)
    if ptr_is_null(encoded):
        return null()
    count: int = load_i64(encoded, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    buf = malloc(count + 3)
    if ptr_is_null(buf):
        py_decref(encoded)
        py_raise_owned(py_exc_new(19, cstr("cannot allocate encoded string")))
        return null()
    store_i8(buf, 0, 239)
    store_i8(buf, 1, 187)
    store_i8(buf, 2, 191)
    memcpy(ptr_add(buf, 3), ptr_add(encoded, PYBYTESOBJECT_DATA_OFFSET), count)
    py_decref(encoded)
    result = py_bytes_new(buf, count + 3)
    free(buf)
    return result


py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)


@c_abi_export("pcc_linked_module")
def pcc_linked_module(name):
    """The program's module called ``name``, imported now if it was not, or
    None. A library module asks this way for one that only a rare branch
    needs, so that its own import does not link it everywhere."""
    if ptr_is_null(name) or is_tagged_int(name) or load_i32(name, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("module name must be a string")))
        return null()
    module = py_linked_module_import(ptr_add(name, PYSTROBJECT_DATA_OFFSET))
    if ptr_is_null(module) and py_err_occurred() == 0:
        module = global_load_ptr("py_None")
        py_incref(module)
    return module


def _codecs_call(function, value, encoding, errors):
    """``_codecs.<function>(value, encoding, errors)``, for a codec or an
    error handler without native code. NULL without an exception when the
    program holds no such module."""
    module = py_linked_module_import(cstr("_codecs"))
    if ptr_is_null(module):
        return null()
    callee = py_obj_getattr(module, function)
    py_decref(module)
    if ptr_is_null(callee):
        return null()
    arguments = py_tuple_new(3)
    if ptr_is_null(arguments):
        py_decref(callee)
        return null()
    index: int = 0
    while index < 3:
        argument = value
        if index == 1:
            argument = encoding
        elif index == 2:
            argument = errors
        if ptr_is_null(argument):
            argument = global_load_ptr("py_None")
        py_tuple_set_item(arguments, index, argument)
        index = index + 1
    result = py_obj_call(callee, arguments, null())
    py_decref(arguments)
    py_decref(callee)
    return result


def _is_exact_name(value) -> int:
    if ptr_is_null(value):
        return 1
    if is_tagged_int(value):
        return 0
    return 1 if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR else 0


@c_abi_export("pcc_text_decode_linked")
def pcc_text_decode_linked(value, encoding, errors):
    """bytes.decode through ``_codecs`` for a codec or an error handler
    without native code. NULL without an exception leaves the call, and its
    error, to the native path."""
    if _is_exact_name(encoding) == 0 or _is_exact_name(errors) == 0:
        return null()
    if _encode_codec_id(encoding) >= 0 and _encode_error_id(errors) >= 0:
        return null()
    return _codecs_call(cstr("_decode_text"), value, encoding, errors)


def _escape_codec_id(encoding) -> int:
    """0 for unicode_escape, 1 for raw_unicode_escape, else -1."""
    if _encode_codec_equal(encoding, cstr("unicode_escape"), 14):
        return 0
    if _encode_codec_equal(encoding, cstr("raw_unicode_escape"), 18):
        return 1
    return -1


def _escape_hex(buf, output: int, marker: int, cp: int, digits: int) -> int:
    store_i8(buf, output, 92)
    store_i8(buf, output + 1, marker)
    output = output + 2
    shift: int = (digits - 1) * 4
    while shift >= 0:
        digit: int = (cp >> shift) & 15
        store_i8(buf, output, 48 + digit if digit < 10 else 87 + digit)
        output = output + 1
        shift = shift - 4
    return output


def _str_encode_escaped(s, raw: int):
    """The unicode_escape (``raw`` 0) and raw_unicode_escape (1) encoders,
    as CPython writes them. unicode_escape keeps printable ASCII but the
    backslash, writes \\t \\n \\r and \\\\, and other code points below
    256 as \\xHH; raw_unicode_escape writes those code points as their
    byte. Both write \\uXXXX and \\UXXXXXXXX above, with lowercase digits.
    No character can fail, so the error handler is never consulted."""
    if ptr_is_null(s) or is_tagged_int(s) or load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("encode() requires str")))
        return null()
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    # A code point stored in 1 to 4 bytes writes at most 10.
    if byte_len > 922337203685477580:
        py_raise_owned(py_exc_new(15, cstr("encoded string is too long")))
        return null()
    buf = malloc(byte_len * 10 + 1)
    if ptr_is_null(buf):
        py_raise_owned(py_exc_new(19, cstr("cannot allocate encoded string")))
        return null()
    byte_at: int = 0
    output: int = 0
    while byte_at < byte_len:
        cp: int = _utf8_ord_at_byte(s, byte_at)
        if cp >= 65536:
            output = _escape_hex(buf, output, 85, cp, 8)
        elif cp >= 256:
            output = _escape_hex(buf, output, 117, cp, 4)
        elif raw != 0:
            store_i8(buf, output, cp)
            output = output + 1
        elif cp == 92:
            store_i8(buf, output, 92)
            store_i8(buf, output + 1, 92)
            output = output + 2
        elif cp == 9 or cp == 10 or cp == 13:
            store_i8(buf, output, 92)
            store_i8(buf, output + 1, 116 if cp == 9 else (110 if cp == 10 else 114))
            output = output + 2
        elif cp >= 32 and cp < 127:
            store_i8(buf, output, cp)
            output = output + 1
        else:
            output = _escape_hex(buf, output, 120, cp, 2)
        byte_at = byte_at + _encode_width(cp)
    result = py_bytes_new(buf, output)
    free(buf)
    return result


def _str_encode_names_leased(s, encoding, errors):
    # NULL denotes an omitted argument. Python None remains a TypeError.
    if _encode_validate_named(encoding, cstr("encode() argument 'encoding' must be str, not ")) == 0:
        return null()
    if _encode_validate_named(errors, cstr("encode() argument 'errors' must be str, not ")) == 0:
        return null()
    codec: int = _encode_codec_id(encoding)
    escape: int = -1
    if codec < 0:
        escape = _escape_codec_id(encoding)
    if escape >= 0:
        return _str_encode_escaped(s, escape)
    mode: int = _encode_error_id(errors)
    if codec < 0 or mode < 0 or mode == 7:
        result = _codecs_call(cstr("_encode_text"), s, encoding, errors)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
    if codec < 0:
        _codec_lookup_error(encoding, 1)
        return null()
    if codec == 5:
        return _str_encode_signed(s, mode)
    return _str_encode_codec(s, codec, mode)


@c_abi_export("_pcc_str_encode_guarded")
def _str_encode_guarded(s, encoding, errors, forced_codec: int):
    # The caller keeps its three operands alive for the call, and no
    # collector moves an object while a mutator runs: the codec reads them
    # where they are and returns the new bytes object to its caller. No
    # frame, lease, pin or graph lock stands between them.
    if py_err_occurred() != 0:
        return null()
    if forced_codec < 0:
        result = _str_encode_names_leased(s, encoding, errors)
    else:
        policy: int = forced_codec // 5
        result = _str_encode_codec(s, forced_codec % 5, -1 if policy == 8 else policy)
    if py_err_occurred() != 0:
        py_decref(result)
        return null()
    return result


@c_abi_export("py_str_encode_with_encoding")
def py_str_encode_with_encoding(s, encoding, errors):
    return _str_encode_guarded(s, encoding, errors, -1)


@c_abi_export("py_text_encode_ids")
def py_text_encode_ids(s, codec: int, mode: int):
    # Mode -1 is an unknown handler name, reported at the first character
    # that needs it; it travels as policy 8 in the packed codec id.
    if codec < 0 or codec > 4 or mode < -1 or mode > 7:
        py_raise_owned(py_exc_new(11, cstr("unsupported native text encoding policy")))
        return null()
    return _str_encode_guarded(s, null(), null(), codec + 5 * (8 if mode < 0 else mode))


@c_abi_export("py_str_utf8_encode")
def py_str_utf8_encode(s):
    return _str_encode_guarded(s, null(), null(), 0)


@c_abi_export("py_str_latin1_encode")
def py_str_latin1_encode(s):
    return _str_encode_guarded(s, null(), null(), 2)


@c_abi_export("py_str_ascii_encode")
def py_str_ascii_encode(s):
    return _str_encode_guarded(s, null(), null(), 1)


@c_abi_export("py_str_byte_slice_i64")
def py_str_byte_slice_i64(s, lo: int, hi: int):
    if ptr_is_null(s) != 0:
        return null()
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if lo < 0:
        lo = 0
    if hi < lo:
        hi = lo
    if lo > byte_len:
        lo = byte_len
    if hi > byte_len:
        hi = byte_len
    if hi - lo == byte_len:
        return py_str_unchanged(s)
    out = _str_from_range(ptr_add(ptr_add(s, PYSTROBJECT_DATA_OFFSET), lo), hi - lo)
    if ptr_is_null(out) == 0:
        if load_i64(s, PYSTROBJECT_CP_LEN_OFFSET) == byte_len:
            store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, load_i64(out, PYSTROBJECT_BYTE_LEN_OFFSET))
    return out


@c_abi_export("py_chr_from_i64")
def py_chr_from_i64(codepoint: int):
    if codepoint < 0 or codepoint > 1114111:
        py_raise_owned(py_exc_new(2, cstr("chr() arg not in range(0x110000)")))  # PY_EXC_VALUEERROR
        return null()
    if codepoint <= 127:
        shared = pcc_ascii_image_char(codepoint)
        if ptr_is_null(shared) == 0:
            return shared
    # A lone surrogate is a valid one-character str, stored in the same
    # generalized UTF-8 width that surrogateescape decoding produces.
    length: int = 0
    out = _str_alloc(4)
    if ptr_is_null(out) != 0:
        return null()
    data = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    if codepoint <= 127:
        store_i8(data, 0, codepoint)
        length = 1
    elif codepoint <= 2047:
        store_i8(data, 0, 192 | (codepoint >> 6))
        store_i8(data, 1, 128 | (codepoint & 63))
        length = 2
    elif codepoint <= 65535:
        store_i8(data, 0, 224 | (codepoint >> 12))
        store_i8(data, 1, 128 | ((codepoint >> 6) & 63))
        store_i8(data, 2, 128 | (codepoint & 63))
        length = 3
    else:
        store_i8(data, 0, 240 | (codepoint >> 18))
        store_i8(data, 1, 128 | ((codepoint >> 12) & 63))
        store_i8(data, 2, 128 | ((codepoint >> 6) & 63))
        store_i8(data, 3, 128 | (codepoint & 63))
        length = 4
    store_i64(out, PYSTROBJECT_BYTE_LEN_OFFSET, length)
    store_i8(data, length, 0)
    return out


@c_abi_export("py_str_eq")
def py_str_eq(a, b) -> int:
    if ptr_eq(a, b) != 0:
        return 1
    if ptr_is_null(a) != 0:
        return 0
    if ptr_is_null(b) != 0:
        return 0
    la: int = load_i64(a, PYSTROBJECT_BYTE_LEN_OFFSET)
    lb: int = load_i64(b, PYSTROBJECT_BYTE_LEN_OFFSET)
    if la != lb:
        return 0
    if la == 0:
        return 1
    da = ptr_add(a, PYSTROBJECT_DATA_OFFSET)
    db = ptr_add(b, PYSTROBJECT_DATA_OFFSET)
    return _bytes_eq(da, db, la)


@c_abi_export("py_str_contains")
def py_str_contains(s, sub) -> int:
    if ptr_is_null(s) != 0:
        return 0
    if ptr_is_null(sub) != 0:
        return 0
    sn: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    pn: int = load_i64(sub, PYSTROBJECT_BYTE_LEN_OFFSET)
    bo: int = _byte_find(ptr_add(s, PYSTROBJECT_DATA_OFFSET), sn, ptr_add(sub, PYSTROBJECT_DATA_OFFSET), pn)
    if bo < 0:
        return 0
    return 1


@c_abi_export("py_str_find")
def py_str_find(s, sub) -> int:
    if ptr_is_null(s) != 0:
        return -1
    if ptr_is_null(sub) != 0:
        return -1
    sn: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    pn: int = load_i64(sub, PYSTROBJECT_BYTE_LEN_OFFSET)
    bo: int = _byte_find(ptr_add(s, PYSTROBJECT_DATA_OFFSET), sn, ptr_add(sub, PYSTROBJECT_DATA_OFFSET), pn)
    if bo < 0:
        return -1
    return _byte_offset_to_cp_offset(s, bo)


@c_abi_export("py_str_rfind")
def py_str_rfind(s, sub) -> int:
    if ptr_is_null(s) != 0:
        return -1
    if ptr_is_null(sub) != 0:
        return -1
    sn: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    pn: int = load_i64(sub, PYSTROBJECT_BYTE_LEN_OFFSET)
    bo: int = _byte_rfind(ptr_add(s, PYSTROBJECT_DATA_OFFSET), sn, ptr_add(sub, PYSTROBJECT_DATA_OFFSET), pn)
    if bo < 0:
        return -1
    return _byte_offset_to_cp_offset(s, bo)


@c_abi_export("py_str_find_range")
def py_str_find_range(s, sub, start: int, end: int) -> int:
    # str.find(sub, start[, end]) with codepoint-based window; returns the
    # absolute codepoint offset of the first match, or -1. Mirrors CPython
    # stringlib_find_slice (ADJUST_INDICES over codepoint units).
    if ptr_is_null(s) != 0:
        return -1
    if ptr_is_null(sub) != 0:
        return -1
    cp_len: int = _str_cp_len(s)
    # ADJUST_INDICES: end clamped to [0, cp_len]; start only wrapped for
    # negatives (a start past cp_len is left large so it fails the check
    # below, matching "abc".find("", cp_len+1) == -1).
    e: int = end
    st: int = start
    if e > cp_len:
        e = cp_len
    elif e < 0:
        e = e + cp_len
        if e < 0:
            e = 0
    if st < 0:
        st = st + cp_len
        if st < 0:
            st = 0
    result: int = -1
    ok: int = 1
    if st > cp_len:
        ok = 0
    if e < st:
        ok = 0
    if ok != 0:
        start_byte: int = _utf8_byte_offset_for_codepoint(s, st)
        end_byte: int = _utf8_byte_offset_for_codepoint(s, e)
        win_len: int = end_byte - start_byte
        if win_len >= 0:
            pn: int = load_i64(sub, PYSTROBJECT_BYTE_LEN_OFFSET)
            bo: int = _byte_find(
                ptr_add(s, PYSTROBJECT_DATA_OFFSET + start_byte), win_len, ptr_add(sub, PYSTROBJECT_DATA_OFFSET), pn
            )
            if bo >= 0:
                result = _byte_offset_to_cp_offset(s, start_byte + bo)
    return result


@c_abi_export("py_str_rfind_range")
def py_str_rfind_range(s, sub, start: int, end: int) -> int:
    # str.rfind(sub, start[, end]) with codepoint-based window.
    if ptr_is_null(s) != 0:
        return -1
    if ptr_is_null(sub) != 0:
        return -1
    cp_len: int = _str_cp_len(s)
    e: int = end
    st: int = start
    if e > cp_len:
        e = cp_len
    elif e < 0:
        e = e + cp_len
        if e < 0:
            e = 0
    if st < 0:
        st = st + cp_len
        if st < 0:
            st = 0
    result: int = -1
    ok: int = 1
    if st > cp_len:
        ok = 0
    if e < st:
        ok = 0
    if ok != 0:
        start_byte: int = _utf8_byte_offset_for_codepoint(s, st)
        end_byte: int = _utf8_byte_offset_for_codepoint(s, e)
        win_len: int = end_byte - start_byte
        if win_len >= 0:
            pn: int = load_i64(sub, PYSTROBJECT_BYTE_LEN_OFFSET)
            bo: int = _byte_rfind(
                ptr_add(s, PYSTROBJECT_DATA_OFFSET + start_byte), win_len, ptr_add(sub, PYSTROBJECT_DATA_OFFSET), pn
            )
            if bo >= 0:
                result = _byte_offset_to_cp_offset(s, start_byte + bo)
    return result


def _str_tailmatch_one(s, needle, start: int, end: int, suffix: int) -> int:
    if ptr_is_null(needle) != 0 or is_tagged_int(needle) != 0:
        py_raise_owned(py_exc_new(3, cstr("prefix or suffix must be str")))
        return -1
    if load_i32(needle, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("prefix or suffix must be str")))
        return -1
    length: int = _str_cp_len(s)
    if start < 0:
        start = start + length
        if start < 0:
            start = 0
    if end < 0:
        end = end + length
        if end < 0:
            end = 0
    elif end > length:
        end = length
    if start > length or end < start:
        return 0
    lo: int = _utf8_byte_offset_for_codepoint(s, start)
    hi: int = _utf8_byte_offset_for_codepoint(s, end)
    size: int = load_i64(needle, PYSTROBJECT_BYTE_LEN_OFFSET)
    if size > hi - lo:
        return 0
    if suffix != 0:
        lo = hi - size
    return _bytes_eq(ptr_add(s, PYSTROBJECT_DATA_OFFSET + lo),
                     ptr_add(needle, PYSTROBJECT_DATA_OFFSET), size)


@c_abi_export("py_str_tailmatch_range")
def py_str_tailmatch_range(s, needle, start: int, end: int, suffix: int) -> int:
    if ptr_is_null(s) != 0 or is_tagged_int(s) != 0:
        py_raise_owned(py_exc_new(3, cstr("prefix/suffix receiver must be str")))
        return -1
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("prefix/suffix receiver must be str")))
        return -1
    if ptr_is_null(needle) == 0 and is_tagged_int(needle) == 0:
        if load_i32(needle, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
            length: int = load_i64(needle, PYTUPLEOBJECT_LEN_OFFSET)
            index: int = 0
            while index < length:
                item = load_ptr(needle, PYTUPLEOBJECT_ITEMS_OFFSET + index * 8)
                result: int = _str_tailmatch_one(s, item, start, end, suffix)
                if result != 0:
                    return result
                index = index + 1
            return 0
    return _str_tailmatch_one(s, needle, start, end, suffix)


@c_abi_export("py_str_startswith")
def py_str_startswith(s, prefix) -> int:
    if ptr_is_null(s) != 0:
        return 0
    if ptr_is_null(prefix) != 0:
        return 0
    if load_i32(prefix, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
        n: int = py_tuple_len(prefix)
        i: int = 0
        while i < n:
            item = py_tuple_get(prefix, i)
            ok: int = py_str_startswith(s, item)
            py_decref(item)
            if ok != 0:
                return 1
            i = i + 1
        return 0
    ds = _stringlike_data(s)
    dp = _stringlike_data(prefix)
    if ptr_is_null(ds) != 0 or ptr_is_null(dp) != 0:
        return 0
    ls: int = _stringlike_len(s)
    lp: int = _stringlike_len(prefix)
    if lp > ls:
        return 0
    if lp == 0:
        return 1
    return _bytes_eq(ds, dp, lp)


@c_abi_export("py_str_endswith")
def py_str_endswith(s, suffix) -> int:
    if ptr_is_null(s) != 0:
        return 0
    if ptr_is_null(suffix) != 0:
        return 0
    if load_i32(suffix, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
        n: int = py_tuple_len(suffix)
        i: int = 0
        while i < n:
            item = py_tuple_get(suffix, i)
            ok: int = py_str_endswith(s, item)
            py_decref(item)
            if ok != 0:
                return 1
            i = i + 1
        return 0
    ds0 = _stringlike_data(s)
    df = _stringlike_data(suffix)
    if ptr_is_null(ds0) != 0 or ptr_is_null(df) != 0:
        return 0
    ls: int = _stringlike_len(s)
    lf: int = _stringlike_len(suffix)
    if lf > ls:
        return 0
    if lf == 0:
        return 1
    ds = ptr_add(ds0, ls - lf)
    return _bytes_eq(ds, df, lf)


# The predicates below read str, bytes and bytearray receivers alike:
# PY_TYPE_STR uses Unicode character properties (_PyUnicode_Is* tables from
# py_capi_unicode_ctype_runtime.py, with an inline ASCII fast path);
# bytes and bytearray keep ASCII-only semantics.
@c_abi_export("py_str_isdigit")
def py_str_isdigit(s) -> int:
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    if n == 0:
        return 0
    data = _stringlike_data(s)
    i: int = 0
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        while i < n:
            c: int = load_i8(data, i) & 0xFF
            if c < 128:
                if c < 48 or c > 57:  # '0'..'9'
                    return 0
                i = i + 1
            else:
                packed: int = _utf8_decode_non_ascii(data, i, n)
                if packed == 0:
                    return 0
                if _unicode_is_digit(packed >> 3) == 0:
                    return 0
                i = i + (packed & 7)
        return 1
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        if c < 48:  # '0'
            return 0
        if c > 57:  # '9'
            return 0
        i = i + 1
    return 1


@c_abi_export("py_str_isalpha")
def py_str_isalpha(s) -> int:
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    if n == 0:
        return 0
    data = _stringlike_data(s)
    i: int = 0
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        while i < n:
            c: int = load_i8(data, i) & 0xFF
            if c < 128:
                if not ((c >= 97 and c <= 122) or (c >= 65 and c <= 90)):
                    return 0
                i = i + 1
            else:
                packed: int = _utf8_decode_non_ascii(data, i, n)
                if packed == 0:
                    return 0
                if _unicode_is_alpha(packed >> 3) == 0:
                    return 0
                i = i + (packed & 7)
        return 1
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        ok: int = 0
        if c >= 97:  # 'a'
            if c <= 122:  # 'z'
                ok = 1
        if ok == 0:
            if c >= 65:  # 'A'
                if c <= 90:  # 'Z'
                    ok = 1
        if ok == 0:
            return 0
        i = i + 1
    return 1


@c_abi_export("py_str_isspace")
def py_str_isspace(s) -> int:
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    if n == 0:
        return 0
    data = _stringlike_data(s)
    i: int = 0
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        while i < n:
            width: int = _utf8_ws_width(data, i, n)
            if width == 0:
                return 0
            i = i + width
        return 1
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        # bytes whitespace: ' ' \t \n \r \v \f
        ws: int = 0
        if c == 32:
            ws = 1
        if c == 9:
            ws = 1
        if c == 10:
            ws = 1
        if c == 13:
            ws = 1
        if c == 11:
            ws = 1
        if c == 12:
            ws = 1
        if ws == 0:
            return 0
        i = i + 1
    return 1


@c_abi_export("py_str_isalnum")
def py_str_isalnum(s) -> int:
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    if n == 0:
        return 0
    data = _stringlike_data(s)
    i: int = 0
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        while i < n:
            c: int = load_i8(data, i) & 0xFF
            if c < 128:
                if not (
                    (c >= 48 and c <= 57)
                    or (c >= 97 and c <= 122)
                    or (c >= 65 and c <= 90)
                ):
                    return 0
                i = i + 1
            else:
                packed: int = _utf8_decode_non_ascii(data, i, n)
                if packed == 0:
                    return 0
                cp: int = packed >> 3
                if (
                    _unicode_is_alpha(cp) == 0
                    and _unicode_is_decimal(cp) == 0
                    and _unicode_is_digit(cp) == 0
                    and _unicode_is_numeric(cp) == 0
                ):
                    return 0
                i = i + (packed & 7)
        return 1
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        ok: int = 0
        if c >= 48:  # '0'
            if c <= 57:  # '9'
                ok = 1
        if ok == 0:
            if c >= 97:  # 'a'
                if c <= 122:  # 'z'
                    ok = 1
        if ok == 0:
            if c >= 65:  # 'A'
                if c <= 90:  # 'Z'
                    ok = 1
        if ok == 0:
            return 0
        i = i + 1
    return 1


@c_abi_export("py_str_isupper")
def py_str_isupper(s) -> int:
    # True iff there is at least one cased char and every cased char is
    # uppercase (no lowercase or titlecase char; uncased chars are ignored).
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    data = _stringlike_data(s)
    has_upper: int = 0
    i: int = 0
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        while i < n:
            c: int = load_i8(data, i) & 0xFF
            if c < 128:
                if c >= 97 and c <= 122:  # a-z -> not isupper
                    return 0
                if c >= 65 and c <= 90:  # A-Z
                    has_upper = 1
                i = i + 1
            else:
                packed: int = _utf8_decode_non_ascii(data, i, n)
                if packed == 0:
                    i = i + 1
                else:
                    cp: int = packed >> 3
                    if _unicode_is_lower(cp) != 0 or _unicode_is_title(cp) != 0:
                        return 0
                    if _unicode_is_upper(cp) != 0:
                        has_upper = 1
                    i = i + (packed & 7)
        return has_upper
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        if c >= 97 and c <= 122:  # a-z -> not isupper
            return 0
        if c >= 65 and c <= 90:  # A-Z
            has_upper = 1
        i = i + 1
    return has_upper


@c_abi_export("py_str_islower")
def py_str_islower(s) -> int:
    # True iff there is at least one cased char and every cased char is
    # lowercase (no uppercase or titlecase char; uncased chars are ignored).
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    data = _stringlike_data(s)
    has_lower: int = 0
    i: int = 0
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        while i < n:
            c: int = load_i8(data, i) & 0xFF
            if c < 128:
                if c >= 65 and c <= 90:  # A-Z -> not islower
                    return 0
                if c >= 97 and c <= 122:  # a-z
                    has_lower = 1
                i = i + 1
            else:
                packed: int = _utf8_decode_non_ascii(data, i, n)
                if packed == 0:
                    i = i + 1
                else:
                    cp: int = packed >> 3
                    if _unicode_is_upper(cp) != 0 or _unicode_is_title(cp) != 0:
                        return 0
                    if _unicode_is_lower(cp) != 0:
                        has_lower = 1
                    i = i + (packed & 7)
        return has_lower
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        if c >= 65 and c <= 90:  # A-Z -> not islower
            return 0
        if c >= 97 and c <= 122:  # a-z
            has_lower = 1
        i = i + 1
    return has_lower


@c_abi_export("py_str_isascii")
def py_str_isascii(s) -> int:
    # True iff every byte is < 0x80 (empty string is True). Exact CPython
    # semantics.
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    return 1 if pcc_ascii_run(_stringlike_data(s), n) == n else 0


@c_abi_export("py_str_isidentifier")
def py_str_isidentifier(s) -> int:
    # An underscore or an XID_Start character, then XID_Continue characters.
    # The empty string is not an identifier.
    if ptr_is_null(s) != 0:
        return 0
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if n == 0:
        return 0
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        if c < 128:
            ok: int = 0
            if (c >= 97 and c <= 122) or (c >= 65 and c <= 90) or c == 95:
                ok = 1
            elif c >= 48 and c <= 57 and i != 0:
                ok = 1
            if ok == 0:
                return 0
            i = i + 1
        else:
            packed: int = _utf8_decode_non_ascii(data, i, n)
            if packed == 0:
                return 0
            if i == 0:
                if _unicode_is_xid_start(packed >> 3) == 0:
                    return 0
            elif _unicode_is_xid_continue(packed >> 3) == 0:
                return 0
            i = i + (packed & 7)
    return 1


@c_abi_export("py_str_isprintable")
def py_str_isprintable(s) -> int:
    # Every character is one that repr() shows as it is; the empty text too.
    if ptr_is_null(s) != 0:
        return 0
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        if c < 128:
            if c < 32 or c == 127:
                return 0
            i = i + 1
        else:
            packed: int = _utf8_decode_non_ascii(data, i, n)
            if packed == 0 or _codepoint_printable(packed >> 3) == 0:
                return 0
            i = i + (packed & 7)
    return 1


@c_abi_export("py_str_isnumeric")
def py_str_isnumeric(s) -> int:
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    if n == 0:
        return 0
    data = _stringlike_data(s)
    i: int = 0
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        while i < n:
            c: int = load_i8(data, i) & 0xFF
            if c < 128:
                if c < 48 or c > 57:  # '0'..'9'
                    return 0
                i = i + 1
            else:
                packed: int = _utf8_decode_non_ascii(data, i, n)
                if packed == 0:
                    return 0
                if _unicode_is_numeric(packed >> 3) == 0:
                    return 0
                i = i + (packed & 7)
        return 1
    return py_str_isdigit(s)


@c_abi_export("py_str_isdecimal")
def py_str_isdecimal(s) -> int:
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    if n == 0:
        return 0
    data = _stringlike_data(s)
    i: int = 0
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        while i < n:
            c: int = load_i8(data, i) & 0xFF
            if c < 128:
                if c < 48 or c > 57:  # '0'..'9'
                    return 0
                i = i + 1
            else:
                packed: int = _utf8_decode_non_ascii(data, i, n)
                if packed == 0:
                    return 0
                if _unicode_is_decimal(packed >> 3) == 0:
                    return 0
                i = i + (packed & 7)
        return 1
    return py_str_isdigit(s)


@c_abi_export("py_decimal_ascii_span")
def py_decimal_ascii_span(data, n: int, out) -> int:
    """Write at most n bytes to caller storage, without allocating."""
    count: int = 0
    i: int = 0
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        width: int = 1
        if c >= 128:
            width = _utf8_ws_width(data, i, n)
            c = 32
            if width == 0:
                packed: int = _utf8_decode_non_ascii(data, i, n)
                width = packed & 7
                c = 63
                if packed != 0:
                    digit: int = _unicode_to_decimal(packed >> 3)
                    if digit >= 0:
                        c = 48 + digit
        store_i8(out, count, c)
        count = count + 1
        i = i + width
        if width == 0 or c == 63:
            i = n
    return count


@c_abi_export("py_str_decimal_text")
def py_str_decimal_text(s):
    """The str ``s`` as int() and float() read it, NEW: every space is a
    blank and every decimal digit its ASCII one. The text ends in ``?`` at
    the first other character outside ASCII
    (_PyUnicode_TransformDecimalAndSpaceToASCII)."""
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    out = malloc(n + 1)
    if ptr_is_null(out) != 0:
        py_raise_owned(py_exc_new(19, cstr("number text conversion: out of memory")))
        return null()
    count: int = py_decimal_ascii_span(data, n, out)
    result = py_str_new(out, count)
    free(out)
    return result


@c_abi_export("py_str_istitle")
def py_str_istitle(s) -> int:
    # True iff there is at least one cased char and titlecasing holds:
    # an uppercase/titlecase char must not follow a cased char, and a
    # lowercase char must follow a cased char.
    if ptr_is_null(s) != 0:
        return 0
    n: int = _stringlike_len(s)
    data = _stringlike_data(s)
    cased: int = 0
    prev_cased: int = 0
    i: int = 0
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        while i < n:
            c: int = load_i8(data, i) & 0xFF
            if c < 128:
                if c >= 65 and c <= 90:  # A-Z
                    if prev_cased != 0:
                        return 0
                    prev_cased = 1
                    cased = 1
                elif c >= 97 and c <= 122:  # a-z
                    if prev_cased == 0:
                        return 0
                    prev_cased = 1
                    cased = 1
                else:
                    prev_cased = 0
                i = i + 1
            else:
                packed: int = _utf8_decode_non_ascii(data, i, n)
                if packed == 0:
                    prev_cased = 0
                    i = i + 1
                else:
                    cp: int = packed >> 3
                    if _unicode_is_upper(cp) != 0 or _unicode_is_title(cp) != 0:
                        if prev_cased != 0:
                            return 0
                        prev_cased = 1
                        cased = 1
                    elif _unicode_is_lower(cp) != 0:
                        if prev_cased == 0:
                            return 0
                        prev_cased = 1
                        cased = 1
                    else:
                        prev_cased = 0
                    i = i + (packed & 7)
        return cased
    while i < n:
        c: int = load_i8(data, i) & 0xFF
        is_upper: int = 0
        if c >= 65 and c <= 90:  # A-Z
            is_upper = 1
        is_lower: int = 0
        if c >= 97 and c <= 122:  # a-z
            is_lower = 1
        if is_upper == 1:
            if prev_cased == 1:
                return 0
            prev_cased = 1
            cased = 1
        else:
            if is_lower == 1:
                if prev_cased == 0:
                    return 0
                prev_cased = 1
                cased = 1
            else:
                prev_cased = 0
        i = i + 1
    return cased


@c_abi_export("py_str_index_of")
def py_str_index_of(s, sub) -> int:
    # str.index(sub): like find() but raises ValueError when sub is absent.
    # Named *_of to avoid the existing py_str_index (s[i] subscript helper).
    idx: int = py_str_find(s, sub)
    if idx < 0:
        py_raise_owned(py_exc_new(2, cstr("substring not found")))  # PY_EXC_VALUEERROR
        return -1
    return idx


@c_abi_export("py_str_rindex_of")
def py_str_rindex_of(s, sub) -> int:
    # str.rindex(sub): like rfind() but raises ValueError when sub is absent.
    idx: int = py_str_rfind(s, sub)
    if idx < 0:
        py_raise_owned(py_exc_new(2, cstr("substring not found")))  # PY_EXC_VALUEERROR
        return -1
    return idx


@c_abi_export("py_str_index_of_range")
def py_str_index_of_range(s, sub, start: int, end: int) -> int:
    # str.index(sub, start[, end]): find_range() but raises ValueError if absent.
    idx: int = py_str_find_range(s, sub, start, end)
    if idx < 0:
        py_raise_owned(py_exc_new(2, cstr("substring not found")))  # PY_EXC_VALUEERROR
        return -1
    return idx


@c_abi_export("py_str_rindex_of_range")
def py_str_rindex_of_range(s, sub, start: int, end: int) -> int:
    # str.rindex(sub, start[, end]): rfind_range() but raises ValueError if absent.
    idx: int = py_str_rfind_range(s, sub, start, end)
    if idx < 0:
        py_raise_owned(py_exc_new(2, cstr("substring not found")))  # PY_EXC_VALUEERROR
        return -1
    return idx


@c_abi_export("py_textwrap_dedent")
def py_textwrap_dedent(s):
    if ptr_is_null(s) != 0:
        return null()
    value = s
    s = py_str_payload(value)
    if ptr_is_null(s) != 0:
        py_raise_type_named_error(cstr("expected str object, not '"), value, cstr("'"))
        return null()
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    margin_start: int = -1
    margin_len: int = 0
    start: int = 0
    while start < n:
        next_pos: int = start
        while next_pos < n and (load_i8(data, next_pos) & 0xFF) != 10:
            next_pos = next_pos + 1
        if next_pos < n:
            next_pos = next_pos + 1
        body_end: int = next_pos
        if body_end > start and (load_i8(data, body_end - 1) & 0xFF) == 10:
            body_end = body_end - 1
        if body_end > start and (load_i8(data, body_end - 1) & 0xFF) == 13:
            body_end = body_end - 1

        blank: int = 1
        i: int = start
        while i < body_end and blank != 0:
            ch: int = load_i8(data, i) & 0xFF
            if ch != 32 and ch != 9:
                blank = 0
            i = i + 1
        if blank == 0:
            indent_len: int = 0
            scanning: int = 1
            while start + indent_len < body_end and scanning != 0:
                ch = load_i8(data, start + indent_len) & 0xFF
                if ch == 32 or ch == 9:
                    indent_len = indent_len + 1
                else:
                    scanning = 0
            if margin_start < 0:
                margin_start = start
                margin_len = indent_len
            else:
                limit: int = margin_len
                if indent_len < limit:
                    limit = indent_len
                common: int = 0
                while common < limit and (
                    (load_i8(data, margin_start + common) & 0xFF)
                    == (load_i8(data, start + common) & 0xFF)
                ):
                    common = common + 1
                margin_len = common
        start = next_pos

    result = _str_alloc(n)
    if ptr_is_null(result) != 0:
        return null()
    out = ptr_add(result, PYSTROBJECT_DATA_OFFSET)
    out_len: int = 0
    start = 0
    while start < n:
        next_pos = start
        while next_pos < n and (load_i8(data, next_pos) & 0xFF) != 10:
            next_pos = next_pos + 1
        if next_pos < n:
            next_pos = next_pos + 1
        body_end = next_pos
        if body_end > start and (load_i8(data, body_end - 1) & 0xFF) == 10:
            body_end = body_end - 1
        if body_end > start and (load_i8(data, body_end - 1) & 0xFF) == 13:
            body_end = body_end - 1

        blank = 1
        i = start
        while i < body_end and blank != 0:
            ch = load_i8(data, i) & 0xFF
            if ch != 32 and ch != 9:
                blank = 0
            i = i + 1
        content_start: int = start + margin_len
        if blank != 0:
            content_start = body_end
        content_len: int = body_end - content_start
        if content_len > 0:
            memmove(ptr_add(out, out_len), ptr_add(data, content_start), content_len)
            out_len = out_len + content_len
        ending_len: int = next_pos - body_end
        if ending_len > 0:
            memmove(ptr_add(out, out_len), ptr_add(data, body_end), ending_len)
            out_len = out_len + ending_len
        start = next_pos
    store_i64(result, PYSTROBJECT_BYTE_LEN_OFFSET, out_len)
    store_i64(result, PYSTROBJECT_CP_LEN_OFFSET, -1)
    store_i64(result, PYSTROBJECT_HASH_OFFSET, -1)
    store_i8(result, 40 + out_len, 0)
    return result


def _strip_whitespace(s, left: int, right: int):
    if ptr_is_null(s) != 0:
        return null()
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    lo: int = 0
    hi: int = n
    width: int = left
    while lo < hi and width != 0:
        width = _utf8_ws_width(data, lo, hi)
        lo = lo + width
    width = right
    while hi > lo and width != 0:
        width = _utf8_ws_width_before(data, hi)
        hi = hi - width
    if hi - lo == n:
        return py_str_unchanged(s)
    return py_str_new(ptr_add(data, lo), hi - lo)


@c_abi_export("py_str_strip")
def py_str_strip(s):
    return _strip_whitespace(s, 1, 1)


@c_abi_export("py_str_lstrip")
def py_str_lstrip(s):
    return _strip_whitespace(s, 1, 0)


@c_abi_export("py_str_rstrip")
def py_str_rstrip(s):
    return _strip_whitespace(s, 0, 1)


def _ascii_members(chars_data, count: int, table) -> int:
    """Mark each ASCII character of the text in a table of 128 bytes; the
    number of its other bytes. pcc/proof/strip_members.py."""
    memset(table, 0, 128)
    wide: int = 0
    index: int = 0
    while index < count:
        byte: int = load_i8(chars_data, index) & 0xFF
        if byte < 128:
            store_i8(table, byte, 1)
        else:
            wide = wide + 1
        index = index + 1
    return wide


def _wide_member(character, width: int, chars_data, count: int) -> int:
    """Whether the text has this character of two bytes or more."""
    index: int = 0
    while index < count:
        size: int = _utf8_non_ws_width(chars_data, index, count)
        if size == width and _memcmp(character, ptr_add(chars_data, index), width) == 0:
            return 1
        index = index + size
    return 0


def _strip_characters(s, chars, left: int, right: int):
    """``s`` without the characters of ``chars`` at the sides that are asked for."""
    if ptr_is_null(s) != 0:
        return null()
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    count: int = load_i64(chars, PYSTROBJECT_BYTE_LEN_OFFSET)
    chars_data = ptr_add(chars, PYSTROBJECT_DATA_OFFSET)
    table = stack_alloc(128)
    wide: int = _ascii_members(chars_data, count, table)
    lo: int = 0
    hi: int = n
    width: int = left
    while lo < hi and width != 0:
        byte: int = load_i8(data, lo) & 0xFF
        if byte < 128:
            width = load_i8(table, byte)
        else:
            width = 0
            if wide != 0:
                size: int = _utf8_non_ws_width(data, lo, hi)
                if _wide_member(ptr_add(data, lo), size, chars_data, count) != 0:
                    width = size
        lo = lo + width
    width = right
    while hi > lo and width != 0:
        byte = load_i8(data, hi - 1) & 0xFF
        if byte < 128:
            width = load_i8(table, byte)
        else:
            width = 0
            if wide != 0:
                size = _utf8_char_width_before(data, hi)
                if _wide_member(ptr_add(data, hi - size), size, chars_data, count) != 0:
                    width = size
        hi = hi - width
    if lo == 0 and hi == n and load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        return py_str_unchanged(s)
    return py_str_new(ptr_add(data, lo), hi - lo)


@c_abi_export("py_str_strip_chars")
def py_str_strip_chars(s, chars):
    return _strip_characters(s, chars, 1, 1)


@c_abi_export("py_str_lstrip_chars")
def py_str_lstrip_chars(s, chars):
    return _strip_characters(s, chars, 1, 0)


@c_abi_export("py_str_rstrip_chars")
def py_str_rstrip_chars(s, chars):
    return _strip_characters(s, chars, 0, 1)


# BEGIN GENERATED CASE MAPPING DATA
# Generated by scripts/generate_unicode_upper_data.py; do not edit.
# Unicode 17.0.0 data; https://www.unicode.org/license.txt
_UPPER_RANGE_COUNT = 302
define_global_i64_array("pcc_str_upper_ranges",
    0x000b50000, 0x39c, 0x000df0000, 0xa600053, 0x000e0002c, 0xc0,
    0x000f8000c, 0xd8, 0x000ff0000, 0x178, 0x00101005d, 0x100,
    0x001310000, 0x49, 0x001330009, 0x132, 0x0013a001d, 0x139,
    0x001490000, 0x9c002bc, 0x0014b0059, 0x14a, 0x0017a0009, 0x179,
    0x0017f0000, 0x53, 0x001800000, 0x243, 0x001830005, 0x182,
    0x001880000, 0x187, 0x0018c0000, 0x18b, 0x001920000, 0x191,
    0x001950000, 0x1f6, 0x001990000, 0x198, 0x0019a0000, 0x23d,
    0x0019b0000, 0xa7dc, 0x0019e0000, 0x220, 0x001a10009, 0x1a0,
    0x001a80000, 0x1a7, 0x001ad0000, 0x1ac, 0x001b00000, 0x1af,
    0x001b40005, 0x1b3, 0x001b90000, 0x1b8, 0x001bd0000, 0x1bc,
    0x001bf0000, 0x1f7, 0x001c50000, 0x1c4, 0x001c60000, 0x1c4,
    0x001c80000, 0x1c7, 0x001c90000, 0x1c7, 0x001cb0000, 0x1ca,
    0x001cc0000, 0x1ca, 0x001ce001d, 0x1cd, 0x001dd0000, 0x18e,
    0x001df0021, 0x1de, 0x001f00000, 0x6180004a, 0x001f20000, 0x1f1,
    0x001f30000, 0x1f1, 0x001f50000, 0x1f4, 0x001f9004d, 0x1f8,
    0x002230021, 0x222, 0x0023c0000, 0x23b, 0x0023f0002, 0x2c7e,
    0x002420000, 0x241, 0x002470011, 0x246, 0x002500000, 0x2c6f,
    0x002510000, 0x2c6d, 0x002520000, 0x2c70, 0x002530000, 0x181,
    0x002540000, 0x186, 0x002560002, 0x189, 0x002590000, 0x18f,
    0x0025b0000, 0x190, 0x0025c0000, 0xa7ab, 0x002600000, 0x193,
    0x002610000, 0xa7ac, 0x002630000, 0x194, 0x002640000, 0xa7cb,
    0x002650000, 0xa78d, 0x002660000, 0xa7aa, 0x002680000, 0x197,
    0x002690000, 0x196, 0x0026a0000, 0xa7ae, 0x0026b0000, 0x2c62,
    0x0026c0000, 0xa7ad, 0x0026f0000, 0x19c, 0x002710000, 0x2c6e,
    0x002720000, 0x19d, 0x002750000, 0x19f, 0x0027d0000, 0x2c64,
    0x002800000, 0x1a6, 0x002820000, 0xa7c5, 0x002830000, 0x1a9,
    0x002870000, 0xa7b1, 0x002880000, 0x1ae, 0x002890000, 0x244,
    0x0028a0002, 0x1b1, 0x0028c0000, 0x245, 0x002920000, 0x1b7,
    0x0029d0000, 0xa7b2, 0x0029e0000, 0xa7b0, 0x003450000, 0x399,
    0x003710005, 0x370, 0x003770000, 0x376, 0x0037b0004, 0x3fd,
    0x003900000, 0xc040061000399, 0x003ac0000, 0x386, 0x003ad0004, 0x388,
    0x003b00000, 0xc0400610003a5, 0x003b10020, 0x391, 0x003c20000, 0x3a3,
    0x003c30010, 0x3a3, 0x003cc0000, 0x38c, 0x003cd0002, 0x38e,
    0x003d00000, 0x392, 0x003d10000, 0x398, 0x003d50000, 0x3a6,
    0x003d60000, 0x3a0, 0x003d70000, 0x3cf, 0x003d9002d, 0x3d8,
    0x003f00000, 0x39a, 0x003f10000, 0x3a1, 0x003f20000, 0x3f9,
    0x003f30000, 0x37f, 0x003f50000, 0x395, 0x003f80000, 0x3f7,
    0x003fb0000, 0x3fa, 0x00430003e, 0x410, 0x00450001e, 0x400,
    0x004610041, 0x460, 0x0048b0069, 0x48a, 0x004c20019, 0x4c1,
    0x004cf0000, 0x4c0, 0x004d100bd, 0x4d0, 0x00561004a, 0x531,
    0x005870000, 0xaa400535, 0x010d00054, 0x1c90, 0x010fd0004, 0x1cbd,
    0x013f8000a, 0x13f0, 0x01c800000, 0x412, 0x01c810000, 0x414,
    0x01c820000, 0x41e, 0x01c830002, 0x421, 0x01c850000, 0x422,
    0x01c860000, 0x42a, 0x01c870000, 0x462, 0x01c880000, 0xa64a,
    0x01c8a0000, 0x1c89, 0x01d790000, 0xa77d, 0x01d7d0000, 0x2c63,
    0x01d8e0000, 0xa7c6, 0x01e010129, 0x1e00, 0x01e960000, 0x66200048,
    0x01e970000, 0x61000054, 0x01e980000, 0x61400057, 0x01e990000, 0x61400059,
    0x01e9a0000, 0x57c00041, 0x01e9b0000, 0x1e60, 0x01ea100bd, 0x1ea0,
    0x01f00000e, 0x1f08, 0x01f10000a, 0x1f18, 0x01f20000e, 0x1f28,
    0x01f30000e, 0x1f38, 0x01f40000a, 0x1f48, 0x01f500000, 0x626003a5,
    0x01f510000, 0x1f59, 0x01f520000, 0xc0000626003a5, 0x01f530000, 0x1f5b,
    0x01f540000, 0xc0400626003a5, 0x01f550000, 0x1f5d, 0x01f560000, 0xd0800626003a5,
    0x01f570000, 0x1f5f, 0x01f60000e, 0x1f68, 0x01f700002, 0x1fba,
    0x01f720006, 0x1fc8, 0x01f760002, 0x1fda, 0x01f780002, 0x1ff8,
    0x01f7a0002, 0x1fea, 0x01f7c0002, 0x1ffa, 0x01f800000, 0x73201f08,
    0x01f810000, 0x73201f09, 0x01f820000, 0x73201f0a, 0x01f830000, 0x73201f0b,
    0x01f840000, 0x73201f0c, 0x01f850000, 0x73201f0d, 0x01f860000, 0x73201f0e,
    0x01f870000, 0x73201f0f, 0x01f880000, 0x73201f08, 0x01f890000, 0x73201f09,
    0x01f8a0000, 0x73201f0a, 0x01f8b0000, 0x73201f0b, 0x01f8c0000, 0x73201f0c,
    0x01f8d0000, 0x73201f0d, 0x01f8e0000, 0x73201f0e, 0x01f8f0000, 0x73201f0f,
    0x01f900000, 0x73201f28, 0x01f910000, 0x73201f29, 0x01f920000, 0x73201f2a,
    0x01f930000, 0x73201f2b, 0x01f940000, 0x73201f2c, 0x01f950000, 0x73201f2d,
    0x01f960000, 0x73201f2e, 0x01f970000, 0x73201f2f, 0x01f980000, 0x73201f28,
    0x01f990000, 0x73201f29, 0x01f9a0000, 0x73201f2a, 0x01f9b0000, 0x73201f2b,
    0x01f9c0000, 0x73201f2c, 0x01f9d0000, 0x73201f2d, 0x01f9e0000, 0x73201f2e,
    0x01f9f0000, 0x73201f2f, 0x01fa00000, 0x73201f68, 0x01fa10000, 0x73201f69,
    0x01fa20000, 0x73201f6a, 0x01fa30000, 0x73201f6b, 0x01fa40000, 0x73201f6c,
    0x01fa50000, 0x73201f6d, 0x01fa60000, 0x73201f6e, 0x01fa70000, 0x73201f6f,
    0x01fa80000, 0x73201f68, 0x01fa90000, 0x73201f69, 0x01faa0000, 0x73201f6a,
    0x01fab0000, 0x73201f6b, 0x01fac0000, 0x73201f6c, 0x01fad0000, 0x73201f6d,
    0x01fae0000, 0x73201f6e, 0x01faf0000, 0x73201f6f, 0x01fb00002, 0x1fb8,
    0x01fb20000, 0x73201fba, 0x01fb30000, 0x73200391, 0x01fb40000, 0x73200386,
    0x01fb60000, 0x68400391, 0x01fb70000, 0xe640068400391, 0x01fbc0000, 0x73200391,
    0x01fbe0000, 0x399, 0x01fc20000, 0x73201fca, 0x01fc30000, 0x73200397,
    0x01fc40000, 0x73200389, 0x01fc60000, 0x68400397, 0x01fc70000, 0xe640068400397,
    0x01fcc0000, 0x73200397, 0x01fd00002, 0x1fd8, 0x01fd20000, 0xc000061000399,
    0x01fd30000, 0xc040061000399, 0x01fd60000, 0x68400399, 0x01fd70000, 0xd080061000399,
    0x01fe00002, 0x1fe8, 0x01fe20000, 0xc0000610003a5, 0x01fe30000, 0xc0400610003a5,
    0x01fe40000, 0x626003a1, 0x01fe50000, 0x1fec, 0x01fe60000, 0x684003a5,
    0x01fe70000, 0xd0800610003a5, 0x01ff20000, 0x73201ffa, 0x01ff30000, 0x732003a9,
    0x01ff40000, 0x7320038f, 0x01ff60000, 0x684003a9, 0x01ff70000, 0xe6400684003a9,
    0x01ffc0000, 0x732003a9, 0x0214e0000, 0x2132, 0x02170001e, 0x2160,
    0x021840000, 0x2183, 0x024d00032, 0x24b6, 0x02c30005e, 0x2c00,
    0x02c610000, 0x2c60, 0x02c650000, 0x23a, 0x02c660000, 0x23e,
    0x02c680009, 0x2c67, 0x02c730000, 0x2c72, 0x02c760000, 0x2c75,
    0x02c8100c5, 0x2c80, 0x02cec0005, 0x2ceb, 0x02cf30000, 0x2cf2,
    0x02d00004a, 0x10a0, 0x02d270000, 0x10c7, 0x02d2d0000, 0x10cd,
    0x0a6410059, 0xa640, 0x0a6810035, 0xa680, 0x0a7230019, 0xa722,
    0x0a7330079, 0xa732, 0x0a77a0005, 0xa779, 0x0a77f0011, 0xa77e,
    0x0a78c0000, 0xa78b, 0x0a7910005, 0xa790, 0x0a7940000, 0xa7c4,
    0x0a7970025, 0xa796, 0x0a7b5001d, 0xa7b4, 0x0a7c80005, 0xa7c7,
    0x0a7cd001d, 0xa7cc, 0x0a7f60000, 0xa7f5, 0x0ab530000, 0xa7b3,
    0x0ab70009e, 0x13a0, 0x0fb000000, 0x8c00046, 0x0fb010000, 0x9200046,
    0x0fb020000, 0x9800046, 0x0fb030000, 0x1240008c00046, 0x0fb040000, 0x1300008c00046,
    0x0fb050000, 0xa800053, 0x0fb060000, 0xa800053, 0x0fb130000, 0xa8c00544,
    0x0fb140000, 0xa6a00544, 0x0fb150000, 0xa7600544, 0x0fb160000, 0xa8c0054e,
    0x0fb170000, 0xa7a00544, 0x0ff410032, 0xff21, 0x10428004e, 0x10400,
    0x104d80046, 0x104b0, 0x105970014, 0x10570, 0x105a3001c, 0x1057c,
    0x105b3000c, 0x1058c, 0x105bb0002, 0x10594, 0x10cc00064, 0x10c80,
    0x10d70002a, 0x10d50, 0x118c0003e, 0x118a0, 0x16e60003e, 0x16e40,
    0x16ebb0030, 0x16ea0, 0x1e9220042, 0x1e900,
)
_TITLE_RANGE_COUNT = 49
define_global_i64_array("pcc_str_title_ranges",
    0x000df0000, 0xe600053, 0x001c40000, 0x1c5, 0x001c50000, 0x1c5,
    0x001c60000, 0x1c5, 0x001c70000, 0x1c8, 0x001c80000, 0x1c8,
    0x001c90000, 0x1c8, 0x001ca0000, 0x1cb, 0x001cb0000, 0x1cb,
    0x001cc0000, 0x1cb, 0x001f10000, 0x1f2, 0x001f20000, 0x1f2,
    0x001f30000, 0x1f2, 0x005870000, 0xb0400535, 0x010d00054, 0x10d0,
    0x010fd0004, 0x10fd, 0x01f80000e, 0x1f88, 0x01f88000e, 0x1f88,
    0x01f90000e, 0x1f98, 0x01f98000e, 0x1f98, 0x01fa0000e, 0x1fa8,
    0x01fa8000e, 0x1fa8, 0x01fb20000, 0x68a01fba, 0x01fb30000, 0x1fbc,
    0x01fb40000, 0x68a00386, 0x01fb70000, 0xd140068400391, 0x01fbc0000, 0x1fbc,
    0x01fc20000, 0x68a01fca, 0x01fc30000, 0x1fcc, 0x01fc40000, 0x68a00389,
    0x01fc70000, 0xd140068400397, 0x01fcc0000, 0x1fcc, 0x01ff20000, 0x68a01ffa,
    0x01ff30000, 0x1ffc, 0x01ff40000, 0x68a0038f, 0x01ff70000, 0xd1400684003a9,
    0x01ffc0000, 0x1ffc, 0x0fb000000, 0xcc00046, 0x0fb010000, 0xd200046,
    0x0fb020000, 0xd800046, 0x0fb030000, 0x1a4000cc00046, 0x0fb040000, 0x1b0000cc00046,
    0x0fb050000, 0xe800053, 0x0fb060000, 0xe800053, 0x0fb130000, 0xaec00544,
    0x0fb140000, 0xaca00544, 0x0fb150000, 0xad600544, 0x0fb160000, 0xaec0054e,
    0x0fb170000, 0xada00544,
)
_FOLD_RANGE_COUNT = 127
define_global_i64_array("pcc_str_fold_ranges",
    0x000b50000, 0x3bc, 0x000df0000, 0xe600073, 0x001490000, 0xdc002bc,
    0x0017f0000, 0x73, 0x001f00000, 0x6180006a, 0x003450000, 0x3b9,
    0x003900000, 0xc0400610003b9, 0x003b00000, 0xc0400610003c5, 0x003c20000, 0x3c3,
    0x003d00000, 0x3b2, 0x003d10000, 0x3b8, 0x003d50000, 0x3c6,
    0x003d60000, 0x3c0, 0x003f00000, 0x3ba, 0x003f10000, 0x3c1,
    0x003f50000, 0x3b5, 0x005870000, 0xb0400565, 0x013a000aa, 0x13a0,
    0x013f8000a, 0x13f0, 0x01c800000, 0x432, 0x01c810000, 0x434,
    0x01c820000, 0x43e, 0x01c830002, 0x441, 0x01c850000, 0x442,
    0x01c860000, 0x44a, 0x01c870000, 0x463, 0x01c880000, 0xa64b,
    0x01e960000, 0x66200068, 0x01e970000, 0x61000074, 0x01e980000, 0x61400077,
    0x01e990000, 0x61400079, 0x01e9a0000, 0x57c00061, 0x01e9b0000, 0x1e61,
    0x01e9e0000, 0xe600073, 0x01f500000, 0x626003c5, 0x01f520000, 0xc0000626003c5,
    0x01f540000, 0xc0400626003c5, 0x01f560000, 0xd0800626003c5, 0x01f800000, 0x77201f00,
    0x01f810000, 0x77201f01, 0x01f820000, 0x77201f02, 0x01f830000, 0x77201f03,
    0x01f840000, 0x77201f04, 0x01f850000, 0x77201f05, 0x01f860000, 0x77201f06,
    0x01f870000, 0x77201f07, 0x01f880000, 0x77201f00, 0x01f890000, 0x77201f01,
    0x01f8a0000, 0x77201f02, 0x01f8b0000, 0x77201f03, 0x01f8c0000, 0x77201f04,
    0x01f8d0000, 0x77201f05, 0x01f8e0000, 0x77201f06, 0x01f8f0000, 0x77201f07,
    0x01f900000, 0x77201f20, 0x01f910000, 0x77201f21, 0x01f920000, 0x77201f22,
    0x01f930000, 0x77201f23, 0x01f940000, 0x77201f24, 0x01f950000, 0x77201f25,
    0x01f960000, 0x77201f26, 0x01f970000, 0x77201f27, 0x01f980000, 0x77201f20,
    0x01f990000, 0x77201f21, 0x01f9a0000, 0x77201f22, 0x01f9b0000, 0x77201f23,
    0x01f9c0000, 0x77201f24, 0x01f9d0000, 0x77201f25, 0x01f9e0000, 0x77201f26,
    0x01f9f0000, 0x77201f27, 0x01fa00000, 0x77201f60, 0x01fa10000, 0x77201f61,
    0x01fa20000, 0x77201f62, 0x01fa30000, 0x77201f63, 0x01fa40000, 0x77201f64,
    0x01fa50000, 0x77201f65, 0x01fa60000, 0x77201f66, 0x01fa70000, 0x77201f67,
    0x01fa80000, 0x77201f60, 0x01fa90000, 0x77201f61, 0x01faa0000, 0x77201f62,
    0x01fab0000, 0x77201f63, 0x01fac0000, 0x77201f64, 0x01fad0000, 0x77201f65,
    0x01fae0000, 0x77201f66, 0x01faf0000, 0x77201f67, 0x01fb20000, 0x77201f70,
    0x01fb30000, 0x772003b1, 0x01fb40000, 0x772003ac, 0x01fb60000, 0x684003b1,
    0x01fb70000, 0xee400684003b1, 0x01fbc0000, 0x772003b1, 0x01fbe0000, 0x3b9,
    0x01fc20000, 0x77201f74, 0x01fc30000, 0x772003b7, 0x01fc40000, 0x772003ae,
    0x01fc60000, 0x684003b7, 0x01fc70000, 0xee400684003b7, 0x01fcc0000, 0x772003b7,
    0x01fd20000, 0xc0000610003b9, 0x01fd30000, 0xc0400610003b9, 0x01fd60000, 0x684003b9,
    0x01fd70000, 0xd0800610003b9, 0x01fe20000, 0xc0000610003c5, 0x01fe30000, 0xc0400610003c5,
    0x01fe40000, 0x626003c1, 0x01fe60000, 0x684003c5, 0x01fe70000, 0xd0800610003c5,
    0x01ff20000, 0x77201f7c, 0x01ff30000, 0x772003c9, 0x01ff40000, 0x772003ce,
    0x01ff60000, 0x684003c9, 0x01ff70000, 0xee400684003c9, 0x01ffc0000, 0x772003c9,
    0x0ab70009e, 0x13a0, 0x0fb000000, 0xcc00066, 0x0fb010000, 0xd200066,
    0x0fb020000, 0xd800066, 0x0fb030000, 0x1a4000cc00066, 0x0fb040000, 0x1b0000cc00066,
    0x0fb050000, 0xe800073, 0x0fb060000, 0xe800073, 0x0fb130000, 0xaec00574,
    0x0fb140000, 0xaca00574, 0x0fb150000, 0xad600574, 0x0fb160000, 0xaec0057e,
    0x0fb170000, 0xada00574,
)
# END GENERATED CASE MAPPING DATA


def _case_mapping(table, count: int, cp: int) -> int:
    # Each key holds first:21, span:15 and stride-minus-one:1. The value
    # holds up to three 21-bit code points, first in the low bits. Only
    # singleton ranges can expand. Binary search never probes the heap.
    # A code point that the table leaves out gives -1.
    lo: int = 0
    hi: int = count
    while lo < hi:
        mid: int = (lo + hi) >> 1
        key: int = load_i64(table, mid * 16)
        delta: int = cp - (key >> 16)
        if delta < 0:
            hi = mid
        elif delta > ((key >> 1) & 32767):
            lo = mid + 1
        elif (delta & key & 1) != 0:
            return -1
        else:
            return load_i64(table, mid * 16 + 8) + delta
    return -1


def _upper_mapping(cp: int) -> int:
    if cp < 128:
        if 97 <= cp <= 122:
            return cp - 32
        return cp
    mapped: int = _case_mapping(global_addr("pcc_str_upper_ranges"), _UPPER_RANGE_COUNT, cp)
    return cp if mapped < 0 else mapped


def _title_mapping(cp: int) -> int:
    # The table holds only what differs from uppercase.
    if cp >= 128:
        mapped: int = _case_mapping(global_addr("pcc_str_title_ranges"), _TITLE_RANGE_COUNT, cp)
        if mapped >= 0:
            return mapped
    return _upper_mapping(cp)


def _lower_mapping(cp: int) -> int:
    if cp < 128:
        if 65 <= cp <= 90:
            return cp + 32
        return cp
    if cp == 0x130:  # the only lowercase expansion: "i" and U+0307
        return 0x69 | (0x307 << 21)
    return _unicode_to_lower(cp)


def _fold_mapping(cp: int) -> int:
    # The table holds only what differs from lowercase.
    if cp >= 128:
        mapped: int = _case_mapping(global_addr("pcc_str_fold_ranges"), _FOLD_RANGE_COUNT, cp)
        if mapped >= 0:
            return mapped
    return _lower_mapping(cp)


def _unicode_is_cased(cp: int) -> int:
    if _unicode_is_lower(cp) != 0 or _unicode_is_upper(cp) != 0 or _unicode_is_title(cp) != 0:
        return 1
    return 0


def _sigma_is_final(s, n: int, at: int) -> int:
    # Unicode's Final_Sigma condition for the capital sigma at byte ``at``:
    # a cased letter comes before it and none after it, looking past
    # case-ignorable characters such as apostrophes and combining marks.
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    found: int = 0
    i: int = at
    while i > 0:
        i = i - 1
        while i > 0 and (load_i8(data, i) & 192) == 128:
            i = i - 1
        cp: int = _utf8_ord_at_byte(s, i)
        if cp < 0:
            return 0
        if _unicode_is_case_ignorable(cp) == 0:
            found = _unicode_is_cased(cp)
            break
    if found == 0:
        return 0
    i = at + 2
    while i < n:
        cp = _utf8_ord_at_byte(s, i)
        if cp < 0:
            return 0
        if _unicode_is_case_ignorable(cp) == 0:
            return 1 - _unicode_is_cased(cp)
        i = i + _utf8_codepoint_byte_len(s, i)
    return 1


_CASE_UPPER = 0
_CASE_LOWER = 1
_CASE_FOLD = 2
_CASE_CAPITALIZE = 3
_CASE_TITLE = 4
_CASE_SWAP = 5


def _convert_case_utf8(s, n: int, conversion: int, dst) -> int:
    # Measure and emit through the same immutable mapping. Input and output
    # widths may differ in either direction, even for one-to-one mappings.
    i: int = 0
    used: int = 0
    after_cased: int = 0
    while i < n:
        cp: int = _utf8_ord_at_byte(s, i)
        if cp < 0:
            return -1
        action: int = conversion
        if conversion == _CASE_CAPITALIZE:
            action = _CASE_TITLE if i == 0 else _CASE_LOWER
        elif conversion == _CASE_TITLE:
            if after_cased != 0:
                action = _CASE_LOWER
            after_cased = _unicode_is_cased(cp)
        elif conversion == _CASE_SWAP:
            if _unicode_is_upper(cp) != 0:
                action = _CASE_LOWER
            elif _unicode_is_lower(cp) != 0:
                action = _CASE_UPPER
        mapped: int = cp
        if action == _CASE_UPPER:
            mapped = _upper_mapping(cp)
        elif action == _CASE_LOWER:
            if cp == 0x3A3 and _sigma_is_final(s, n, i) != 0:
                mapped = 0x3C2
            else:
                mapped = _lower_mapping(cp)
        elif action == _CASE_TITLE:
            mapped = _title_mapping(cp)
        elif action == _CASE_FOLD:
            mapped = _fold_mapping(cp)
        i = i + _utf8_codepoint_byte_len(s, i)
        while True:
            code: int = mapped & 2097151
            if ptr_is_null(dst) != 0:
                if used > 9223372036854775807 - 4:
                    return -1
                used = used + _utf8_codepoint_width(code)
            else:
                used = used + _utf8_store_codepoint(dst, used, code)
            mapped = mapped >> 21
            if mapped == 0:
                break
    return used


def _convert_case(s, n: int, conversion: int):
    size: int = _convert_case_utf8(s, n, conversion, null())
    result = _str_alloc(size)
    if ptr_is_null(result) == 0:
        _convert_case_utf8(s, n, conversion, ptr_add(result, PYSTROBJECT_DATA_OFFSET))
    return result


@c_abi_export("py_str_upper")
def py_str_upper(s):
    if ptr_is_null(s) != 0:
        return null()
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if _str_cp_len(s) != n:
        return _convert_case(s, n, _CASE_UPPER)
    out = _str_alloc(n)
    if ptr_is_null(out) != 0:
        return null()
    src = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    dst = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    while i < n:
        c: int = load_i8(src, i) & 0xFF
        if c >= 97:  # 'a'
            if c <= 122:  # 'z'
                c = c - 32  # 'a'-'A' = 32
        store_i8(dst, i, c)
        i = i + 1
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, _str_known_cp_len(s))
    return out


@c_abi_export("py_str_lower")
def py_str_lower(s):
    if ptr_is_null(s) != 0:
        return null()
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if _str_cp_len(s) != n:
        return _convert_case(s, n, _CASE_LOWER)
    out = _str_alloc(n)
    if ptr_is_null(out) != 0:
        return null()
    src = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    dst = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    while i < n:
        c: int = load_i8(src, i) & 0xFF
        if c >= 65:  # 'A'
            if c <= 90:  # 'Z'
                c = c + 32  # 'a'-'A' = 32
        store_i8(dst, i, c)
        i = i + 1
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, _str_known_cp_len(s))
    return out


@c_abi_export("py_str_capitalize")
def py_str_capitalize(s):
    if ptr_is_null(s) != 0:
        return null()
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if _str_cp_len(s) != n:
        return _convert_case(s, n, _CASE_CAPITALIZE)
    out = _str_alloc(n)
    if ptr_is_null(out) != 0:
        return null()
    src = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    dst = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    while i < n:
        c: int = load_i8(src, i) & 0xFF
        if i == 0:
            if c >= 97:  # 'a'
                if c <= 122:  # 'z'
                    c = c - 32
        else:
            if c >= 65:  # 'A'
                if c <= 90:  # 'Z'
                    c = c + 32
        store_i8(dst, i, c)
        i = i + 1
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, _str_known_cp_len(s))
    return out


@c_abi_export("py_str_swapcase")
def py_str_swapcase(s):
    if ptr_is_null(s) != 0:
        return null()
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if _str_cp_len(s) != n:
        return _convert_case(s, n, _CASE_SWAP)
    out = _str_alloc(n)
    if ptr_is_null(out) != 0:
        return null()
    src = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    dst = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    while i < n:
        c: int = load_i8(src, i) & 0xFF
        if c >= 97:
            if c <= 122:
                c = c - 32  # a-z -> upper
        else:
            if c >= 65:
                if c <= 90:
                    c = c + 32  # A-Z -> lower
        store_i8(dst, i, c)
        i = i + 1
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, _str_known_cp_len(s))
    return out


@c_abi_export("py_str_title")
def py_str_title(s):
    if ptr_is_null(s) != 0:
        return null()
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if _str_cp_len(s) != n:
        return _convert_case(s, n, _CASE_TITLE)
    out = _str_alloc(n)
    if ptr_is_null(out) != 0:
        return null()
    src = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    dst = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    prev_alpha: int = 0
    i: int = 0
    while i < n:
        c: int = load_i8(src, i) & 0xFF
        is_alpha: int = 0
        if c >= 97:
            if c <= 122:
                is_alpha = 1
        if c >= 65:
            if c <= 90:
                is_alpha = 1
        if is_alpha != 0:
            if prev_alpha == 0:
                if c >= 97:
                    if c <= 122:
                        c = c - 32  # word start -> upper
            else:
                if c >= 65:
                    if c <= 90:
                        c = c + 32  # inside word -> lower
        store_i8(dst, i, c)
        prev_alpha = is_alpha
        i = i + 1
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, _str_known_cp_len(s))
    return out


@c_abi_export("py_str_casefold")
def py_str_casefold(s):
    if ptr_is_null(s) != 0:
        return null()
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if _str_cp_len(s) != n:
        return _convert_case(s, n, _CASE_FOLD)
    return py_str_lower(s)


def _str_concat_subclasses(a, b):
    # Subclass storage is a separate owner. Make independently owned exact
    # snapshots under the payload's scoped lease before any subsequent poll.
    left = py_str_exact_copy(a)
    if ptr_is_null(left) != 0:
        return null()
    right = py_str_exact_copy(b)
    if ptr_is_null(right) != 0:
        py_decref(left)
        return null()
    result = py_str_concat(left, right)
    py_decref(right)
    py_decref(left)
    return result


@c_abi_export("py_str_concat")
def py_str_concat(a, b):
    if ptr_is_null(a) != 0:
        return null()
    if ptr_is_null(b) != 0:
        return null()
    tag_a: int = _type_of(a)
    tag_b: int = _type_of(b)
    if tag_a != PY_TYPE_STR:
        return _str_concat_subclasses(a, b)
    if tag_b != PY_TYPE_STR:
        return _str_concat_subclasses(a, b)
    la: int = load_i64(a, PYSTROBJECT_BYTE_LEN_OFFSET)
    lb: int = load_i64(b, PYSTROBJECT_BYTE_LEN_OFFSET)
    if la < 0:
        pcc_debug_bad_str_concat(a, b, tag_a, tag_b)
        return null()
    if lb < 0:
        pcc_debug_bad_str_concat(a, b, tag_a, tag_b)
        return null()
    if la == 0:
        return py_str_unchanged(b)
    if lb == 0:
        return py_str_unchanged(a)
    if la > 9223372036854775807 - lb:
        pcc_debug_bad_str_concat(a, b, tag_a, tag_b)
        return null()
    total: int = la + lb
    cp_a: int = _str_known_cp_len(a)
    cp_b: int = _str_known_cp_len(b)
    cp_len: int = -1
    if cp_a >= 0 and cp_b >= 0:
        cp_len = cp_a + cp_b
    out = _str_alloc(total)
    if ptr_is_null(out) != 0:
        return null()
    out_data = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    memmove(out_data, ptr_add(a, PYSTROBJECT_DATA_OFFSET), la)
    memmove(ptr_add(out_data, la), ptr_add(b, PYSTROBJECT_DATA_OFFSET), lb)
    if cp_len >= 0:
        store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, cp_len)
    return out


def _str_part_len(part) -> int:
    """Byte length of an f-string part: 0 for an absent one, -1 unless it is
    an exact str."""
    if ptr_is_null(part) != 0:
        return 0
    if _type_of(part) != PY_TYPE_STR:
        return -1
    return load_i64(part, PYSTROBJECT_BYTE_LEN_OFFSET)


def _str_part_chars(count: int, part) -> int:
    """``count`` and the part's characters, or -1 while either is uncounted."""
    if count < 0 or ptr_is_null(part) != 0:
        return count
    chars: int = _str_known_cp_len(part)
    if chars < 0:
        return -1
    return count + chars


def _str_concat_next(joined, part):
    """Concatenate one more part, giving up ``joined``."""
    if ptr_is_null(joined) != 0 or ptr_is_null(part) != 0:
        return joined
    out = py_str_concat(joined, part)
    py_decref(joined)
    return out


@c_abi_export("py_str_concat_parts")
def py_str_concat_parts(a, b, c, d, e, f):
    la: int = _str_part_len(a)
    lb: int = _str_part_len(b)
    lc: int = _str_part_len(c)
    ld: int = _str_part_len(d)
    le: int = _str_part_len(e)
    lf: int = _str_part_len(f)
    if (la | lb | lc | ld | le | lf) < 0:
        # A str subclass is among them.
        joined = _str_concat_next(_str_concat_next(py_str_concat(a, b), c), d)
        return _str_concat_next(_str_concat_next(joined, e), f)
    out = _str_alloc(la + lb + lc + ld + le + lf)
    if ptr_is_null(out) != 0:
        return null()
    data = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    memmove(data, ptr_add(a, PYSTROBJECT_DATA_OFFSET), la)
    data = ptr_add(data, la)
    memmove(data, ptr_add(b, PYSTROBJECT_DATA_OFFSET), lb)
    data = ptr_add(data, lb)
    memmove(data, ptr_add(c, PYSTROBJECT_DATA_OFFSET), lc)
    chars: int = _str_part_chars(_str_part_chars(_str_part_chars(0, a), b), c)
    if ptr_is_null(d) == 0:
        data = ptr_add(data, lc)
        memmove(data, ptr_add(d, PYSTROBJECT_DATA_OFFSET), ld)
        chars = _str_part_chars(chars, d)
        if ptr_is_null(e) == 0:
            data = ptr_add(data, ld)
            memmove(data, ptr_add(e, PYSTROBJECT_DATA_OFFSET), le)
            chars = _str_part_chars(chars, e)
            if ptr_is_null(f) == 0:
                memmove(ptr_add(data, le), ptr_add(f, PYSTROBJECT_DATA_OFFSET), lf)
                chars = _str_part_chars(chars, f)
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, chars)
    return out


def _str_append_in_place(left, right, la: int, lb: int, cp_len: int) -> int:
    """Add right's bytes to ``left`` itself: 1, or 0 when somebody else could
    see it or the memory has no room for them."""
    if ptr_eq(left, right) != 0:
        return 0
    if (load_i32(left, PYOBJECTHEADER_FLAGS_OFFSET)
            & (PY_FLAG_IMMORTAL | PY_FLAG_STR_INTERNED | PY_FLAG_GC_PINNED)) != 0:
        return 0
    if atomic_load_i64(left, PYOBJECTHEADER_REFCOUNT_OFFSET, "acquire") != 1:
        return 0
    if malloc_usable_size(left) <= PYSTROBJECT_DATA_OFFSET + la + lb:
        return 0
    data = ptr_add(left, PYSTROBJECT_DATA_OFFSET)
    memmove(ptr_add(data, la), ptr_add(right, PYSTROBJECT_DATA_OFFSET), lb)
    store_i8(data, la + lb, 0)
    store_i64(left, PYSTROBJECT_BYTE_LEN_OFFSET, la + lb)
    state: int = load_i64(left, PYSTROBJECT_CP_LEN_OFFSET)
    if state < -1:
        # The offsets of the shorter text.
        free(int_to_ptr(0 - state))
    store_i64(left, PYSTROBJECT_CP_LEN_OFFSET, cp_len)
    store_i64(left, PYSTROBJECT_HASH_OFFSET, -1)
    return 1


@c_abi_export("py_str_append_local")
def py_str_append_local(right, slot, mode: int) -> int:
    """``text = text + right`` for the local variable in ``slot``.

    Bit 0 of ``mode`` says that the variable owns its value and does not only
    borrow it, bit 1 that the source has ``text += right``. When this returns
    0 the variable has a reference of its own. It returns -1 with the
    exception set and the variable unchanged.

    As in CPython, the variable's own str grows in place when that is its only
    reference. A str that grew once before gets an eighth of room to spare, so
    building a text piece by piece copies a byte about eight times instead of
    once for each later piece.
    """
    owned: int = mode & 1
    left = load_ptr(slot, 0)
    if (ptr_is_null(left) != 0 or ptr_is_null(right) != 0
            or _type_of(left) != PY_TYPE_STR or _type_of(right) != PY_TYPE_STR):
        # A str annotation also admits a subclass instance, whose class
        # decides, and the right operand may be anything.
        if (mode & 2) != 0:
            result = py_obj_inplace_op(left, right, 0)
        else:
            result = py_obj_add(left, right)
        if ptr_is_null(result) != 0:
            return -1
        return _str_append_publish(slot, owned, result)
    la: int = load_i64(left, PYSTROBJECT_BYTE_LEN_OFFSET)
    lb: int = load_i64(right, PYSTROBJECT_BYTE_LEN_OFFSET)
    if lb == 0:
        if owned == 0:
            py_incref(left)
        return 0
    if la == 0:
        return _str_append_publish(slot, owned, py_str_unchanged(right))
    cp_len: int = _str_known_cp_len(left)
    if cp_len >= 0:
        cp_len = cp_len + _str_cp_len(right)
    if owned != 0 and _str_append_in_place(left, right, la, lb, cp_len) != 0:
        return 0
    total: int = la + lb
    spare: int = 0
    if (load_i32(left, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_STR_APPENDED) != 0:
        spare = total >> 3
    out = _str_alloc(total + spare)
    if ptr_is_null(out) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("")))  # MemoryError
        return -1
    store_i32(out, PYOBJECTHEADER_FLAGS_OFFSET,
              load_i32(out, PYOBJECTHEADER_FLAGS_OFFSET) | PY_FLAG_STR_APPENDED)
    data = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    memmove(data, ptr_add(left, PYSTROBJECT_DATA_OFFSET), la)
    memmove(ptr_add(data, la), ptr_add(right, PYSTROBJECT_DATA_OFFSET), lb)
    store_i8(data, total, 0)
    store_i64(out, PYSTROBJECT_BYTE_LEN_OFFSET, total)
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, cp_len)
    return _str_append_publish(slot, owned, out)


def _str_append_publish(slot, owned: int, value) -> int:
    """Move the reference ``value`` into the variable."""
    if owned != 0:
        pcc_gc_store_root_take(slot, value)
    else:
        store_ptr(slot, 0, value)
    return 0


@c_abi_export("py_str_repeat")
def py_str_repeat(s, n):
    if ptr_is_null(s) != 0:
        return null()
    count: int = _int_or_default(n, 0)
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if count <= 0:
        return py_str_new(null(), 0)
    if byte_len == 0:
        return py_str_new(null(), 0)
    if count > 9223372036854775807 // byte_len:
        return null()
    total: int = count * byte_len
    out = _str_alloc(total)
    if ptr_is_null(out) != 0:
        return null()
    src = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    dst = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    while i < count:
        memmove(ptr_add(dst, i * byte_len), src, byte_len)
        i = i + 1
    cp: int = _str_known_cp_len(s)
    if cp >= 0:
        store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, cp * count)
    return out


@c_abi_export("pcc_str_ascii_char")
def _ascii_char_str(c: int):
    # Keep this public entry's existing thread-poll/ABI behavior. The fixed
    # storage and atomic registration words belong to the raw kernel.
    return ptr_add(pcc_ascii_image_char(c), 0)


def _str_item(s, idx: int):
    real: int = _normalise_index(idx, _str_cp_len(s))
    if real < 0:
        py_raise_owned(py_exc_new(5, cstr("string index out of range")))  # PY_EXC_INDEXERROR
        return null()
    return py_str_char_at_byte(s, _utf8_byte_offset_for_codepoint(s, real))


@c_abi_export("py_str_index")
def py_str_index(s, idx_obj):
    if ptr_is_null(s) != 0:
        return null()
    if _type_of(s) != PY_TYPE_STR:
        # A str annotation admits a subclass instance: its class's
        # __getitem__ answers, and str's own reads the value it holds.
        return py_obj_getitem(s, idx_obj)
    if is_tagged_int(idx_obj) != 0:
        idx: int = untag_int(idx_obj)
        size: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
        if load_i64(s, PYSTROBJECT_CP_LEN_OFFSET) == size:
            # As many characters as bytes: each is an ASCII character, which
            # is an object already. pcc/proof/str_item.py.
            place: int = _normalise_index(idx, size)
            if place >= 0:
                item = pcc_ascii_image_char(load_i8(s, PYSTROBJECT_DATA_OFFSET + place) & 0xFF)
                if ptr_is_null(item) == 0:
                    return item
        return _str_item(s, idx)
    asked: int = py_sequence_index_i64(idx_obj, cstr("string indices must be integers, not '"), cstr("'"))
    if py_err_occurred() != 0:
        return null()
    return _str_item(s, asked)


@c_abi_export("py_str_char_at_byte")
def py_str_char_at_byte(s, bo: int):
    """The one-character str starting at byte offset ``bo``, a codepoint start.

    A caller walking a str in order keeps the byte offset itself, so a step
    costs the character's width instead of a rescan of a non-ASCII string
    from its first byte.  A str subclass instance is read through its payload,
    as ``py_str_byte_len`` does for the bound of such a walk.
    """
    if ptr_is_null(s) == 0 and _type_of(s) != PY_TYPE_STR:
        s = py_str_payload(s)
    w: int = _utf8_codepoint_byte_len(s, bo)
    out = _str_from_range(ptr_add(ptr_add(s, PYSTROBJECT_DATA_OFFSET), bo), w)
    if ptr_is_null(out) == 0:
        store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, 1)
    return out


@c_abi_export("py_str_codepoint_byte_len")
def py_str_codepoint_byte_len(s, bo: int) -> int:
    """UTF-8 width of the character starting at byte offset ``bo`` (0 past the end)."""
    if ptr_is_null(s) == 0 and _type_of(s) != PY_TYPE_STR:
        s = py_str_payload(s)
    return _utf8_codepoint_byte_len(s, bo)


@c_abi_export("py_str_codepoint_at")
def py_str_codepoint_at(s, idx: int) -> int:
    """Code point of ``s[idx]`` without building the one-character string.

    The value-model projection of a character: compiled ``s[i] == "c"`` and
    ``s[i] in "abc"`` only need the code point.  Index normalisation and the
    IndexError are ``py_str_index``'s; out of range returns -1 with the
    exception set.
    """
    if ptr_is_null(s) != 0:
        return -1
    real: int = _normalise_index(idx, _str_cp_len(s))
    if real < 0:
        py_raise_owned(py_exc_new(5, cstr("string index out of range")))  # PY_EXC_INDEXERROR
        return -1
    return _utf8_ord_at_byte(s, _utf8_byte_offset_for_codepoint(s, real))


# The ASCII characters of a few strings that a program asks again and again,
# as ``text[i] in _NAME_CHARS`` does: the string, then a byte for each
# character. Only strings that stay for good are here, and only while there is
# one thread, so nobody writes a set that another reads. pcc/proof/char_set.py.
_CHAR_SETS = 8
_CHAR_SET_BYTES = 136
_CHAR_SET_LONGEST = 256
define_global_null_ptr_array("pcc_str_char_sets", 136)


def _fill_char_set(entry, t, data, n: int) -> None:
    memset(entry, 0, _CHAR_SET_BYTES)
    i: int = 0
    while i < n:
        b: int = load_i8(data, i) & 255
        if b < 128:
            store_i8(entry, 8 + b, 1)
        i = i + 1
    store_ptr(entry, 0, t)


@c_abi_export("py_str_contains_codepoint")
def py_str_contains_codepoint(t, cp: int) -> int:
    """``c in t`` for a one-character ``c`` with code point ``cp``.

    UTF-8 is self-synchronizing, so a byte-sequence match of ``cp``'s encoding
    always starts on a code point boundary; ASCII is a plain byte scan, and
    for a longer literal one look into its set.
    """
    if ptr_is_null(t) != 0 or cp < 0:
        return 0
    if _type_of(t) != PY_TYPE_STR:
        # A str annotation admits a subclass instance: its __contains__
        # answers, and may raise (0 with the error set).
        item = py_chr_from_i64(cp)
        if ptr_is_null(item) != 0:
            return 0
        found: int = py_obj_contains(t, item)
        py_decref(item)
        return 1 if found > 0 else 0
    n: int = load_i64(t, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = ptr_add(t, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    if cp < 128:
        if (n > 16 and n <= _CHAR_SET_LONGEST and pcc_gc_counts_alone() != 0
                and (load_i32(t, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0):
            entry = ptr_add(
                global_addr("pcc_str_char_sets"),
                ((ptr_to_int(t) >> 4) & (_CHAR_SETS - 1)) * _CHAR_SET_BYTES,
            )
            if ptr_eq(load_ptr(entry, 0), t) == 0:
                _fill_char_set(entry, t, data, n)
            return load_i8(entry, 8 + cp)
        if ptr_is_null(_memchr(data, cp, n)) != 0:
            return 0
        return 1
    b0: int = 0
    b1: int = 0
    b2: int = 0
    b3: int = 0
    width: int = 0
    if cp < 0x800:
        b0 = 0xC0 | (cp >> 6)
        b1 = 0x80 | (cp & 63)
        width = 2
    elif cp < 0x10000:
        b0 = 0xE0 | (cp >> 12)
        b1 = 0x80 | ((cp >> 6) & 63)
        b2 = 0x80 | (cp & 63)
        width = 3
    else:
        b0 = 0xF0 | (cp >> 18)
        b1 = 0x80 | ((cp >> 12) & 63)
        b2 = 0x80 | ((cp >> 6) & 63)
        b3 = 0x80 | (cp & 63)
        width = 4
    while i + width <= n:
        if (
            (load_i8(data, i) & 255) == b0
            and (load_i8(data, i + 1) & 255) == b1
            and (width < 3 or (load_i8(data, i + 2) & 255) == b2)
            and (width < 4 or (load_i8(data, i + 3) & 255) == b3)
        ):
            return 1
        i = i + 1
    return 0


@c_abi_export("py_str_count")
def py_str_count(s, sub) -> int:
    return py_str_count_range(s, sub, null(), null())


@c_abi_export("py_str_count_range")
def py_str_count_range(s, sub, start, end) -> int:
    if ptr_is_null(s) != 0:
        return 0
    if ptr_is_null(sub) != 0:
        return 0
    cp_len: int = _str_cp_len(s)
    lo: int = _int_or_default(start, 0)
    hi: int = _int_or_default(end, cp_len)
    # Match CPython's empty-substring boundary: a start past len(s) returns
    # zero rather than the one match an already-clamped empty slice would have.
    if lo > cp_len:
        return 0
    if lo < 0:
        lo = lo + cp_len
        if lo < 0:
            lo = 0
    if hi < 0:
        hi = hi + cp_len
        if hi < 0:
            hi = 0
    elif hi > cp_len:
        hi = cp_len
    if hi < lo:
        return 0

    pn: int = load_i64(sub, PYSTROBJECT_BYTE_LEN_OFFSET)
    if pn == 0:
        return hi - lo + 1
    byte_lo: int = _utf8_byte_offset_for_codepoint(s, lo)
    byte_hi: int = _utf8_byte_offset_for_codepoint(s, hi)
    sdata = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    pdata = ptr_add(sub, PYSTROBJECT_DATA_OFFSET)
    count: int = 0
    i: int = byte_lo
    while i + pn <= byte_hi:
        # Compare pn bytes at sdata+i vs pdata.
        ok: int = 1
        k: int = 0
        while k < pn and ok == 1:
            ba: int = load_i8(sdata, i + k) & 0xFF
            bb: int = load_i8(pdata, k) & 0xFF
            if ba != bb:
                ok = 0
            k = k + 1
        if ok == 1:
            count = count + 1
            i = i + pn
        else:
            i = i + 1
    return count


@c_abi_export("pcc_compiler_ascii_text_bucket")
def pcc_compiler_ascii_text_bucket(s) -> int:
    """Exact ASCII projection of the compiler's 40-bit text polynomial.

    This is deliberately not Python's hash() or its cached hash word.
    Non-ASCII text (and any non-exact str) takes the compiler's original
    codepoint loop. A held exact str is immutable with the current
    nonmoving collector. This leaf does not allocate or retain its borrowed
    bytes; ordinary runtime loop safepoint polls are preserved.
    """
    if ptr_is_null(s) != 0 or is_tagged_int(s) != 0:
        return -1
    if load_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        return -1
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if n < 0:
        return -1
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    i: int = 0
    value: int = 0
    while i < n:
        ch: int = load_i8(data, i) & 255
        if ch >= 128:
            return -1
        value = (value * 131 + ch) & 1099511627775
        i = i + 1
    return value


@c_abi_export("py_str_hash")
def py_str_hash(s) -> int:
    if ptr_is_null(s) != 0:
        return 0
    cached: int = load_i64(s, PYSTROBJECT_HASH_OFFSET)
    if cached != -1:
        return cached
    h: int = -3750763034362895579
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    i: int = 0
    while i < n:
        b: int = load_i8(data, i) & 0xFF
        h = h ^ b
        h = h * 1099511628211
        i = i + 1
    if h == -1:
        h = -2
    store_i64(s, PYSTROBJECT_HASH_OFFSET, h)
    return h


def _list_append_str_range(lst, data, start: int, n: int) -> int:
    part = _str_from_range(ptr_add(data, start), n)
    if ptr_is_null(part) != 0:
        py_decref(lst)
        return -1
    pcc_list_append_new(lst, part)
    return 0


def _splitlines_append(lst, s, start: int, n: int) -> int:
    if n == load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET):
        # The only line, with its end or without one.
        _append_unchanged(lst, s)
        return 0
    return _list_append_str_range(lst, ptr_add(s, PYSTROBJECT_DATA_OFFSET), start, n)


def _str_splitlines_impl(s, keepends: int):
    if ptr_is_null(s) != 0:
        return null()
    out = py_list_new(4)
    if ptr_is_null(out) != 0:
        return null()
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    start: int = 0
    i: int = 0
    word_limit: int = byte_len - 8
    while i < byte_len:
        if i <= word_limit:
            # Every line boundary holds a byte outside 0x20..0x7F, so eight
            # bytes inside it hold none. The subtraction borrows only past a
            # byte below 0x20, whose own high bit it sets.
            word: int = load_i64(data, i)
            if ((word | (word - 2314885530818453536)) & -9187201950435737472) == 0:
                i = i + 8
                continue
        c: int = load_i8(data, i) & 0xFF
        width: int = 0
        if c == 13:
            width = 1
            # CRLF is one line boundary (and one preserved ending).
            if i + 1 < byte_len:
                if (load_i8(data, i + 1) & 0xFF) == 10:
                    width = 2
        elif c == 10 or c == 11 or c == 12 or (c >= 28 and c <= 30):
            width = 1
        elif c == 0xC2 and i + 1 < byte_len:
            # U+0085 NEXT LINE, not a generic whitespace test.
            if (load_i8(data, i + 1) & 0xFF) == 0x85:
                width = 2
        elif c == 0xE2 and i + 2 < byte_len:
            # U+2028 LINE SEPARATOR or U+2029 PARAGRAPH SEPARATOR.
            if (load_i8(data, i + 1) & 0xFF) == 0x80:
                last: int = load_i8(data, i + 2) & 0xFF
                if last == 0xA8 or last == 0xA9:
                    width = 3
        if width != 0:
            end: int = i
            after: int = i + width
            frag_end: int = end
            if keepends != 0:
                frag_end = after
            if _splitlines_append(out, s, start, frag_end - start) != 0:
                return null()
            i = after
            start = after
        else:
            i = i + 1
    if start < byte_len:
        if _splitlines_append(out, s, start, byte_len - start) != 0:
            return null()
    return out


@c_abi_export("py_str_splitlines_keepends")
def py_str_splitlines_keepends(s, keepends: int):
    real_keepends: int = 0
    if keepends != 0:
        real_keepends = 1
    return _str_splitlines_impl(s, real_keepends)


@c_abi_export("py_str_splitlines")
def py_str_splitlines(s):
    return _str_splitlines_impl(s, 0)


def _append_unchanged(lst, s) -> None:
    whole = py_str_unchanged(s)
    py_list_append(lst, whole)
    py_decref(whole)


def _str_split_whitespace(s, receiver, maxsplit: int):
    out = py_list_new(4)
    if ptr_is_null(out) != 0:
        return null()
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    i: int = 0
    while i < byte_len:
        i = _skip_utf8_ws(data, i, byte_len)
        if i >= byte_len:
            return out
        if maxsplit == 0:
            # The unsplit remainder is a slice, even if it spans the input.
            if _list_append_str_range(out, data, i, byte_len - i) != 0:
                return null()
            return out
        start: int = i
        i = _skip_utf8_word(data, i, byte_len)
        if start == 0 and i == byte_len and ptr_eq(s, receiver):
            _append_unchanged(out, s)
            return out
        if _list_append_str_range(out, data, start, i - start) != 0:
            return null()
        if maxsplit > 0:
            maxsplit = maxsplit - 1
    return out


def _skip_utf8_ws(data, i: int, n: int) -> int:
    """The first byte at or after ``i`` that does not start whitespace."""
    width: int = 1
    while i < n and width != 0:
        width = _utf8_ws_width(data, i, n)
        i = i + width
    return i


def _skip_utf8_word(data, i: int, n: int) -> int:
    """The first byte at or after ``i`` that starts whitespace."""
    while i < n and _utf8_ws_width(data, i, n) == 0:
        i = i + _utf8_non_ws_width(data, i, n)
    return i


def _fill_byte_count(pad: int, fillobj) -> int:
    # Total bytes for `pad` fill codepoints (fill default ' ' is 1 byte).
    if ptr_is_null(fillobj) != 0:
        return pad
    return pad * load_i64(fillobj, PYSTROBJECT_BYTE_LEN_OFFSET)


def _fill_pad(buf, pos: int, pad: int, fillobj) -> int:
    # Write `pad` fill codepoints into buf starting at pos; return new pos.
    if ptr_is_null(fillobj) != 0:
        p: int = 0
        while p < pad:
            store_i8(buf, pos, 32)  # ' '
            pos = pos + 1
            p = p + 1
        return pos
    fill_bytes: int = load_i64(fillobj, PYSTROBJECT_BYTE_LEN_OFFSET)
    fill_data = ptr_add(fillobj, PYSTROBJECT_DATA_OFFSET)
    q: int = 0
    while q < pad:
        b: int = 0
        while b < fill_bytes:
            store_i8(buf, pos, load_i8(fill_data, b))
            pos = pos + 1
            b = b + 1
        q = q + 1
    return pos


@c_abi_export("py_str_rjust")
def py_str_rjust(s, width: int, fillobj):
    n = py_str_len(s)
    if width <= n:
        return py_str_unchanged(s)
    pad: int = width - n
    s_bytes: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    s_data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    pad_bytes: int = _fill_byte_count(pad, fillobj)
    buf = py_mem_alloc(s_bytes + pad_bytes + 1)
    if ptr_is_null(buf) != 0:
        return null()
    pos: int = _fill_pad(buf, 0, pad, fillobj)
    k: int = 0
    while k < s_bytes:
        store_i8(buf, pos + k, load_i8(s_data, k))
        k = k + 1
    store_i8(buf, pos + s_bytes, 0)
    out = py_str_new(buf, pos + s_bytes)
    py_mem_free(buf)
    return out


@c_abi_export("py_str_ljust")
def py_str_ljust(s, width: int, fillobj):
    n = py_str_len(s)
    if width <= n:
        return py_str_unchanged(s)
    pad: int = width - n
    s_bytes: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    s_data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    pad_bytes: int = _fill_byte_count(pad, fillobj)
    buf = py_mem_alloc(s_bytes + pad_bytes + 1)
    if ptr_is_null(buf) != 0:
        return null()
    k: int = 0
    while k < s_bytes:
        store_i8(buf, k, load_i8(s_data, k))
        k = k + 1
    pos: int = _fill_pad(buf, s_bytes, pad, fillobj)
    store_i8(buf, pos, 0)
    out = py_str_new(buf, pos)
    py_mem_free(buf)
    return out


def _str_rsplit_whitespace_maxsplit(s, receiver, maxsplit: int):
    # Words separated by whitespace runs, split from the right. The leftmost
    # remainder keeps its leading whitespace, as in CPython.
    out = py_list_new(4)
    if ptr_is_null(out) != 0:
        return null()
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    i: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    splits: int = 0
    while i > 0:
        width: int = 1
        while i > 0 and width != 0:
            width = _utf8_ws_width_before(data, i)
            i = i - width
        if i > 0:
            if splits >= maxsplit:
                if _list_append_str_range(out, data, 0, i) != 0:
                    return null()
                i = 0
            else:
                end: int = i
                while i > 0 and _utf8_ws_width_before(data, i) == 0:
                    i = i - _utf8_char_width_before(data, i)
                if i == 0 and end == load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET) and ptr_eq(s, receiver):
                    _append_unchanged(out, s)
                    return out
                if _list_append_str_range(out, data, i, end - i) != 0:
                    return null()
                splits = splits + 1
    py_list_reverse(out)
    return out


def _split_unicode_kind(text) -> int:
    # A str subclass can itself appear in the result when the separator
    # requires wider code units. Only this observable shortcut needs the
    # 1/2/4-byte classification. UTF-8 lead bytes C4 and F0 start U+0100
    # and U+10000 respectively. Continuation bytes are below both.
    data = ptr_add(text, PYSTROBJECT_DATA_OFFSET)
    n: int = load_i64(text, PYSTROBJECT_BYTE_LEN_OFFSET)
    kind: int = 1
    i: int = 0
    while i < n:
        byte: int = load_i8(data, i) & 0xFF
        if byte >= 0xF0:
            return 4
        if byte >= 0xC4:
            kind = 2
        i = i + 1
    return kind


def _str_split_literal(s, receiver, sep, maxsplit: int, reverse: int):
    """Split on a validated nonempty separator within the remaining byte range."""
    out = py_list_new(4)
    if ptr_is_null(out) != 0:
        return null()
    if ptr_eq(s, receiver) == 0:
        if py_str_len(sep) > py_str_len(s) or _split_unicode_kind(sep) > _split_unicode_kind(s):
            py_list_append(out, receiver)
            return out
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    sep_data = ptr_add(sep, PYSTROBJECT_DATA_OFFSET)
    width: int = load_i64(sep, PYSTROBJECT_BYTE_LEN_OFFSET)
    lo: int = 0
    hi: int = n
    # Each cut removes the whole separator from [lo, hi). A negative
    # limit is unlimited. Allocate only for parts we actually find.
    while maxsplit != 0 and hi - lo >= width:
        if reverse != 0:
            cut: int = _byte_rfind(data, hi, sep_data, width)
            if cut < 0:
                break
            if _list_append_str_range(out, data, cut + width, hi - cut - width) != 0:
                return null()
            hi = cut
        else:
            offset: int = _byte_find(ptr_add(data, lo), hi - lo, sep_data, width)
            if offset < 0:
                break
            if _list_append_str_range(out, data, lo, offset) != 0:
                return null()
            lo = lo + offset + width
        if maxsplit > 0:
            maxsplit = maxsplit - 1
    if lo == 0 and hi == n and ptr_eq(s, receiver):
        _append_unchanged(out, s)
        return out
    if _list_append_str_range(out, data, lo, hi - lo) != 0:
        return null()
    if reverse != 0:
        py_list_reverse(out)
    return out


def _str_split_with_receiver(s, receiver, sep, maxsplit: int, reverse: int):
    if _is_none_or_null(sep) != 0:
        if reverse != 0 and maxsplit >= 0:
            return _str_rsplit_whitespace_maxsplit(s, receiver, maxsplit)
        return _str_split_whitespace(s, receiver, maxsplit)
    text = py_str_payload(sep)
    if ptr_is_null(text) != 0:
        py_raise_type_named_error(cstr("must be str or None, not "), sep, cstr(""))
        return null()
    if load_i64(text, PYSTROBJECT_BYTE_LEN_OFFSET) == 0:
        return _member_value_error(cstr("empty separator"))
    return _str_split_literal(s, receiver, text, maxsplit, reverse)


@c_abi_export("py_str_rsplit_maxsplit")
def py_str_rsplit_maxsplit(s, sep, maxsplit: int):
    if ptr_is_null(s) != 0:
        return null()
    return _str_split_with_receiver(s, s, sep, maxsplit, 1)


@c_abi_export("py_str_center")
def py_str_center(s, width: int, fillobj):
    n = py_str_len(s)
    if width <= n:
        return py_str_unchanged(s)
    marg: int = width - n
    left: int = marg // 2 + (marg & width & 1)  # CPython center split
    right: int = marg - left
    s_bytes: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    s_data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    pad_l: int = _fill_byte_count(left, fillobj)
    pad_r: int = _fill_byte_count(right, fillobj)
    buf = py_mem_alloc(s_bytes + pad_l + pad_r + 1)
    if ptr_is_null(buf) != 0:
        return null()
    pos: int = _fill_pad(buf, 0, left, fillobj)
    k: int = 0
    while k < s_bytes:
        store_i8(buf, pos + k, load_i8(s_data, k))
        k = k + 1
    pos = pos + s_bytes
    pos = _fill_pad(buf, pos, right, fillobj)
    store_i8(buf, pos, 0)
    out = py_str_new(buf, pos)
    py_mem_free(buf)
    return out


@c_abi_export("py_str_zfill")
def py_str_zfill(s, width: int):
    n = py_str_len(s)
    if width <= n:
        return py_str_unchanged(s)
    pad: int = width - n
    s_bytes: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    s_data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    sign: int = 0
    if s_bytes > 0:
        c0: int = load_i8(s_data, 0) & 0xFF
        if c0 == 43 or c0 == 45:  # leading '+' or '-'
            sign = 1
    buf = py_mem_alloc(s_bytes + pad + 1)
    if ptr_is_null(buf) != 0:
        return null()
    pos: int = 0
    if sign != 0:
        store_i8(buf, 0, load_i8(s_data, 0))
        pos = 1
    z: int = 0
    while z < pad:
        store_i8(buf, pos, 48)  # '0'
        pos = pos + 1
        z = z + 1
    k: int = sign
    while k < s_bytes:
        store_i8(buf, pos, load_i8(s_data, k))
        pos = pos + 1
        k = k + 1
    store_i8(buf, pos, 0)
    out = py_str_new(buf, pos)
    py_mem_free(buf)
    return out


@c_abi_export("py_str_expandtabs")
def py_str_expandtabs(s, tabsize: int):
    # str.expandtabs(tabsize): '\t' -> spaces up to the next tabsize column
    # boundary; '\n'/'\r' reset the column. A character is one column, whatever
    # its width in UTF-8.
    if ptr_is_null(s) != 0:
        return null()
    s_bytes: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    s_data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    if ptr_is_null(_memchr(s_data, 9, s_bytes)) != 0:
        return py_str_unchanged(s)
    mult: int = 1
    if tabsize > 1:
        mult = tabsize
    buf = py_mem_alloc(s_bytes * mult + 1)
    if ptr_is_null(buf) != 0:
        return null()
    pos: int = 0
    col: int = 0
    i: int = 0
    while i < s_bytes:
        c: int = load_i8(s_data, i) & 0xFF
        if c == 9:  # '\t'
            if tabsize > 0:
                spaces: int = tabsize - (col % tabsize)
                k: int = 0
                while k < spaces:
                    store_i8(buf, pos, 32)  # ' '
                    pos = pos + 1
                    k = k + 1
                col = col + spaces
        elif c == 10 or c == 13:  # '\n' or '\r'
            store_i8(buf, pos, c)
            pos = pos + 1
            col = 0
        else:
            store_i8(buf, pos, c)
            pos = pos + 1
            if (c & 192) != 128:  # not a UTF-8 continuation byte
                col = col + 1
        i = i + 1
    store_i8(buf, pos, 0)
    out = py_str_new(buf, pos)
    py_mem_free(buf)
    return out


# PY_EXC_LOOKUPERROR: KeyError and IndexError are its subclasses.
_EXC_LOOKUP_ERROR = 13


def _utf8_codepoint_width(codepoint: int) -> int:
    if codepoint <= 127:
        return 1
    if codepoint <= 2047:
        return 2
    if codepoint <= 65535:
        return 3
    return 4


def _utf8_store_codepoint(buf, pos: int, codepoint: int) -> int:
    # Generalized UTF-8, as py_chr_from_i64 stores it (lone surrogates too).
    if codepoint <= 127:
        store_i8(buf, pos, codepoint)
        return 1
    if codepoint <= 2047:
        store_i8(buf, pos, 192 | (codepoint >> 6))
        store_i8(buf, pos + 1, 128 | (codepoint & 63))
        return 2
    if codepoint <= 65535:
        store_i8(buf, pos, 224 | (codepoint >> 12))
        store_i8(buf, pos + 1, 128 | ((codepoint >> 6) & 63))
        store_i8(buf, pos + 2, 128 | (codepoint & 63))
        return 3
    store_i8(buf, pos, 240 | (codepoint >> 18))
    store_i8(buf, pos + 1, 128 | ((codepoint >> 12) & 63))
    store_i8(buf, pos + 2, 128 | ((codepoint >> 6) & 63))
    store_i8(buf, pos + 3, 128 | (codepoint & 63))
    return 4


def _translate_grow(buf, used: int, capacity: int):
    # A buffer of ``capacity`` bytes holding the first ``used`` bytes of buf.
    # buf is freed only when the new buffer exists.
    out = py_mem_alloc(capacity)
    if ptr_is_null(out) != 0:
        return null()
    memmove(out, buf, used)
    py_mem_free(buf)
    return out


@c_abi_export("py_str_translate")
def py_str_translate(s, table):
    # str.translate(table), as CPython: each code point is looked up once
    # with table[ord(ch)]. A LookupError keeps the character, None deletes
    # it, a str or an int in range(0x110000) replaces it, and any other
    # result is a TypeError. An exact dict is read without raising a
    # KeyError for each character it does not map.
    if ptr_is_null(s) != 0:
        return null()
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    none = global_load_ptr("py_None")
    exact_dict: int = 0
    if _type_of(table) == PY_TYPE_DICT:
        exact_dict = 1
    capacity: int = byte_len + 1
    buf = py_mem_alloc(capacity)
    if ptr_is_null(buf) != 0:
        return null()
    used: int = 0
    offset: int = 0
    while offset < byte_len:
        width: int = _utf8_codepoint_byte_len(s, offset)
        key = py_int_from_i64(_utf8_ord_at_byte(s, offset))
        value = null()
        if exact_dict != 0:
            value = py_dict_get(table, key)
        else:
            value = py_obj_subscript(table, key)
        py_decref(key)
        source = ptr_add(data, offset)
        need: int = width
        mapped: int = -1
        if ptr_is_null(value) != 0:
            if py_err_occurred() != 0:
                if py_exc_matches(py_current_exception(),
                                  py_exc_builtin_class(_EXC_LOOKUP_ERROR)) == 0:
                    py_mem_free(buf)
                    return null()
                py_clear_exception()
        elif ptr_eq(value, none) != 0:
            need = 0
        else:
            text = py_str_payload(value)
            if ptr_is_null(text) == 0:
                source = ptr_add(text, PYSTROBJECT_DATA_OFFSET)
                need = load_i64(text, PYSTROBJECT_BYTE_LEN_OFFSET)
            else:
                tag: int = _type_of(value)
                if tag == PY_TYPE_INT:
                    mapped = py_int_value_i64(value)
                elif tag == PY_TYPE_BOOL:
                    mapped = 0
                    if ptr_eq(value, global_load_ptr("py_True")) != 0:
                        mapped = 1
                else:
                    py_decref(value)
                    py_mem_free(buf)
                    py_raise_owned(py_exc_new(3, cstr("character mapping must return integer, None or str")))
                    return null()
                if mapped < 0 or mapped > 1114111:
                    py_decref(value)
                    py_mem_free(buf)
                    py_raise_owned(py_exc_new(2, cstr("character mapping must be in range(0x110000)")))
                    return null()
                need = _utf8_codepoint_width(mapped)
        if used + need + 1 > capacity:
            capacity = (used + need + 1) * 2
            grown = _translate_grow(buf, used, capacity)
            if ptr_is_null(grown) != 0:
                if ptr_is_null(value) == 0:
                    py_decref(value)
                py_mem_free(buf)
                return null()
            buf = grown
        if mapped >= 0:
            used = used + _utf8_store_codepoint(buf, used, mapped)
        else:
            memmove(ptr_add(buf, used), source, need)
            used = used + need
        if ptr_is_null(value) == 0:
            py_decref(value)
        offset = offset + width
    store_i8(buf, used, 0)
    out = py_str_new(buf, used)
    py_mem_free(buf)
    return out


def _maketrans_text(value, prefix):
    # Borrowed str payload of a maketrans argument, or NULL with CPython's
    # TypeError.
    text = py_str_payload(value)
    if ptr_is_null(text) != 0:
        py_raise_argument_error(prefix, value)
    return text


def _maketrans_from_dict(x):
    # str.maketrans(dict): one-character str keys become their ordinals,
    # int keys stay, and every value is kept.
    if _type_of(x) != PY_TYPE_DICT:
        py_raise_owned(py_exc_new(3, cstr("if you give only one argument to maketrans it must be a dict")))
        return null()
    items = py_dict_items(x)
    if ptr_is_null(items) != 0:
        return null()
    d = py_dict_new()
    if ptr_is_null(d) != 0:
        py_decref(items)
        return null()
    count: int = py_list_len(items)
    i: int = 0
    while i < count:
        pair = py_list_get(items, i)
        key = py_tuple_get(pair, 0)
        value = py_tuple_get(pair, 1)
        py_decref(pair)
        mapped = null()
        text = py_str_payload(key)
        if ptr_is_null(text) == 0:
            if _str_cp_len(text) == 1:
                mapped = py_int_from_i64(_utf8_ord_at_byte(text, 0))
            else:
                py_raise_owned(py_exc_new(2, cstr("string keys in translatetable must be of length 1")))
        elif _type_of(key) == PY_TYPE_INT or _type_of(key) == PY_TYPE_BOOL:
            py_incref(key)
            mapped = key
        else:
            # CPython's message, including its missing space.
            py_raise_owned(py_exc_new(3, cstr("keys in translate table mustbe strings or integers")))
        if ptr_is_null(mapped) == 0:
            py_dict_set(d, mapped, value)
            py_decref(mapped)
        py_decref(key)
        py_decref(value)
        if ptr_is_null(mapped) != 0:
            py_decref(items)
            py_decref(d)
            return null()
        i = i + 1
    py_decref(items)
    return d


def _str_maketrans(nargs: int, x, y, z):
    # str.maketrans(x[, y[, z]]) as CPython: argument 2 and 3 types are
    # checked first, then x; x and y map code point to code point and every
    # code point of z maps to None.
    if nargs == 1:
        return _maketrans_from_dict(x)
    to_text = _maketrans_text(y, cstr("maketrans() argument 2 must be str, not "))
    if ptr_is_null(to_text) != 0:
        return null()
    delete_text = null()
    if nargs == 3:
        delete_text = _maketrans_text(z, cstr("maketrans() argument 3 must be str, not "))
        if ptr_is_null(delete_text) != 0:
            return null()
    from_text = py_str_payload(x)
    if ptr_is_null(from_text) != 0:
        py_raise_owned(py_exc_new(3, cstr("first maketrans argument must be a string if there is a second argument")))
        return null()
    if _str_cp_len(from_text) != _str_cp_len(to_text):
        py_raise_owned(py_exc_new(2, cstr("the first two maketrans arguments must have equal length")))
        return null()
    d = py_dict_new()
    if ptr_is_null(d) != 0:
        return null()
    from_len: int = load_i64(from_text, PYSTROBJECT_BYTE_LEN_OFFSET)
    from_offset: int = 0
    to_offset: int = 0
    while from_offset < from_len:
        k = py_int_from_i64(_utf8_ord_at_byte(from_text, from_offset))
        v = py_int_from_i64(_utf8_ord_at_byte(to_text, to_offset))
        py_dict_set(d, k, v)
        py_decref(k)
        py_decref(v)
        from_offset = from_offset + _utf8_codepoint_byte_len(from_text, from_offset)
        to_offset = to_offset + _utf8_codepoint_byte_len(to_text, to_offset)
    if ptr_is_null(delete_text) == 0:
        none = global_load_ptr("py_None")
        delete_len: int = load_i64(delete_text, PYSTROBJECT_BYTE_LEN_OFFSET)
        delete_offset: int = 0
        while delete_offset < delete_len:
            k2 = py_int_from_i64(_utf8_ord_at_byte(delete_text, delete_offset))
            py_dict_set(d, k2, none)
            py_decref(k2)
            delete_offset = delete_offset + _utf8_codepoint_byte_len(delete_text, delete_offset)
    return d


@c_abi_export("py_str_maketrans1")
def py_str_maketrans1(x):
    return _str_maketrans(1, x, null(), null())


@c_abi_export("py_str_maketrans")
def py_str_maketrans(x, y):
    return _str_maketrans(2, x, y, null())


@c_abi_export("py_str_maketrans3")
def py_str_maketrans3(x, y, z):
    return _str_maketrans(3, x, y, z)


@c_abi_export("py_str_maketrans_member")
def py_str_maketrans_member(args):
    """str.maketrans for its bound argument tuple (py_str_member_signature)."""
    absent = global_load_ptr("py_NotImplemented")
    y = _member_arg(args, 1)
    z = _member_arg(args, 2)
    nargs: int = 3
    if ptr_eq(y, absent) != 0:
        nargs = 1
    elif ptr_eq(z, absent) != 0:
        nargs = 2
    return _str_maketrans(nargs, _member_arg(args, 0), y, z)


@c_abi_export("py_str_removeprefix")
def py_str_removeprefix(s, prefix):
    if ptr_is_null(s) != 0:
        return null()
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    p_data = ptr_add(prefix, PYSTROBJECT_DATA_OFFSET)
    p_len: int = load_i64(prefix, PYSTROBJECT_BYTE_LEN_OFFSET)
    if p_len > 0 and p_len <= byte_len and _bytes_eq(data, p_data, p_len) != 0:
        return _str_from_range(ptr_add(data, p_len), byte_len - p_len)
    return py_str_unchanged(s)


@c_abi_export("py_str_removesuffix")
def py_str_removesuffix(s, suffix):
    if ptr_is_null(s) != 0:
        return null()
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    suf_data = ptr_add(suffix, PYSTROBJECT_DATA_OFFSET)
    suf_len: int = load_i64(suffix, PYSTROBJECT_BYTE_LEN_OFFSET)
    if (
        suf_len > 0
        and suf_len <= byte_len
        and _bytes_eq(ptr_add(data, byte_len - suf_len), suf_data, suf_len) != 0
    ):
        return _str_from_range(data, byte_len - suf_len)
    return py_str_unchanged(s)


@c_abi_export("py_str_partition")
def py_str_partition(s, sep):
    # (before, sep, after) on first occurrence; (s, "", "") if not found.
    # Byte-level: sep boundaries fall on codepoint boundaries for valid UTF-8.
    if ptr_is_null(s) != 0:
        return null()
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    sep_data = ptr_add(sep, PYSTROBJECT_DATA_OFFSET)
    sep_len: int = load_i64(sep, PYSTROBJECT_BYTE_LEN_OFFSET)
    found: int = -1
    if sep_len > 0:
        found = _byte_find(data, byte_len, sep_data, sep_len)
    t = py_tuple_new(3)
    if ptr_is_null(t) != 0:
        return null()
    if found < 0:
        whole = py_str_unchanged(s)
        py_tuple_set_item(t, 0, whole)
        py_decref(whole)
        e1 = _str_from_range(data, 0)
        py_tuple_set_item(t, 1, e1)
        py_decref(e1)
        e2 = _str_from_range(data, 0)
        py_tuple_set_item(t, 2, e2)
        py_decref(e2)
    else:
        before = _str_from_range(data, found)
        py_tuple_set_item(t, 0, before)
        py_decref(before)
        middle = py_str_unchanged(sep)
        py_tuple_set_item(t, 1, middle)
        py_decref(middle)
        after = _str_from_range(
            ptr_add(data, found + sep_len), byte_len - found - sep_len
        )
        py_tuple_set_item(t, 2, after)
        py_decref(after)
    return t


@c_abi_export("py_str_rpartition")
def py_str_rpartition(s, sep):
    # (before, sep, after) on the LAST occurrence; ("", "", s) if not found
    # (rpartition puts the original at the END, unlike partition). No break:
    # loop while found < 0.
    if ptr_is_null(s) != 0:
        return null()
    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    byte_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    sep_data = ptr_add(sep, PYSTROBJECT_DATA_OFFSET)
    sep_len: int = load_i64(sep, PYSTROBJECT_BYTE_LEN_OFFSET)
    found: int = -1
    if sep_len > 0:
        found = _byte_rfind(data, byte_len, sep_data, sep_len)
    t = py_tuple_new(3)
    if ptr_is_null(t) != 0:
        return null()
    if found < 0:
        e0 = _str_from_range(data, 0)
        py_tuple_set_item(t, 0, e0)
        py_decref(e0)
        e1 = _str_from_range(data, 0)
        py_tuple_set_item(t, 1, e1)
        py_decref(e1)
        whole = py_str_unchanged(s)
        py_tuple_set_item(t, 2, whole)  # original at the END
        py_decref(whole)
    else:
        before = _str_from_range(data, found)
        py_tuple_set_item(t, 0, before)
        py_decref(before)
        middle = py_str_unchanged(sep)
        py_tuple_set_item(t, 1, middle)
        py_decref(middle)
        after = _str_from_range(
            ptr_add(data, found + sep_len), byte_len - found - sep_len
        )
        py_tuple_set_item(t, 2, after)
        py_decref(after)
    return t


@c_abi_export("py_str_split")
def py_str_split(s, sep):
    if ptr_is_null(s) != 0:
        return null()
    if _type_of(s) != PY_TYPE_STR:
        # dyn-receiver .split fast path can reach non-str objects
        # (e.g. re.Pattern); dispatch generically instead of casting.
        # getattr + call (not py_obj_call_method1, which prepends the
        # receiver and breaks instance-dict function attributes)
        method = py_obj_getattr(s, cstr("split"))
        if ptr_is_null(method) != 0:
            return null()
        args = py_tuple_new(1)
        if ptr_is_null(args) != 0:
            py_decref(method)
            return null()
        if _is_none_or_null(sep) != 0:
            py_tuple_set_item(args, 0, global_load_ptr("py_None"))
        else:
            py_tuple_set_item(args, 0, sep)
        out = py_obj_call(method, args, null())
        py_decref(method)
        py_decref(args)
        return out
    return _str_split_with_receiver(s, s, sep, -1, 0)


@c_abi_export("py_str_split_maxsplit")
def py_str_split_maxsplit(s, sep, maxsplit: int):
    if ptr_is_null(s) != 0:
        return null()
    if _type_of(s) != PY_TYPE_STR:
        # generic dispatch for non-str receivers (see py_str_split)
        method = py_obj_getattr(s, cstr("split"))
        if ptr_is_null(method) != 0:
            return null()
        args = py_tuple_new(2)
        if ptr_is_null(args) != 0:
            py_decref(method)
            return null()
        ms = py_int_from_i64(maxsplit)
        if ptr_is_null(ms) != 0:
            py_decref(method)
            py_decref(args)
            return null()
        if _is_none_or_null(sep) != 0:
            py_tuple_set_item(args, 0, global_load_ptr("py_None"))
        else:
            py_tuple_set_item(args, 0, sep)
        py_tuple_set_item(args, 1, ms)
        py_decref(ms)
        out = py_obj_call(method, args, null())
        py_decref(method)
        py_decref(args)
        return out
    return _str_split_with_receiver(s, s, sep, maxsplit, 0)


def _join_item_type_error(index: int, item) -> None:
    """CPython's TypeError for a join item that is not a str."""
    message = stack_alloc(320)
    prefix = cstr("sequence item ")
    at: int = 0
    while load_i8(prefix, at) != 0:
        store_i8(message, at, load_i8(prefix, at))
        at = at + 1
    digits = stack_alloc(24)
    count: int = 0
    value: int = index
    if value == 0:
        store_i8(digits, 0, 48)
        count = 1
    while value > 0:
        store_i8(digits, count, 48 + value % 10)
        value = value // 10
        count = count + 1
    while count > 0:
        count = count - 1
        store_i8(message, at, load_i8(digits, count))
        at = at + 1
    middle = cstr(": expected str instance, ")
    k: int = 0
    while load_i8(middle, k) != 0:
        store_i8(message, at, load_i8(middle, k))
        at = at + 1
        k = k + 1
    name = py_obj_type_name(item)
    if ptr_is_null(name) == 0:
        name_len: int = load_i64(name, PYSTROBJECT_BYTE_LEN_OFFSET)
        if name_len > 240:
            name_len = 240
        memmove(ptr_add(message, at), ptr_add(name, PYSTROBJECT_DATA_OFFSET), name_len)
        at = at + name_len
        py_decref(name)
    suffix = cstr(" found")
    k = 0
    while load_i8(suffix, k) != 0:
        store_i8(message, at, load_i8(suffix, k))
        at = at + 1
        k = k + 1
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(3, message))  # 3 == PY_EXC_TYPEERROR


def _str_join_iterable(sep, iterable):
    """sep.join(iterable) for anything but an exact list or tuple."""
    source = py_list_loop_source(iterable)
    if ptr_is_null(source) != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) != 0:
            py_clear_exception()
            py_raise_owned(py_exc_new(3, cstr("can only join an iterable")))
        return null()
    items = py_list_items_source(source)
    py_decref(source)
    if ptr_is_null(items) != 0:
        return null()
    result = py_str_join(sep, items)
    py_decref(items)
    return result


def _str_join_payloads(sep, sequence):
    """sep.join(sequence) when an item is a str subclass instance: CPython
    joins the value each item holds. The values are collected into a new
    list of exact strs, which joins by the ordinary path; an item that is
    not a str raises the usual TypeError."""
    is_list: int = 1 if _type_of(sequence) == PY_TYPE_LIST else 0
    values = py_list_new(0)
    if ptr_is_null(values) != 0:
        return null()
    length: int = py_list_len(sequence) if is_list != 0 else py_tuple_len(sequence)
    i: int = 0
    while i < length:
        item = py_list_get(sequence, i) if is_list != 0 else py_tuple_get(sequence, i)
        if ptr_is_null(item) != 0:
            if py_err_occurred() != 0:
                py_decref(values)
                return null()
            # A list that shrank meanwhile joins the items it still has.
            break
        text = py_str_payload(item)
        if ptr_is_null(text) != 0:
            _join_item_type_error(i, item)
            py_decref(item)
            py_decref(values)
            return null()
        py_list_append(values, text)
        py_decref(item)
        if py_err_occurred() != 0:
            py_decref(values)
            return null()
        i = i + 1
    result = py_str_join(sep, values)
    py_decref(values)
    return result


def _str_join_list_size_locked(sep_len: int, lst, length_slot) -> int:
    """Byte length of sep.join(lst) under the list's lock, or -1 if an item
    is not an exact str. Stores the item count in length_slot.

    A list item is a tagged int or a valid object, so its header tag is read
    directly, without a provenance probe per item. An item that is not a str
    returns -2 - its index; -1 means an overflowing length."""
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    store_i64(length_slot, 0, length)
    items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
    total: int = 0
    i: int = 0
    while i < length:
        e = pcc_gc_load_ptr(lst, ptr_add(items, i * 8))
        if ptr_is_null(e) != 0 or is_tagged_int(e) != 0:
            return -2 - i
        if load_i32(e, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
            return -2 - i
        if i > 0:
            if total > 9223372036854775807 - sep_len:
                return -1
            total = total + sep_len
        elem_len: int = load_i64(e, PYSTROBJECT_BYTE_LEN_OFFSET)
        if elem_len < 0 or total > 9223372036854775807 - elem_len:
            return -1
        total = total + elem_len
        i = i + 1
    return total


def _str_join_list(sep, sep_len: int, lst):
    """sep.join(lst) for a list another mutator may change meanwhile.

    The items are read under the list's lock (pcc_list_lock), where a
    replaced or removed item cannot be released. The result is sized under the lock, allocated
    outside it, then sized again and copied in one transaction: a list that
    changed size in between is joined again, so the copy never outgrows the
    allocation.
    """
    length_slot = stack_alloc(8)
    while True:
        locked = lst
        pcc_list_lock(locked)
        total: int = _str_join_list_size_locked(sep_len, lst, length_slot)
        pcc_list_unlock(locked)
        if total <= -2:
            # Raise for the item still there; a str in its place joins again.
            bad = py_list_get(lst, -2 - total)
            if ptr_is_null(bad) == 0 and (is_tagged_int(bad) != 0 or
                    load_i32(bad, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR):
                if ptr_is_null(py_str_payload(bad)) == 0:
                    py_decref(bad)
                    return _str_join_payloads(sep, lst)
                _join_item_type_error(-2 - total, bad)
                py_decref(bad)
                return null()
            if ptr_is_null(bad) == 0:
                py_decref(bad)
            total = -1
            continue
        if total < 0:
            return null()
        length: int = load_i64(length_slot, 0)
        if length == 0:
            return py_str_new(null(), 0)
        if length == 1:
            only = py_list_get(lst, 0)
            if ptr_is_null(only) == 0:
                if is_tagged_int(only) == 0 and load_i32(only, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
                    whole = py_str_unchanged(only)
                    py_decref(only)
                    return whole
                py_decref(only)
            continue
        out = _str_alloc(total)
        if ptr_is_null(out) != 0:
            return null()
        # The allocation may run a relocating collector.
        sep = sep
        lst = lst
        locked = lst
        pcc_list_lock(locked)
        if (_str_join_list_size_locked(sep_len, lst, length_slot) == total
                and load_i64(length_slot, 0) == length):
            out_data = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
            sep_data = ptr_add(sep, PYSTROBJECT_DATA_OFFSET)
            items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)
            off: int = 0
            i: int = 0
            while i < length:
                e = pcc_gc_load_ptr(lst, ptr_add(items, i * 8))
                if i > 0 and sep_len > 0:
                    memmove(ptr_add(out_data, off), sep_data, sep_len)
                    off = off + sep_len
                elem_len: int = load_i64(e, PYSTROBJECT_BYTE_LEN_OFFSET)
                if elem_len > 0:
                    memmove(ptr_add(out_data, off), ptr_add(e, PYSTROBJECT_DATA_OFFSET), elem_len)
                    off = off + elem_len
                i = i + 1
            pcc_list_unlock(locked)
            return out
        pcc_list_unlock(locked)
        py_decref(out)


@c_abi_export("py_str_join")
def py_str_join(sep, lst):
    if ptr_is_null(sep) != 0:
        return null()
    if ptr_is_null(lst) != 0:
        return null()
    sep = sep
    lst = lst
    if _type_of(sep) != PY_TYPE_STR:
        return null()
    sequence_tag: int = _type_of(lst)
    if sequence_tag != PY_TYPE_LIST and sequence_tag != PY_TYPE_TUPLE:
        return _str_join_iterable(sep, lst)
    length: int = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)
    if sequence_tag == PY_TYPE_TUPLE:
        length = load_i64(lst, PYTUPLEOBJECT_LEN_OFFSET)
    if length == 0:
        return py_str_new(null(), 0)

    sep_len: int = load_i64(sep, PYSTROBJECT_BYTE_LEN_OFFSET)
    if sep_len < 0:
        return null()
    if sequence_tag == PY_TYPE_LIST:
        return _str_join_list(sep, sep_len, lst)
    # A tuple's items never change: size, allocate, then copy.
    items = ptr_add(lst, PYTUPLEOBJECT_ITEMS_OFFSET)
    total: int = 0
    i: int = 0
    while i < length:
        e = pcc_gc_load_ptr(lst, ptr_add(items, i * 8))
        if ptr_is_null(e) != 0:
            return null()
        tag: int = _type_of(e)
        if tag != PY_TYPE_STR:
            if ptr_is_null(py_str_payload(e)) == 0:
                return _str_join_payloads(sep, lst)
            _join_item_type_error(i, e)
            return null()
        if i > 0:
            if total > 9223372036854775807 - sep_len:
                return null()
            total = total + sep_len
        elem_len: int = load_i64(e, PYSTROBJECT_BYTE_LEN_OFFSET)
        if elem_len < 0:
            return null()
        if total > 9223372036854775807 - elem_len:
            return null()
        total = total + elem_len
        i = i + 1
    if length == 1:
        return py_str_unchanged(pcc_gc_load_ptr(lst, items))

    out = _str_alloc(total)
    if ptr_is_null(out) != 0:
        return null()

    # Result allocation may run a relocating collector.  Do not reuse the
    # pre-allocation object or item pointers while copying the payload.
    sep = sep
    lst = lst
    items = ptr_add(lst, PYTUPLEOBJECT_ITEMS_OFFSET)
    out_data = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    sep_data = ptr_add(sep, PYSTROBJECT_DATA_OFFSET)
    off: int = 0
    i = 0
    while i < length:
        e = pcc_gc_load_ptr(lst, ptr_add(items, i * 8))
        if i > 0 and sep_len > 0:
            memmove(ptr_add(out_data, off), sep_data, sep_len)
            off = off + sep_len
        elem_len = load_i64(e, PYSTROBJECT_BYTE_LEN_OFFSET)
        if elem_len > 0:
            memmove(ptr_add(out_data, off), ptr_add(e, PYSTROBJECT_DATA_OFFSET), elem_len)
            off = off + elem_len
        i = i + 1
    return out


def _py_str_interleave(data, s_len: int, new_data, new_len: int, places: int):
    """The text with the other one before each character and at the end, NEW:
    ``str.replace`` of the empty string. At most ``places`` copies, no limit
    when negative."""
    ends: int = 1
    at: int = 0
    while at < s_len:
        # Every byte but a UTF-8 continuation byte starts a character.
        if (load_i8(data, at) & 0xC0) != 0x80:
            ends = ends + 1
        at = at + 1
    if places < 0 or places > ends:
        places = ends
    if new_len > 0 and places > (9223372036854775766 - s_len) // new_len:
        py_raise_owned(py_exc_new(15, cstr("replace string is too long")))
        return null()
    out = _str_alloc(s_len + places * new_len)
    if ptr_is_null(out) != 0:
        return null()
    target = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    write: int = 0
    read: int = 0
    while places > 0:
        memmove(ptr_add(target, write), new_data, new_len)
        write = write + new_len
        places = places - 1
        if read < s_len:
            width: int = 1
            while read + width < s_len and (load_i8(data, read + width) & 0xC0) == 0x80:
                width = width + 1
            memmove(ptr_add(target, write), ptr_add(data, read), width)
            write = write + width
            read = read + width
    if read < s_len:
        memmove(ptr_add(target, write), ptr_add(data, read), s_len - read)
    return out


def _py_str_replace_impl(s, old, new_value, maxreplace: int):
    if ptr_is_null(s) != 0:
        return null()
    if ptr_is_null(old) != 0:
        return null()
    if ptr_is_null(new_value) != 0:
        return null()

    data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
    old_data = ptr_add(old, PYSTROBJECT_DATA_OFFSET)
    new_data = ptr_add(new_value, PYSTROBJECT_DATA_OFFSET)
    s_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    old_len: int = load_i64(old, PYSTROBJECT_BYTE_LEN_OFFSET)
    new_len: int = load_i64(new_value, PYSTROBJECT_BYTE_LEN_OFFSET)

    if maxreplace == 0:
        return py_str_unchanged(s)
    if old_len == 0:
        return _py_str_interleave(data, s_len, new_data, new_len, maxreplace)
    first: int = _byte_find(data, s_len, old_data, old_len)
    if first < 0:
        return py_str_unchanged(s)
    matches: int = 1
    read: int = first + old_len
    found: int = 0
    while found >= 0 and matches != maxreplace:
        found = _byte_find(ptr_add(data, read), s_len - read, old_data, old_len)
        if found >= 0:
            matches = matches + 1
            read = read + found + old_len

    total: int = s_len + ((new_len - old_len) * matches)
    if total < 0:
        return null()
    out = _str_alloc(total)
    if ptr_is_null(out) != 0:
        return null()
    dst = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
    read = 0
    write: int = 0
    found = first
    while matches > 0:
        memmove(ptr_add(dst, write), ptr_add(data, read), found)
        memmove(ptr_add(dst, write + found), new_data, new_len)
        write = write + found + new_len
        read = read + found + old_len
        matches = matches - 1
        if matches > 0:
            found = _byte_find(ptr_add(data, read), s_len - read, old_data, old_len)
    memmove(ptr_add(dst, write), ptr_add(data, read), s_len - read)
    return out


@c_abi_export("py_str_replace")
def py_str_replace(s, old, new_value):
    return _py_str_replace_impl(s, old, new_value, -1)


@c_abi_export("py_str_replace_count")
def py_str_replace_count(s, old, new_value, maxreplace: int):
    return _py_str_replace_impl(s, old, new_value, maxreplace)


# ---- str methods as members of the str type -------------------------------
# py_class._str_type_fill installs one native function per operation below in
# the str type object's namespace. The native function binder binds each call
# to the method's CPython signature (py_str_member_signature), so getattr,
# bound methods, ``str.upper(s)``, str subclasses and receivers of unknown
# static type reach the helpers the compiler's own str routes call.
# Operations 0-4 (count, startswith, endswith, find, __len__) keep their
# positional descriptors in py_class.
_STR_MEMBER_UPPER = 5
_STR_MEMBER_LOWER = 6
_STR_MEMBER_CAPITALIZE = 7
_STR_MEMBER_SWAPCASE = 8
_STR_MEMBER_TITLE = 9
_STR_MEMBER_CASEFOLD = 10
_STR_MEMBER_STRIP = 11
_STR_MEMBER_LSTRIP = 12
_STR_MEMBER_RSTRIP = 13
_STR_MEMBER_SPLIT = 14
_STR_MEMBER_RSPLIT = 15
_STR_MEMBER_PARTITION = 16
_STR_MEMBER_RPARTITION = 17
_STR_MEMBER_TRANSLATE = 18
_STR_MEMBER_REMOVEPREFIX = 19
_STR_MEMBER_REMOVESUFFIX = 20
_STR_MEMBER_RJUST = 21
_STR_MEMBER_LJUST = 22
_STR_MEMBER_CENTER = 23
_STR_MEMBER_ZFILL = 24
_STR_MEMBER_EXPANDTABS = 25
_STR_MEMBER_JOIN = 26
_STR_MEMBER_REPLACE = 27
_STR_MEMBER_RFIND = 28
_STR_MEMBER_INDEX = 29
_STR_MEMBER_RINDEX = 30
_STR_MEMBER_ENCODE = 31
_STR_MEMBER_SPLITLINES = 32
_STR_MEMBER_ISDIGIT = 33
_STR_MEMBER_ISALPHA = 34
_STR_MEMBER_ISSPACE = 35
_STR_MEMBER_ISALNUM = 36
_STR_MEMBER_ISUPPER = 37
_STR_MEMBER_ISLOWER = 38
_STR_MEMBER_ISASCII = 39
_STR_MEMBER_ISIDENTIFIER = 40
_STR_MEMBER_ISPRINTABLE = 41
_STR_MEMBER_ISNUMERIC = 42
_STR_MEMBER_ISDECIMAL = 43
_STR_MEMBER_ISTITLE = 44
_STR_MEMBER_FORMAT = 45
_STR_MEMBER_FORMAT_MAP = 46
# The special methods of ``vars(str)`` (Basic customization, Emulating
# container types: https://docs.python.org/3/reference/datamodel.html).
# 47-63 are slot wrappers in CPython (str.__add__ "requires a 'str'
# object"), 64-65 method descriptors (str.__format__ "doesn't apply to").
# A str subclass reaches them through its MRO; each computes on the exact
# str its receiver holds and, as unicode's slots do, answers NotImplemented
# (comparisons, __rmod__) or raises for an operand str does not accept.
_STR_MEMBER_ADD = 47
_STR_MEMBER_MUL = 48
_STR_MEMBER_RMUL = 49
_STR_MEMBER_MOD = 50
_STR_MEMBER_RMOD = 51
_STR_MEMBER_EQ = 52
_STR_MEMBER_NE = 53
_STR_MEMBER_LT = 54
_STR_MEMBER_LE = 55
_STR_MEMBER_GT = 56
_STR_MEMBER_GE = 57
_STR_MEMBER_CONTAINS = 58
_STR_MEMBER_GETITEM = 59
_STR_MEMBER_HASH = 60
_STR_MEMBER_REPR = 61
_STR_MEMBER_STR = 62
_STR_MEMBER_ITER = 63
_STR_MEMBER_DUNDER_FORMAT = 64
_STR_MEMBER_GETNEWARGS = 65
_STR_MEMBER_MAKETRANS = 66

# Native binder parameter kinds (py_func signature v1).
_SIG_POSITIONAL = 0
_SIG_POSITIONAL_ONLY = 1
_SIG_VAR_POSITIONAL = 3
_SIG_VAR_KEYWORD = 4

py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_sequence_index_i64 = extern("py_sequence_index_i64", (c_ptr, c_ptr, c_ptr), c_int64)
py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_iter_next = extern("py_obj_iter_next", (c_ptr,), c_ptr)
py_str_format_call = extern("py_str_format_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_format_map_call = extern("py_str_format_map_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_mod = extern("py_str_mod", (c_ptr, c_ptr), c_ptr)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)
py_obj_le = extern("py_obj_le", (c_ptr, c_ptr), c_int64)
py_obj_gt = extern("py_obj_gt", (c_ptr, c_ptr), c_int64)
py_obj_ge = extern("py_obj_ge", (c_ptr, c_ptr), c_int64)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_format_for = extern("py_obj_format_for", (c_ptr, c_ptr, c_ptr), c_ptr)


def _special_member_name(operation: int):
    """The name of str special method ``operation`` (47-65): an entry of
    one static NUL-separated table."""
    table = cstr("__add__\x00__mul__\x00__rmul__\x00__mod__\x00__rmod__\x00"
                 "__eq__\x00__ne__\x00__lt__\x00__le__\x00__gt__\x00__ge__\x00"
                 "__contains__\x00__getitem__\x00__hash__\x00__repr__\x00__str__\x00"
                 "__iter__\x00__format__\x00__getnewargs__\x00")
    skip: int = operation - _STR_MEMBER_ADD
    at: int = 0
    while skip > 0:
        if load_i8(table, at) == 0:
            skip = skip - 1
        at = at + 1
    return ptr_add(table, at)


@c_abi_export("py_str_member_is_slot")
def py_str_member_is_slot(operation: int) -> int:
    """Whether str member ``operation`` is a slot wrapper in CPython
    (str.__add__) rather than a method descriptor (str.upper, __format__)."""
    return 1 if operation >= _STR_MEMBER_ADD and operation <= _STR_MEMBER_ITER else 0


@c_abi_export("py_str_concat_error")
def py_str_concat_error(value):
    """PyUnicode_Concat's TypeError for a right operand that is not a str;
    returns NULL."""
    return py_raise_type_named_error(cstr("can only concatenate str (not \""), value, cstr("\") to str"))


@c_abi_export("py_str_contains_item")
def py_str_contains_item(text, item) -> int:
    """``item in text`` for exact str ``text``: 1 or 0, or -1 with
    PyUnicode_Contains's TypeError for an item that is not a str."""
    needle = py_str_payload(item)
    if ptr_is_null(needle) != 0:
        py_raise_type_named_error(cstr("'in <string>' requires string as left operand, not "), item, cstr(""))
        return -1
    return 1 if py_str_contains(text, needle) != 0 else 0


@c_abi_export("py_str_loop_source")
def py_str_loop_source(s):
    """What ``for ch in s`` walks for a str-typed ``s``: a new reference.

    An exact str is walked by byte offset in ``py_str_loop_next``. A str
    annotation admits a subclass instance, whose class may define its own
    ``__iter__``: any other value walks the iterator ``iter(s)`` returns.
    NULL with the error ``iter`` raised.
    """
    if ptr_is_null(s) != 0:
        return null()
    if _type_of(s) == PY_TYPE_STR:
        py_incref(s)
        return s
    return py_obj_iter(s)


@c_abi_export("py_str_loop_next")
def py_str_loop_next(source, cursor: c_ptr):
    """The next character of a ``py_str_loop_source`` walk, or NULL.

    ``cursor`` holds the byte offset of an exact str walk and advances past
    the character returned. An iterator's StopIteration ends the walk like
    exhaustion; NULL with any other error set is that error.
    """
    if ptr_is_null(source) != 0:
        return null()
    if _type_of(source) == PY_TYPE_STR:
        offset: int = load_i64(cursor, 0)
        if offset >= load_i64(source, PYSTROBJECT_BYTE_LEN_OFFSET):
            return null()
        store_i64(cursor, 0, offset + _utf8_codepoint_byte_len(source, offset))
        return py_str_char_at_byte(source, offset)
    item = py_obj_iter_next(source)
    if ptr_is_null(item) != 0:
        current = py_current_exception()
        if ptr_is_null(current) == 0:
            if py_exc_matches(current, py_exc_builtin_class(8)) != 0:  # StopIteration
                py_clear_exception()
    return item


@c_abi_export("py_str_member_name")
def py_str_member_name(operation: int):
    """The method name of str member ``operation`` (a static C string)."""
    if operation == _STR_MEMBER_MAKETRANS:
        return cstr("maketrans")
    if operation >= _STR_MEMBER_ADD:
        return _special_member_name(operation)
    if operation == _STR_MEMBER_UPPER:
        return cstr("upper")
    if operation == _STR_MEMBER_LOWER:
        return cstr("lower")
    if operation == _STR_MEMBER_CAPITALIZE:
        return cstr("capitalize")
    if operation == _STR_MEMBER_SWAPCASE:
        return cstr("swapcase")
    if operation == _STR_MEMBER_TITLE:
        return cstr("title")
    if operation == _STR_MEMBER_CASEFOLD:
        return cstr("casefold")
    if operation == _STR_MEMBER_STRIP:
        return cstr("strip")
    if operation == _STR_MEMBER_LSTRIP:
        return cstr("lstrip")
    if operation == _STR_MEMBER_RSTRIP:
        return cstr("rstrip")
    if operation == _STR_MEMBER_SPLIT:
        return cstr("split")
    if operation == _STR_MEMBER_RSPLIT:
        return cstr("rsplit")
    if operation == _STR_MEMBER_PARTITION:
        return cstr("partition")
    if operation == _STR_MEMBER_RPARTITION:
        return cstr("rpartition")
    if operation == _STR_MEMBER_TRANSLATE:
        return cstr("translate")
    if operation == _STR_MEMBER_REMOVEPREFIX:
        return cstr("removeprefix")
    if operation == _STR_MEMBER_REMOVESUFFIX:
        return cstr("removesuffix")
    if operation == _STR_MEMBER_RJUST:
        return cstr("rjust")
    if operation == _STR_MEMBER_LJUST:
        return cstr("ljust")
    if operation == _STR_MEMBER_CENTER:
        return cstr("center")
    if operation == _STR_MEMBER_ZFILL:
        return cstr("zfill")
    if operation == _STR_MEMBER_EXPANDTABS:
        return cstr("expandtabs")
    if operation == _STR_MEMBER_JOIN:
        return cstr("join")
    if operation == _STR_MEMBER_REPLACE:
        return cstr("replace")
    if operation == _STR_MEMBER_RFIND:
        return cstr("rfind")
    if operation == _STR_MEMBER_INDEX:
        return cstr("index")
    if operation == _STR_MEMBER_RINDEX:
        return cstr("rindex")
    if operation == _STR_MEMBER_ENCODE:
        return cstr("encode")
    if operation == _STR_MEMBER_SPLITLINES:
        return cstr("splitlines")
    if operation == _STR_MEMBER_ISDIGIT:
        return cstr("isdigit")
    if operation == _STR_MEMBER_ISALPHA:
        return cstr("isalpha")
    if operation == _STR_MEMBER_ISSPACE:
        return cstr("isspace")
    if operation == _STR_MEMBER_ISALNUM:
        return cstr("isalnum")
    if operation == _STR_MEMBER_ISUPPER:
        return cstr("isupper")
    if operation == _STR_MEMBER_ISLOWER:
        return cstr("islower")
    if operation == _STR_MEMBER_ISASCII:
        return cstr("isascii")
    if operation == _STR_MEMBER_ISIDENTIFIER:
        return cstr("isidentifier")
    if operation == _STR_MEMBER_ISPRINTABLE:
        return cstr("isprintable")
    if operation == _STR_MEMBER_ISNUMERIC:
        return cstr("isnumeric")
    if operation == _STR_MEMBER_ISDECIMAL:
        return cstr("isdecimal")
    if operation == _STR_MEMBER_FORMAT:
        return cstr("format")
    if operation == _STR_MEMBER_FORMAT_MAP:
        return cstr("format_map")
    return cstr("istitle")


def _member_formal_count(operation: int) -> int:
    if operation == _STR_MEMBER_MAKETRANS:
        return 3
    if operation >= _STR_MEMBER_HASH and operation != _STR_MEMBER_DUNDER_FORMAT:
        return 1
    if operation <= _STR_MEMBER_CASEFOLD or (
            operation >= _STR_MEMBER_ISDIGIT and operation <= _STR_MEMBER_ISTITLE):
        return 1
    if operation == _STR_MEMBER_FORMAT or operation == _STR_MEMBER_FORMAT_MAP:
        return 3
    if (operation == _STR_MEMBER_SPLIT or operation == _STR_MEMBER_RSPLIT
            or operation == _STR_MEMBER_RJUST or operation == _STR_MEMBER_LJUST
            or operation == _STR_MEMBER_CENTER or operation == _STR_MEMBER_ENCODE):
        return 3
    if (operation == _STR_MEMBER_REPLACE or operation == _STR_MEMBER_RFIND
            or operation == _STR_MEMBER_INDEX or operation == _STR_MEMBER_RINDEX):
        return 4
    return 2


@c_abi_export("py_member_signature_new")
def py_member_signature_new(count: int):
    """A binder signature (magic, names, kinds, has_defaults, defaults), NEW."""
    signature = py_tuple_new(5)
    if ptr_is_null(signature) != 0:
        return null()
    magic = py_str_new(cstr("__pcc_func_signature_v1__"), 25)
    if ptr_is_null(magic) != 0:
        py_decref(signature)
        return null()
    py_tuple_set_item(signature, 0, magic)
    py_decref(magic)
    part: int = 1
    while part <= 4:
        items = py_tuple_new(count)
        if ptr_is_null(items) != 0:
            py_decref(signature)
            return null()
        py_tuple_set_item(signature, part, items)
        py_decref(items)
        part = part + 1
    return signature


@c_abi_export("py_member_formal")
def py_member_formal(signature, index: int, name, kind: int, default) -> int:
    """Formal ``index``: static ``name``, binder ``kind``, borrowed ``default`` or NULL."""
    name_obj = py_str_new(name, strlen(name))
    if ptr_is_null(name_obj) != 0:
        return -1
    names = py_tuple_get(signature, 1)
    kinds = py_tuple_get(signature, 2)
    has_defaults = py_tuple_get(signature, 3)
    defaults = py_tuple_get(signature, 4)
    py_tuple_set_item(names, index, name_obj)
    py_tuple_set_item(kinds, index, py_int_from_i64(kind))
    if ptr_is_null(default) != 0:
        py_tuple_set_item(has_defaults, index, py_bool_from_bit(0))
        py_tuple_set_item(defaults, index, global_load_ptr("py_None"))
    else:
        py_tuple_set_item(has_defaults, index, py_bool_from_bit(1))
        py_tuple_set_item(defaults, index, default)
    py_decref(defaults)
    py_decref(has_defaults)
    py_decref(kinds)
    py_decref(names)
    py_decref(name_obj)
    return -1 if py_err_occurred() != 0 else 0


def _member_int_formal(signature, index: int, name, kind: int, value: int) -> int:
    default = py_int_from_i64(value)
    if ptr_is_null(default) != 0:
        return -1
    status: int = py_member_formal(signature, index, name, kind, default)
    py_decref(default)
    return status


def _member_text_formal(signature, index: int, name, kind: int, text) -> int:
    default = py_str_new(text, strlen(text))
    if ptr_is_null(default) != 0:
        return -1
    status: int = py_member_formal(signature, index, name, kind, default)
    py_decref(default)
    return status


@c_abi_export("py_str_member_signature")
def py_str_member_signature(operation: int):
    """CPython's signature of str member ``operation`` for the native binder, NEW."""
    signature = py_member_signature_new(_member_formal_count(operation))
    if ptr_is_null(signature) != 0:
        return null()
    none = global_load_ptr("py_None")
    if operation == _STR_MEMBER_MAKETRANS:
        # A staticmethod. NotImplemented stands for an absent argument.
        absent = global_load_ptr("py_NotImplemented")
        failed: int = py_member_formal(signature, 0, cstr("x"), _SIG_POSITIONAL_ONLY, null())
        failed = failed | py_member_formal(signature, 1, cstr("y"), _SIG_POSITIONAL_ONLY, absent)
        failed = failed | py_member_formal(signature, 2, cstr("z"), _SIG_POSITIONAL_ONLY, absent)
        if failed != 0:
            py_decref(signature)
            return null()
        return signature
    status: int = py_member_formal(signature, 0, cstr("self"), _SIG_POSITIONAL_ONLY, null())
    if operation >= _STR_MEMBER_ADD and operation < _STR_MEMBER_CONTAINS:
        status = status | py_member_formal(signature, 1, cstr("value"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _STR_MEMBER_CONTAINS or operation == _STR_MEMBER_GETITEM:
        status = status | py_member_formal(signature, 1, cstr("key"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _STR_MEMBER_DUNDER_FORMAT:
        status = status | py_member_formal(signature, 1, cstr("format_spec"), _SIG_POSITIONAL_ONLY, null())
    elif operation >= _STR_MEMBER_STRIP and operation <= _STR_MEMBER_RSTRIP:
        status = status | py_member_formal(signature, 1, cstr("chars"), _SIG_POSITIONAL_ONLY, none)
    elif operation == _STR_MEMBER_SPLIT or operation == _STR_MEMBER_RSPLIT:
        status = status | py_member_formal(signature, 1, cstr("sep"), _SIG_POSITIONAL, none)
        status = status | _member_int_formal(signature, 2, cstr("maxsplit"), _SIG_POSITIONAL, -1)
    elif operation == _STR_MEMBER_PARTITION or operation == _STR_MEMBER_RPARTITION:
        status = status | py_member_formal(signature, 1, cstr("sep"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _STR_MEMBER_TRANSLATE:
        status = status | py_member_formal(signature, 1, cstr("table"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _STR_MEMBER_REMOVEPREFIX:
        status = status | py_member_formal(signature, 1, cstr("prefix"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _STR_MEMBER_REMOVESUFFIX:
        status = status | py_member_formal(signature, 1, cstr("suffix"), _SIG_POSITIONAL_ONLY, null())
    elif operation >= _STR_MEMBER_RJUST and operation <= _STR_MEMBER_CENTER:
        status = status | py_member_formal(signature, 1, cstr("width"), _SIG_POSITIONAL_ONLY, null())
        status = status | _member_text_formal(signature, 2, cstr("fillchar"), _SIG_POSITIONAL_ONLY, cstr(" "))
    elif operation == _STR_MEMBER_ZFILL:
        status = status | py_member_formal(signature, 1, cstr("width"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _STR_MEMBER_EXPANDTABS:
        status = status | _member_int_formal(signature, 1, cstr("tabsize"), _SIG_POSITIONAL, 8)
    elif operation == _STR_MEMBER_JOIN:
        status = status | py_member_formal(signature, 1, cstr("iterable"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _STR_MEMBER_REPLACE:
        status = status | py_member_formal(signature, 1, cstr("old"), _SIG_POSITIONAL_ONLY, null())
        status = status | py_member_formal(signature, 2, cstr("new"), _SIG_POSITIONAL_ONLY, null())
        status = status | _member_int_formal(signature, 3, cstr("count"), _SIG_POSITIONAL, -1)
    elif operation >= _STR_MEMBER_RFIND and operation <= _STR_MEMBER_RINDEX:
        status = status | py_member_formal(signature, 1, cstr("sub"), _SIG_POSITIONAL_ONLY, null())
        status = status | py_member_formal(signature, 2, cstr("start"), _SIG_POSITIONAL_ONLY, none)
        status = status | py_member_formal(signature, 3, cstr("end"), _SIG_POSITIONAL_ONLY, none)
    elif operation == _STR_MEMBER_ENCODE:
        status = status | _member_text_formal(signature, 1, cstr("encoding"), _SIG_POSITIONAL, cstr("utf-8"))
        status = status | _member_text_formal(signature, 2, cstr("errors"), _SIG_POSITIONAL, cstr("strict"))
    elif operation == _STR_MEMBER_SPLITLINES:
        status = status | py_member_formal(signature, 1, cstr("keepends"), _SIG_POSITIONAL,
                                         global_load_ptr("py_False"))
    elif operation == _STR_MEMBER_FORMAT or operation == _STR_MEMBER_FORMAT_MAP:
        # format_map takes them too, to raise METH_O's messages itself.
        status = status | py_member_formal(signature, 1, cstr("args"), _SIG_VAR_POSITIONAL, null())
        status = status | py_member_formal(signature, 2, cstr("kwargs"), _SIG_VAR_KEYWORD, null())
    if status != 0:
        py_decref(signature)
        return null()
    return signature


def _member_arg(args, index: int):
    """Bound argument ``index``, borrowed. ``args`` points at the words of a
    member's arguments, receiver first: the items of the argument tuple, or
    the slots of a vector call. The caller keeps them until the call returns."""
    return load_ptr(args, index * C_POINTER_SIZE)


def _member_text_arg(value, prefix, suffix):
    """The str payload of ``value`` (borrowed), or NULL with CPython's TypeError."""
    text = py_str_payload(value)
    if ptr_is_null(text) != 0:
        py_raise_type_named_error(prefix, value, suffix)
    return text


def _member_str_argument(value, prefix):
    """``_member_text_arg`` for an argument CPython converts by Argument Clinic."""
    text = py_str_payload(value)
    if ptr_is_null(text) != 0:
        py_raise_argument_error(prefix, value)
    return text


def _member_value_error(message):
    py_raise_owned(py_exc_new(2, message))  # PY_EXC_VALUEERROR
    return null()


def _member_bool(bit: int):
    result = py_bool_from_bit(bit)
    py_incref(result)
    return result


def _member_index(value) -> int:
    return py_obj_index_i64(value)


def _str_member_predicate(operation: int, text) -> int:
    if operation == _STR_MEMBER_ISDIGIT:
        return py_str_isdigit(text)
    if operation == _STR_MEMBER_ISALPHA:
        return py_str_isalpha(text)
    if operation == _STR_MEMBER_ISSPACE:
        return py_str_isspace(text)
    if operation == _STR_MEMBER_ISALNUM:
        return py_str_isalnum(text)
    if operation == _STR_MEMBER_ISUPPER:
        return py_str_isupper(text)
    if operation == _STR_MEMBER_ISLOWER:
        return py_str_islower(text)
    if operation == _STR_MEMBER_ISASCII:
        return py_str_isascii(text)
    if operation == _STR_MEMBER_ISIDENTIFIER:
        return py_str_isidentifier(text)
    if operation == _STR_MEMBER_ISPRINTABLE:
        return py_str_isprintable(text)
    if operation == _STR_MEMBER_ISNUMERIC:
        return py_str_isnumeric(text)
    if operation == _STR_MEMBER_ISDECIMAL:
        return py_str_isdecimal(text)
    return py_str_istitle(text)


def _str_member_strip(operation: int, text, chars_arg, args):
    if _is_none_or_null(chars_arg) != 0:
        if operation == _STR_MEMBER_STRIP:
            return _strip_whitespace(text, 1, 1)
        if operation == _STR_MEMBER_LSTRIP:
            return py_str_lstrip(text)
        return py_str_rstrip(text)
    chars = py_str_payload(chars_arg)
    if ptr_is_null(chars) != 0:
        message = cstr("strip arg must be None or str")
        if operation == _STR_MEMBER_LSTRIP:
            message = cstr("lstrip arg must be None or str")
        elif operation == _STR_MEMBER_RSTRIP:
            message = cstr("rstrip arg must be None or str")
        py_raise_owned(py_exc_new(3, message))
        return null()
    if operation == _STR_MEMBER_STRIP:
        return py_str_strip_chars(text, chars)
    if operation == _STR_MEMBER_LSTRIP:
        return py_str_lstrip_chars(text, chars)
    return py_str_rstrip_chars(text, chars)


def _str_member_split(operation: int, text, args):
    maxsplit: int = _member_index(_member_arg(args, 2))
    if py_err_occurred() != 0:
        return null()
    receiver = _member_arg(args, 0)
    sep = _member_arg(args, 1)
    reverse: int = 1 if operation == _STR_MEMBER_RSPLIT else 0
    return _str_split_with_receiver(text, receiver, sep, maxsplit, reverse)


def _str_member_justify(operation: int, text, args):
    width: int = _member_index(_member_arg(args, 1))
    if py_err_occurred() != 0:
        return null()
    fill = _member_text_arg(_member_arg(args, 2),
                            cstr("The fill character must be a unicode character, not "), cstr(""))
    if ptr_is_null(fill) != 0:
        return null()
    if py_str_len(fill) != 1:
        py_raise_owned(py_exc_new(3, cstr("The fill character must be exactly one character long")))
        return null()
    if operation == _STR_MEMBER_RJUST:
        return py_str_rjust(text, width, fill)
    if operation == _STR_MEMBER_LJUST:
        return py_str_ljust(text, width, fill)
    return py_str_center(text, width, fill)


@c_abi_export("py_join_items")
def py_join_items(iterable):
    """The items str.join and bytes.join read, NEW: the list or tuple itself,
    else a list of its items. A value iter() rejects raises CPython's
    "can only join an iterable" (PySequence_Fast)."""
    tag: int = _type_of(iterable)
    if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:
        py_incref(iterable)
        return iterable
    iterator = py_obj_iter(iterable)
    if ptr_is_null(iterator) != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) != 0:
            py_clear_exception()
            py_raise_owned(py_exc_new(3, cstr("can only join an iterable")))
        return null()
    items = py_list_new(0)
    if ptr_is_null(items) == 0:
        py_list_extend(items, iterator)
        if py_err_occurred() != 0:
            py_decref(items)
            items = null()
    py_decref(iterator)
    return items


def _str_member_join(text, iterable):
    items = py_join_items(iterable)
    if ptr_is_null(items) != 0:
        return null()
    result = py_str_join(text, items)
    py_decref(items)
    return result


def _str_member_find(operation: int, text, args):
    prefix = cstr("rfind() argument 1 must be str, not ")
    if operation == _STR_MEMBER_INDEX:
        prefix = cstr("index() argument 1 must be str, not ")
    elif operation == _STR_MEMBER_RINDEX:
        prefix = cstr("rindex() argument 1 must be str, not ")
    sub = _member_str_argument(_member_arg(args, 1), prefix)
    if ptr_is_null(sub) != 0:
        return null()
    start: int = py_method_bound_i64(_member_arg(args, 2), 0)
    if py_err_occurred() != 0:
        return null()
    end: int = py_method_bound_i64(_member_arg(args, 3), 9223372036854775807)
    if py_err_occurred() != 0:
        return null()
    found: int = 0
    if operation == _STR_MEMBER_RFIND:
        found = py_str_rfind_range(text, sub, start, end)
    elif operation == _STR_MEMBER_INDEX:
        found = py_str_index_of_range(text, sub, start, end)
    else:
        found = py_str_rindex_of_range(text, sub, start, end)
    if py_err_occurred() != 0:
        return null()
    return py_int_from_i64(found)


def _member_not_implemented():
    result = global_load_ptr("py_NotImplemented")
    py_incref(result)
    return result


def _str_member_compare(operation: int, text, value):
    """PyUnicode_RichCompare: a bool, or NotImplemented for a non-str."""
    other = py_str_payload(value)
    if ptr_is_null(other) != 0:
        return _member_not_implemented()
    bit: int = 0
    if operation == _STR_MEMBER_EQ or operation == _STR_MEMBER_NE:
        bit = py_str_eq(text, other)
        if operation == _STR_MEMBER_NE:
            bit = 1 if bit == 0 else 0
    elif operation == _STR_MEMBER_LT:
        bit = py_obj_lt(text, other)
    elif operation == _STR_MEMBER_LE:
        bit = py_obj_le(text, other)
    elif operation == _STR_MEMBER_GT:
        bit = py_obj_gt(text, other)
    else:
        bit = py_obj_ge(text, other)
    if py_err_occurred() != 0:
        return null()
    return _member_bool(1 if bit != 0 else 0)


def _str_member_repeat(text, value):
    """str * n through wrap_indexargfunc: ``n`` converts by __index__."""
    count: int = _member_index(value)
    if py_err_occurred() != 0:
        return null()
    if count < 0:
        count = 0
    count_obj = py_int_from_i64(count)
    if ptr_is_null(count_obj) != 0:
        return null()
    result = py_str_repeat(text, count_obj)
    py_decref(count_obj)
    if ptr_is_null(result) != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(15, cstr("repeated string is too long")))  # OverflowError
    return result


def _str_member_special(operation: int, text, args):
    """Str special method ``operation`` (47-65) on exact str ``text``, NEW."""
    if operation == _STR_MEMBER_HASH:
        hashed: int = py_obj_hash(text)
        if py_err_occurred() != 0:
            return null()
        return py_int_from_i64(hashed)
    if operation == _STR_MEMBER_REPR:
        return py_obj_repr(text)
    if operation == _STR_MEMBER_STR:
        # unicode_str: the exact str a subclass instance holds.
        return py_str_unchanged(text)
    if operation == _STR_MEMBER_ITER:
        return py_obj_iter(text)
    if operation == _STR_MEMBER_GETNEWARGS:
        result = py_tuple_new(1)
        if ptr_is_null(result) == 0:
            py_tuple_set_item(result, 0, text)
        return result
    value = _member_arg(args, 1)
    if operation >= _STR_MEMBER_EQ and operation <= _STR_MEMBER_GE:
        return _str_member_compare(operation, text, value)
    if operation == _STR_MEMBER_ADD:
        other = py_str_payload(value)
        if ptr_is_null(other) != 0:
            return py_str_concat_error(value)
        return py_str_concat(text, other)
    if operation == _STR_MEMBER_MUL or operation == _STR_MEMBER_RMUL:
        return _str_member_repeat(text, value)
    if operation == _STR_MEMBER_MOD:
        return py_str_mod(text, value)
    if operation == _STR_MEMBER_RMOD:
        # wrap_binaryfunc_r: value % self, for a str value only; the
        # receiver itself is the formatting argument.
        template = py_str_payload(value)
        if ptr_is_null(template) != 0:
            return _member_not_implemented()
        return py_str_mod(template, _member_arg(args, 0))
    if operation == _STR_MEMBER_CONTAINS:
        found: int = py_str_contains_item(text, value)
        if found < 0:
            return null()
        return _member_bool(found)
    if operation == _STR_MEMBER_GETITEM:
        return py_obj_subscript(text, value)
    spec = _member_str_argument(value, cstr("__format__() argument must be str, not "))
    if ptr_is_null(spec) != 0:
        return null()
    if py_str_byte_len(spec) == 0:
        # An empty spec is str(self), so a subclass's __str__ answers.
        return py_obj_str(_member_arg(args, 0))
    return py_obj_format_for(text, spec, _member_arg(args, 0))


# Operations 0-3 are the methods py_class_builtin_types binds itself.
_STR_METHOD_COUNT = 0
_STR_METHOD_STARTSWITH = 1
_STR_METHOD_ENDSWITH = 2
_STR_METHOD_FIND = 3


def _exact_affix(value) -> int:
    """Whether ``value`` is an exact str or an exact tuple of them."""
    tag: int = _type_of(value)
    if tag != PY_TYPE_TUPLE:
        return 1 if tag == PY_TYPE_STR else 0
    index: int = py_tuple_len(value) - 1
    while index >= 0:
        item = py_tuple_get(value, index)
        exact: int = _type_of(item)
        py_decref(item)
        if exact != PY_TYPE_STR:
            return 0
        index = index - 1
    return 1


@c_abi_export("pcc_str_member_direct")
def pcc_str_member_direct(operation: int, text, first, second, answered):
    """Str member ``operation`` on the exact str ``text`` with one or two
    operands of the exact types it needs no conversion for, NEW.

    ``answered`` says whether this was such a call. If not, nothing has
    happened and the caller binds the member's signature, which converts the
    operands and raises CPython's errors. No accepted operand runs code of
    its own, so the operands are only read.
    """
    store_i64(answered, 0, 0)
    alone: int = ptr_is_null(second)
    tag: int = _type_of(first)
    if operation == _STR_MEMBER_JOIN:
        if alone == 0 or (tag != PY_TYPE_LIST and tag != PY_TYPE_TUPLE):
            return null()
        store_i64(answered, 0, 1)
        return py_str_join(text, first)
    if operation == _STR_METHOD_STARTSWITH or operation == _STR_METHOD_ENDSWITH:
        if alone == 0 or _exact_affix(first) == 0:
            return null()
        store_i64(answered, 0, 1)
        if operation == _STR_METHOD_STARTSWITH:
            return _member_bool(py_str_startswith(text, first))
        return _member_bool(py_str_endswith(text, first))
    if operation == _STR_MEMBER_SPLIT or operation == _STR_MEMBER_RSPLIT:
        maxsplit: int = -1
        if alone == 0:
            if is_tagged_int(second) == 0:
                return null()
            maxsplit = py_int_value_i64(second)
        sep = first
        if _is_none_or_null(first) != 0:
            sep = null()
        elif tag != PY_TYPE_STR or load_i64(first, PYSTROBJECT_BYTE_LEN_OFFSET) == 0:
            return null()
        store_i64(answered, 0, 1)
        if operation == _STR_MEMBER_SPLIT:
            return py_str_split_maxsplit(text, sep, maxsplit)
        return py_str_rsplit_maxsplit(text, sep, maxsplit)
    if tag != PY_TYPE_STR:
        return null()
    if operation == _STR_MEMBER_REPLACE:
        if alone != 0 or _type_of(second) != PY_TYPE_STR:
            return null()
        store_i64(answered, 0, 1)
        return py_str_replace_count(text, first, second, -1)
    if alone == 0:
        return null()
    if operation == _STR_METHOD_FIND or operation == _STR_METHOD_COUNT:
        store_i64(answered, 0, 1)
        if operation == _STR_METHOD_FIND:
            return py_int_from_i64(py_str_find(text, first))
        return py_int_from_i64(py_str_count(text, first))
    if operation == _STR_MEMBER_RFIND:
        store_i64(answered, 0, 1)
        return py_int_from_i64(py_str_rfind_range(text, first, 0, 9223372036854775807))
    if operation == _STR_MEMBER_PARTITION or operation == _STR_MEMBER_RPARTITION:
        if load_i64(first, PYSTROBJECT_BYTE_LEN_OFFSET) == 0:
            return null()
        store_i64(answered, 0, 1)
        if operation == _STR_MEMBER_PARTITION:
            return py_str_partition(text, first)
        return py_str_rpartition(text, first)
    if operation == _STR_MEMBER_STRIP:
        store_i64(answered, 0, 1)
        return py_str_strip_chars(text, first)
    if operation == _STR_MEMBER_LSTRIP:
        store_i64(answered, 0, 1)
        return py_str_lstrip_chars(text, first)
    if operation == _STR_MEMBER_RSTRIP:
        store_i64(answered, 0, 1)
        return py_str_rstrip_chars(text, first)
    if operation == _STR_MEMBER_REMOVEPREFIX:
        store_i64(answered, 0, 1)
        return py_str_removeprefix(text, first)
    if operation == _STR_MEMBER_REMOVESUFFIX:
        store_i64(answered, 0, 1)
        return py_str_removesuffix(text, first)
    return null()


@c_abi_export("py_str_member_takes_receiver")
def py_str_member_takes_receiver(operation: int) -> int:
    """1 when str member ``operation`` can be called with the str alone."""
    if operation >= _STR_MEMBER_UPPER and operation <= _STR_MEMBER_RSPLIT:
        return 1
    return 1 if operation >= _STR_MEMBER_SPLITLINES and operation <= _STR_MEMBER_ISTITLE else 0


@c_abi_export("py_str_member_receiver_call")
def py_str_member_receiver_call(operation: int, text, receiver):
    """py_str_member_call with the default of every other formal, NEW."""
    if operation == _STR_MEMBER_STRIP:
        return _strip_whitespace(text, 1, 1)
    if operation == _STR_MEMBER_LSTRIP:
        return py_str_lstrip(text)
    if operation == _STR_MEMBER_RSTRIP:
        return py_str_rstrip(text)
    if operation == _STR_MEMBER_SPLIT:
        return py_str_split_maxsplit(text, null(), -1)
    if operation == _STR_MEMBER_RSPLIT:
        return py_str_rsplit_maxsplit(text, null(), -1)
    if operation == _STR_MEMBER_SPLITLINES:
        return py_str_splitlines_keepends(text, 0)
    return py_str_member_call(operation, text, null())


@c_abi_export("py_str_member_call")
def py_str_member_call(operation: int, text, args):
    """Str member ``operation`` on exact str ``text`` with its bound ``args``, NEW."""
    if operation >= _STR_MEMBER_ADD:
        return _str_member_special(operation, text, args)
    if operation == _STR_MEMBER_UPPER:
        return py_str_upper(text)
    if operation == _STR_MEMBER_LOWER:
        return py_str_lower(text)
    if operation == _STR_MEMBER_CAPITALIZE:
        return py_str_capitalize(text)
    if operation == _STR_MEMBER_SWAPCASE:
        return py_str_swapcase(text)
    if operation == _STR_MEMBER_TITLE:
        return py_str_title(text)
    if operation == _STR_MEMBER_CASEFOLD:
        return py_str_casefold(text)
    if operation >= _STR_MEMBER_ISDIGIT and operation <= _STR_MEMBER_ISTITLE:
        return _member_bool(_str_member_predicate(operation, text))
    if operation == _STR_MEMBER_FORMAT:
        return py_str_format_call(text, _member_arg(args, 1), _member_arg(args, 2))
    if operation == _STR_MEMBER_FORMAT_MAP:
        return py_str_format_map_call(text, _member_arg(args, 1), _member_arg(args, 2))
    if operation >= _STR_MEMBER_STRIP and operation <= _STR_MEMBER_RSTRIP:
        return _str_member_strip(operation, text, _member_arg(args, 1), args)
    if operation == _STR_MEMBER_SPLIT or operation == _STR_MEMBER_RSPLIT:
        return _str_member_split(operation, text, args)
    if operation == _STR_MEMBER_PARTITION or operation == _STR_MEMBER_RPARTITION:
        sep = _member_text_arg(_member_arg(args, 1), cstr("must be str, not "), cstr(""))
        if ptr_is_null(sep) != 0:
            return null()
        if load_i64(sep, PYSTROBJECT_BYTE_LEN_OFFSET) == 0:
            return _member_value_error(cstr("empty separator"))
        if operation == _STR_MEMBER_PARTITION:
            return py_str_partition(text, sep)
        return py_str_rpartition(text, sep)
    if operation == _STR_MEMBER_TRANSLATE:
        return py_str_translate(text, _member_arg(args, 1))
    if operation == _STR_MEMBER_REMOVEPREFIX or operation == _STR_MEMBER_REMOVESUFFIX:
        prefix = cstr("removeprefix() argument must be str, not ")
        if operation == _STR_MEMBER_REMOVESUFFIX:
            prefix = cstr("removesuffix() argument must be str, not ")
        affix = _member_str_argument(_member_arg(args, 1), prefix)
        if ptr_is_null(affix) != 0:
            return null()
        if operation == _STR_MEMBER_REMOVEPREFIX:
            return py_str_removeprefix(text, affix)
        return py_str_removesuffix(text, affix)
    if operation >= _STR_MEMBER_RJUST and operation <= _STR_MEMBER_CENTER:
        return _str_member_justify(operation, text, args)
    if operation == _STR_MEMBER_ZFILL or operation == _STR_MEMBER_EXPANDTABS:
        size: int = _member_index(_member_arg(args, 1))
        if py_err_occurred() != 0:
            return null()
        if operation == _STR_MEMBER_ZFILL:
            return py_str_zfill(text, size)
        return py_str_expandtabs(text, size)
    if operation == _STR_MEMBER_JOIN:
        return _str_member_join(text, _member_arg(args, 1))
    if operation == _STR_MEMBER_REPLACE:
        old = _member_str_argument(_member_arg(args, 1), cstr("replace() argument 1 must be str, not "))
        if ptr_is_null(old) != 0:
            return null()
        new_value = _member_str_argument(_member_arg(args, 2), cstr("replace() argument 2 must be str, not "))
        if ptr_is_null(new_value) != 0:
            return null()
        count: int = _member_index(_member_arg(args, 3))
        if py_err_occurred() != 0:
            return null()
        return py_str_replace_count(text, old, new_value, count)
    if operation >= _STR_MEMBER_RFIND and operation <= _STR_MEMBER_RINDEX:
        return _str_member_find(operation, text, args)
    if operation == _STR_MEMBER_ENCODE:
        encoding = _member_str_argument(_member_arg(args, 1), cstr("encode() argument 'encoding' must be str, not "))
        if ptr_is_null(encoding) != 0:
            return null()
        errors = _member_str_argument(_member_arg(args, 2), cstr("encode() argument 'errors' must be str, not "))
        if ptr_is_null(errors) != 0:
            return null()
        return py_str_encode_with_encoding(text, encoding, errors)
    keepends: int = py_obj_truthy(_member_arg(args, 1))
    if py_err_occurred() != 0:
        return null()
    return py_str_splitlines_keepends(text, keepends)
