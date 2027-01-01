"""pcc-Python owners for the no-libpython C-API unicode surface.

Replaces the simple PyUnicode_* block of the removed py_capi_shim.c: the thin
construction / accessor / comparison wrappers that delegate to the existing
pcc-Python str ABIs (py_str_new, py_str_utf8, py_str_byte_len,
py_str_concat, py_str_contains, py_str_slice, py_str_replace_count,
py_str_startswith/endswith, py_str_encode_with_encoding) or to pcc-Python-owned
C-API siblings (PyErr_*, py_int_from_i64, py_bytes_new).

Not yet moved (kept C-side, each a later bounded slice):
  PyUnicode_FromKindAndData / Decode / DecodeUTF8 / FromEncodedObject
    (UTF-8/kind decoding engines),
  PyUnicode_Compare / CompareWithASCIIString / Find / FindChar / Count
    (search helpers),
  PyUnicode_Format (py_str_mod percent formatting),
  PyUnicode_New (writable storage is not supported),
  PyUnicode_AsUCS4 / AsUCS4Copy / AsLatin1String / FromOrdinal,
  PyUnicode_ReadChar / Kind / Writer family.

Public object type tags come from the generated ``py_abi_constants`` module.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_BYTES, PY_TYPE_STR

from pcc.runtime.py.py_abi_constants import PYSTROBJECT_CP_LEN_OFFSET

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    memset,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
    strlen,
    target_sys_platform,
)

PyBytes_AsString = extern("PyBytes_AsString", (c_ptr,), c_ptr)
PyBytes_Check = extern("PyBytes_Check", (c_ptr,), c_int32)
PyBytes_Size = extern("PyBytes_Size", (c_ptr,), c_int64)
py_file_fspath = extern("py_file_fspath", (c_ptr,), c_ptr)

# A str subclass instance holds its exact str in a payload slot:
# py_str_check accepts it, and py_str_payload borrows that str (the str
# itself for an exact one), which the calls below read.
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_new_ascii = extern("py_str_new_ascii", (c_ptr, c_int64), c_ptr)
py_str_intern = extern("py_str_intern", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
# bytes.decode's decoder: a new str, or NULL with CPython's
# UnicodeDecodeError raised. Codec 0 is utf-8 and 1 ascii; mode 0 is strict.
py_text_decode = extern("py_text_decode", (c_ptr, c_int64, c_int64, c_int64), c_ptr)
pcc_capi_str_utf8_pinned = extern(
    "pcc_capi_str_utf8_pinned", (c_ptr,), c_ptr
)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_contains = extern("py_str_contains", (c_ptr, c_ptr), c_int64)
py_str_slice = extern("py_str_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_str_replace_count = extern(
    "py_str_replace_count", (c_ptr, c_ptr, c_ptr, c_int64), c_ptr
)
py_str_startswith = extern("py_str_startswith", (c_ptr, c_ptr), c_int64)
py_str_endswith = extern("py_str_endswith", (c_ptr, c_ptr), c_int64)
py_str_encode_with_encoding = extern("py_str_encode_with_encoding", (c_ptr, c_ptr, c_ptr), c_ptr)
py_bytes_decode_with_encoding = extern("py_bytes_decode_with_encoding", (c_ptr, c_ptr, c_ptr), c_ptr)
py_text_decode_codec_id = extern("py_text_decode_codec_id", (c_ptr,), c_int64)
py_text_decode_error_id = extern("py_text_decode_error_id", (c_ptr,), c_int64)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
memcmp_c = extern("memcmp", (c_ptr, c_ptr, c_int64), c_int64)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
PyErr_Fetch = extern("PyErr_Fetch", (c_ptr, c_ptr, c_ptr), c_void)
PyErr_Restore = extern("PyErr_Restore", (c_ptr, c_ptr, c_ptr), c_void)
PySequence_Fast = extern("PySequence_Fast", (c_ptr, c_ptr), c_ptr)
PySequence_Fast_GET_SIZE = extern("PySequence_Fast_GET_SIZE", (c_ptr,), c_int64)
PySequence_Fast_ITEMS = extern("PySequence_Fast_ITEMS", (c_ptr,), c_ptr)
py_str_join = extern("py_str_join", (c_ptr, c_ptr), c_ptr)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr)
pcc_capi_raise_type_named = extern(
    "pcc_capi_raise_type_named", (c_int64, c_ptr, c_ptr, c_ptr), c_void
)


def _is_str(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_STR:  # PY_TYPE_STR
        return 1
    return 0


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _value_error(message) -> None:
    py_raise_owned(py_exc_new(2, message))  # PY_EXC_VALUEERROR


@c_abi_typed_export("PyUnicode_FromString", "ptr", ("ptr",))
def PyUnicode_FromString(value) -> c_ptr:
    if ptr_is_null(value):
        return py_str_new(cstr(""), 0)
    return py_str_new(value, strlen(value))


@c_abi_typed_export("PyUnicode_FromStringAndSize", "ptr", ("ptr", "i64"))
def PyUnicode_FromStringAndSize(value, length: int) -> c_ptr:
    if length < 0:
        _value_error(cstr("negative unicode size"))
        return null()
    if ptr_is_null(value) and length > 0:
        _value_error(cstr("NULL unicode data with nonzero size"))
        return null()
    return py_str_new(value, length)


@c_abi_typed_export("PyUnicode_FromObject", "ptr", ("ptr",))
def PyUnicode_FromObject(obj) -> c_ptr:
    obj = py_str_payload(obj)
    if ptr_is_null(obj):
        _type_error(cstr("expected str"))
        return null()
    py_incref(obj)
    return obj


@c_abi_typed_export("PyUnicode_InternFromString", "ptr", ("ptr",))
def PyUnicode_InternFromString(value) -> c_ptr:
    original = PyUnicode_FromString(value)
    if ptr_is_null(original):
        return null()
    result = py_str_intern(original)
    py_decref(original)
    return result


@c_abi_typed_export("PyUnicode_InternInPlace", "void", ("ptr",))
def PyUnicode_InternInPlace(slot) -> None:
    if ptr_is_null(slot):
        return
    original = load_ptr(slot, 0)
    if not _is_str(original):
        return
    result = py_str_intern(original)
    if not ptr_is_null(result):
        store_ptr(slot, 0, result)
        py_decref(original)


@c_abi_typed_export("PyUnicode_AsUTF8", "ptr", ("ptr",))
def PyUnicode_AsUTF8(obj) -> c_ptr:
    obj = py_str_payload(obj)
    if ptr_is_null(obj):
        _type_error(cstr("expected str"))
        return null()
    return _utf8(obj)


@c_abi_typed_export("PyUnicode_AsUTF8AndSize", "ptr", ("ptr", "ptr"))
def PyUnicode_AsUTF8AndSize(obj, size_ptr) -> c_ptr:
    obj = py_str_payload(obj)
    if ptr_is_null(obj):
        _type_error(cstr("expected str"))
        return null()
    data = _utf8(obj)
    if not ptr_is_null(size_ptr):
        store_i64(size_ptr, 0, -1 if ptr_is_null(data) else py_str_byte_len(obj))
    return data


def _utf8(text) -> c_ptr:
    """The bytes of a str; NULL with UnicodeEncodeError for a lone surrogate,
    which a str keeps in the three bytes that UTF-8 has no use for."""
    data = pcc_capi_str_utf8_pinned(text)
    length: int = py_str_byte_len(text)
    if length == load_i64(text, PYSTROBJECT_CP_LEN_OFFSET):
        return data
    index: int = 0
    while index < length:
        if load_i8(data, index) & 255 == 0xED and load_i8(data, index + 1) & 255 >= 0xA0:
            encoded = _encode(text, cstr("utf-8"), cstr("strict"))
            if not ptr_is_null(encoded):
                py_decref(encoded)
            return null()
        index += 1
    return data


def _codec_argument(name) -> c_ptr:
    """The str of a codec or error handler name; NULL, an omitted argument,
    stays NULL."""
    if ptr_is_null(name):
        return null()
    return PyUnicode_FromString(name)


def _encode(obj, encoding, errors) -> c_ptr:
    """str.encode() with C names; a NULL name takes the method's default."""
    text = py_str_payload(obj)
    if ptr_is_null(text):
        _type_error(cstr("bad argument type for built-in operation"))
        return null()
    codec = _codec_argument(encoding)
    handler = _codec_argument(errors)
    result = null()
    if py_err_occurred() == 0:
        result = py_str_encode_with_encoding(text, codec, handler)
    py_decref(codec)
    py_decref(handler)
    return result


def _decode(text, size: int, encoding, errors) -> c_ptr:
    """bytes.decode() of the ``size`` bytes at ``text`` with C names."""
    if size < 0 or (ptr_is_null(text) and size != 0):
        _type_error(cstr("invalid encoded input"))
        return null()
    codec = _codec_argument(encoding)
    handler = _codec_argument(errors)
    result = null()
    if py_err_occurred() == 0:
        codec_id: int = py_text_decode_codec_id(codec)
        if py_err_occurred() == 0:
            result = py_text_decode(text, size, codec_id, py_text_decode_error_id(handler))
    py_decref(codec)
    py_decref(handler)
    return result


@c_abi_typed_export("PyUnicode_AsUTF8String", "ptr", ("ptr",))
def PyUnicode_AsUTF8String(obj) -> c_ptr:
    return _encode(obj, cstr("utf-8"), cstr("strict"))


@c_abi_typed_export("PyUnicode_AsASCIIString", "ptr", ("ptr",))
def PyUnicode_AsASCIIString(obj) -> c_ptr:
    return _encode(obj, cstr("ascii"), cstr("strict"))


def _file_system_errors() -> c_ptr:
    """What sys.getfilesystemencodeerrors() names."""
    if load_i8(target_sys_platform(), 0) == 119:
        return cstr("surrogatepass")
    return cstr("surrogateescape")


@c_abi_typed_export("PyUnicode_EncodeFSDefault", "ptr", ("ptr",))
def PyUnicode_EncodeFSDefault(unicode) -> c_ptr:
    """os.fsencode() of a str."""
    return _encode(unicode, cstr("utf-8"), _file_system_errors())


@c_abi_typed_export("PyUnicode_DecodeFSDefaultAndSize", "ptr", ("ptr", "i64"))
def PyUnicode_DecodeFSDefaultAndSize(text, size: int) -> c_ptr:
    return _decode(text, size, cstr("utf-8"), _file_system_errors())


@c_abi_typed_export("PyUnicode_DecodeFSDefault", "ptr", ("ptr",))
def PyUnicode_DecodeFSDefault(text) -> c_ptr:
    """os.fsdecode() of the bytes of a C string."""
    return _decode(text, strlen(text), cstr("utf-8"), _file_system_errors())


@c_abi_typed_export("PyOS_FSPath", "ptr", ("ptr",))
def PyOS_FSPath(path) -> c_ptr:
    """os.fspath()."""
    return py_file_fspath(path)


def _converted_path(value, output, as_bytes: int) -> int:
    """The body of the two "O&" converters: store the bytes or the str of a path."""
    if ptr_is_null(value):
        # The parsing of a later argument failed.
        previous = load_ptr(output, 0)
        store_ptr(output, 0, null())
        py_decref(previous)
        return 1
    path = py_file_fspath(value)
    if ptr_is_null(path):
        return 0
    result = path
    if as_bytes != (1 if PyBytes_Check(path) != 0 else 0):
        if as_bytes != 0:
            result = PyUnicode_EncodeFSDefault(path)
        else:
            result = PyUnicode_DecodeFSDefaultAndSize(PyBytes_AsString(path), PyBytes_Size(path))
        py_decref(path)
        if ptr_is_null(result):
            return 0
    text = null()
    size: int = 0
    if as_bytes != 0:
        text = PyBytes_AsString(result)
        size = PyBytes_Size(result)
    else:
        payload = py_str_payload(result)
        text = py_str_utf8(payload)
        size = py_str_byte_len(payload)
    if strlen(text) != size:
        py_decref(result)
        _value_error(cstr("embedded null byte") if as_bytes != 0 else cstr("embedded null character"))
        return 0
    store_ptr(output, 0, result)
    return 0x20000  # Py_CLEANUP_SUPPORTED


@c_abi_typed_export("PyUnicode_FSConverter", "i32", ("ptr", "ptr"))
def PyUnicode_FSConverter(value, output) -> int:
    return _converted_path(value, output, 1)


@c_abi_typed_export("PyUnicode_FSDecoder", "i32", ("ptr", "ptr"))
def PyUnicode_FSDecoder(value, output) -> int:
    return _converted_path(value, output, 0)


@c_abi_typed_export("PyUnicode_GetLength", "i64", ("ptr",))
def PyUnicode_GetLength(obj) -> int:
    obj = py_str_payload(obj)
    if ptr_is_null(obj):
        _type_error(cstr("expected str"))
        return -1
    return py_str_len(obj)


@c_abi_typed_export("PyUnicode_Check", "i32", ("ptr",))
def PyUnicode_Check(obj) -> int:
    if py_str_check(obj) != 0:
        return 1
    return 0


@c_abi_typed_export("PyUnicode_CheckExact", "i32", ("ptr",))
def PyUnicode_CheckExact(obj) -> int:
    return _is_str(obj)


@c_abi_typed_export("PyUnicode_Join", "ptr", ("ptr", "ptr"))
def PyUnicode_Join(separator, seq) -> c_ptr:
    # CPython's _PyUnicode_JoinArray: one exact str is returned as is and,
    # like an empty sequence, never looks at the separator; NULL means " ".
    fseq = PySequence_Fast(seq, cstr("can only join an iterable"))
    if ptr_is_null(fseq):
        return null()
    count: int = PySequence_Fast_GET_SIZE(fseq)
    if count == 1:
        first = load_ptr(PySequence_Fast_ITEMS(fseq), 0)
        if _is_str(first) != 0:
            py_incref(first)
            py_decref(fseq)
            return first
    if count <= 1:
        sep = py_str_new(null(), 0)  # never written between items
    elif ptr_is_null(separator):
        sep = py_str_new(cstr(" "), 1)
    elif py_str_check(separator) == 0:
        py_decref(fseq)
        pcc_capi_raise_type_named(
            3, cstr("separator: expected str instance, "), separator, cstr(" found")
        )
        return null()
    else:
        sep = py_str_payload(separator)
        py_incref(sep)
    if ptr_is_null(sep):
        py_decref(fseq)
        return null()
    out = py_str_join(sep, fseq)
    py_decref(sep)
    py_decref(fseq)
    if ptr_is_null(out):
        py_runtime_error_if_unset(cstr("PyUnicode_Join"), cstr("join failed without an exception"))
    return out


@c_abi_typed_export("PyUnicode_Compare", "i32", ("ptr", "ptr"))
def PyUnicode_Compare(left, right) -> int:
    left = py_str_payload(left)
    right = py_str_payload(right)
    if ptr_is_null(left) or ptr_is_null(right):
        _type_error(cstr("expected str"))
        return -1
    if py_obj_eq(left, right) != 0:
        return 0
    if py_obj_lt(left, right) != 0:
        return -1
    return 1


@c_abi_typed_export("PyUnicode_Equal", "i32", ("ptr", "ptr"))
def PyUnicode_Equal(left, right) -> int:
    """Whether two strings have the same text. An ``__eq__`` of a subclass is not asked."""
    first = py_str_payload(left)
    if ptr_is_null(first):
        py_raise_type_named_error(cstr("first argument must be str, not "), left, cstr(""))
        return -1
    second = py_str_payload(right)
    if ptr_is_null(second):
        py_raise_type_named_error(cstr("second argument must be str, not "), right, cstr(""))
        return -1
    length: int = py_str_byte_len(first)
    if length != py_str_byte_len(second):
        return 0
    return 1 if memcmp_c(py_str_utf8(first), py_str_utf8(second), length) == 0 else 0


@c_abi_typed_export("PyUnicode_CompareWithASCIIString", "i32", ("ptr", "ptr"))
def PyUnicode_CompareWithASCIIString(left, right) -> int:
    if ptr_is_null(right):
        right = cstr("")
    right_obj = PyUnicode_FromString(right)
    if ptr_is_null(right_obj):
        return -1
    result: int = PyUnicode_Compare(left, right_obj)
    py_decref(right_obj)
    return result


@c_abi_typed_export("PyUnicode_Concat", "ptr", ("ptr", "ptr"))
def PyUnicode_Concat(left, right) -> c_ptr:
    left = py_str_payload(left)
    right = py_str_payload(right)
    if ptr_is_null(left) or ptr_is_null(right):
        _type_error(cstr("expected str"))
        return null()
    return py_str_concat(left, right)


@c_abi_typed_export("PyUnicode_Contains", "i32", ("ptr", "ptr"))
def PyUnicode_Contains(container, element) -> int:
    container = py_str_payload(container)
    element = py_str_payload(element)
    if ptr_is_null(container) or ptr_is_null(element):
        _type_error(cstr("expected str"))
        return -1
    if py_str_contains(container, element) != 0:
        return 1
    return 0


@c_abi_typed_export("PyUnicode_Substring", "ptr", ("ptr", "i64", "i64"))
def PyUnicode_Substring(text, start: int, end: int) -> c_ptr:
    text = py_str_payload(text)
    if ptr_is_null(text):
        _type_error(cstr("expected str"))
        return null()
    lo = py_int_from_i64(start)
    hi = py_int_from_i64(end)
    if ptr_is_null(lo) or ptr_is_null(hi):
        if not ptr_is_null(lo):
            py_decref(lo)
        if not ptr_is_null(hi):
            py_decref(hi)
        return null()
    out = py_str_slice(text, lo, hi, null())
    py_decref(lo)
    py_decref(hi)
    return out


@c_abi_typed_export("PyUnicode_Replace", "ptr", ("ptr", "ptr", "ptr", "i64"))
def PyUnicode_Replace(text, substr, replstr, maxcount: int) -> c_ptr:
    text = py_str_payload(text)
    substr = py_str_payload(substr)
    replstr = py_str_payload(replstr)
    if ptr_is_null(text) or ptr_is_null(substr) or ptr_is_null(replstr):
        _type_error(cstr("expected str"))
        return null()
    return py_str_replace_count(text, substr, replstr, maxcount)


@c_abi_typed_export("PyUnicode_Tailmatch", "i64", ("ptr", "ptr", "i64", "i64", "i32"))
def PyUnicode_Tailmatch(
    text, substr, start: int, end: int, direction: int
) -> int:
    text = py_str_payload(text)
    substr = py_str_payload(substr)
    if ptr_is_null(text) or ptr_is_null(substr):
        _type_error(cstr("expected str"))
        return -1
    length = py_str_len(text)
    if start < 0:
        start = start + length
    if start < 0:
        start = 0
    if end < 0 or end > length:
        end = length
    if end < start:
        end = start
    window = PyUnicode_Substring(text, start, end)
    if ptr_is_null(window):
        return -1
    if direction < 0:
        matched = py_str_endswith(window, substr)
    else:
        matched = py_str_startswith(window, substr)
    py_decref(window)
    if matched != 0:
        return 1
    return 0


@c_abi_typed_export("PyUnicode_EqualToUTF8AndSize", "i32", ("ptr", "ptr", "i64"))
def PyUnicode_EqualToUTF8AndSize(unicode, text, text_len: int) -> int:
    # Preserve any latched exception across the comparison (CPython contract).
    exc_type = stack_alloc(8)
    exc_value = stack_alloc(8)
    exc_traceback = stack_alloc(8)
    store_ptr(exc_type, 0, null())
    store_ptr(exc_value, 0, null())
    store_ptr(exc_traceback, 0, null())
    PyErr_Fetch(exc_type, exc_value, exc_traceback)

    result: int = 0
    size_slot = stack_alloc(8)
    store_i64(size_slot, 0, 0)
    actual = PyUnicode_AsUTF8AndSize(unicode, size_slot)
    if (
        not ptr_is_null(actual)
        and not ptr_is_null(text)
        and load_i64(size_slot, 0) == text_len
    ):
        if memcmp_c(actual, text, text_len) == 0:
            result = 1

    PyErr_Restore(
        load_ptr(exc_type, 0), load_ptr(exc_value, 0), load_ptr(exc_traceback, 0)
    )
    return result


@c_abi_typed_export("PyUnicode_EqualToUTF8", "i32", ("ptr", "ptr"))
def PyUnicode_EqualToUTF8(unicode, text) -> int:
    if ptr_is_null(text):
        return 0
    return PyUnicode_EqualToUTF8AndSize(unicode, text, strlen(text))


# --- PyUnicode decode / kind engine -------------------------------
# Owns the UTF-8 / kind decode surface: PyUnicode_Decode, DecodeUTF8,
# FromEncodedObject, FromKindAndData, FromOrdinal, AsUCS4, AsUCS4Copy,
# AsLatin1String, plus the internal utf8/kind helpers.

PyMem_Malloc = extern("PyMem_Malloc", (c_int64,), c_ptr)
PyMem_Free = extern("PyMem_Free", (c_ptr,), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
PyErr_NoMemory = extern("PyErr_NoMemory", (), c_ptr)


def _utf8_codepoint_len(ch: int) -> int:
    if ch <= 0x7F:
        return 1
    if ch <= 0x7FF:
        return 2
    if ch <= 0xFFFF:
        return 3
    return 4


def _utf8_write(out, ch: int) -> int:
    if ch <= 0x7F:
        store_i8(out, 0, ch)
        return 1
    if ch <= 0x7FF:
        store_i8(out, 0, 0xC0 | (ch >> 6))
        store_i8(out, 1, 0x80 | (ch & 0x3F))
        return 2
    if ch <= 0xFFFF:
        store_i8(out, 0, 0xE0 | (ch >> 12))
        store_i8(out, 1, 0x80 | ((ch >> 6) & 0x3F))
        store_i8(out, 2, 0x80 | (ch & 0x3F))
        return 3
    store_i8(out, 0, 0xF0 | (ch >> 18))
    store_i8(out, 1, 0x80 | ((ch >> 12) & 0x3F))
    store_i8(out, 2, 0x80 | ((ch >> 6) & 0x3F))
    store_i8(out, 3, 0x80 | (ch & 0x3F))
    return 4


def _utf8_next_u4(data, length: int, pos_ptr, out_ptr) -> int:
    i: int = load_i64(pos_ptr, 0)
    if i < 0 or i >= length:
        return 0
    b0: int = load_i8(data, i) & 0xFF
    if b0 < 0x80:
        store_i32(out_ptr, 0, b0)
        store_i64(pos_ptr, 0, i + 1)
        return 1
    if 0xC2 <= b0 <= 0xDF:
        if i + 1 >= length:
            return -1
        b1: int = load_i8(data, i + 1) & 0xFF
        if (b1 & 0xC0) != 0x80:
            return -1
        store_i32(out_ptr, 0, ((b0 & 0x1F) << 6) | (b1 & 0x3F))
        store_i64(pos_ptr, 0, i + 2)
        return 1
    if 0xE0 <= b0 <= 0xEF:
        if i + 2 >= length:
            return -1
        b1 = load_i8(data, i + 1) & 0xFF
        b2 = load_i8(data, i + 2) & 0xFF
        if (b1 & 0xC0) != 0x80 or (b2 & 0xC0) != 0x80:
            return -1
        ch: int = ((b0 & 0x0F) << 12) | ((b1 & 0x3F) << 6) | (b2 & 0x3F)
        if ch < 0x800:
            return -1
        store_i32(out_ptr, 0, ch)
        store_i64(pos_ptr, 0, i + 3)
        return 1
    if 0xF0 <= b0 <= 0xF4:
        if i + 3 >= length:
            return -1
        b1 = load_i8(data, i + 1) & 0xFF
        b2 = load_i8(data, i + 2) & 0xFF
        b3 = load_i8(data, i + 3) & 0xFF
        if (b1 & 0xC0) != 0x80 or (b2 & 0xC0) != 0x80 or (b3 & 0xC0) != 0x80:
            return -1
        ch = ((b0 & 0x07) << 18) | ((b1 & 0x3F) << 12) | ((b2 & 0x3F) << 6) | (b3 & 0x3F)
        if ch < 0x10000 or ch > 0x10FFFF:
            return -1
        store_i32(out_ptr, 0, ch)
        store_i64(pos_ptr, 0, i + 4)
        return 1
    return -1


def _ucs4_len(text) -> int:
    text = py_str_payload(text)
    if ptr_is_null(text):
        return -1
    raw = py_str_utf8(text)
    byte_len = py_str_byte_len(text)
    count: int = 0
    i: int = 0
    ch_slot = stack_alloc(8)
    pos_slot = stack_alloc(8)
    while i < byte_len:
        store_i64(pos_slot, 0, i)
        ok = _utf8_next_u4(raw, byte_len, pos_slot, ch_slot)
        if ok <= 0:
            _value_error(cstr("invalid UTF-8 string data"))
            return -1
        i = load_i64(pos_slot, 0)
        count += 1
    return count


@c_abi_typed_export("PyUnicode_DecodeASCII", "ptr", ("ptr", "i64", "ptr"))
def PyUnicode_DecodeASCII(text, size: int, errors) -> c_ptr:
    return _decode(text, size, cstr("ascii"), errors)


@c_abi_typed_export("PyUnicode_DecodeLatin1", "ptr", ("ptr", "i64", "ptr"))
def PyUnicode_DecodeLatin1(text, size: int, errors) -> c_ptr:
    return _decode(text, size, cstr("latin-1"), errors)


@c_abi_typed_export("PyUnicode_DecodeUTF16", "ptr", ("ptr", "i64", "ptr", "ptr"))
def PyUnicode_DecodeUTF16(text, size: int, errors, byteorder) -> c_ptr:
    return _decode_wide(text, size, errors, byteorder, 2)


@c_abi_typed_export("PyUnicode_DecodeUTF32", "ptr", ("ptr", "i64", "ptr", "ptr"))
def PyUnicode_DecodeUTF32(text, size: int, errors, byteorder) -> c_ptr:
    return _decode_wide(text, size, errors, byteorder, 4)


def _decode_wide(text, size: int, errors, byteorder, width: int) -> c_ptr:
    """``*byteorder`` is -1 for little and 1 for big endian. 0, or NULL, is the
    native order unless the text starts with a byte order mark, which is left
    out of the result. ``*byteorder`` receives the order in use at the end."""
    order: int = 0
    if not ptr_is_null(byteorder):
        order = load_i32(byteorder, 0)
    marked: int = 0
    if order == 0 and size >= width and not ptr_is_null(text):
        mark: int = (load_i8(text, 0) & 0xFF) | ((load_i8(text, 1) & 0xFF) << 8)
        if width == 4:
            mark = mark | ((load_i8(text, 2) & 255) << 16) | ((load_i8(text, 3) & 255) << 24)
        if mark == 0xFEFF:
            order = -1
        elif mark == (0xFFFE if width == 2 else 0xFFFE0000):
            order = 1
        marked = 0 if order == 0 else 1
    # Every target is little-endian.
    encoding = cstr("utf-16-be") if order > 0 else cstr("utf-16-le")
    if width == 4:
        encoding = cstr("utf-32-be") if order > 0 else cstr("utf-32-le")
    result = _decode(text, size, encoding, errors)
    if ptr_is_null(result):
        return null()
    if marked != 0:
        # Decoded with the text, so that an error names CPython's positions.
        rest = PyUnicode_Substring(result, 1, py_str_len(result))
        py_decref(result)
        result = rest
    if not ptr_is_null(byteorder):
        store_i32(byteorder, 0, order)
    return result


@c_abi_typed_export("PyUnicode_DecodeUTF8", "ptr", ("ptr", "i64", "ptr"))
def PyUnicode_DecodeUTF8(text, size: int, errors) -> c_ptr:
    return _decode(text, size, cstr("utf-8"), errors)


@c_abi_typed_export("PyUnicode_FromOrdinal", "ptr", ("i32",))
def PyUnicode_FromOrdinal(ordinal: int) -> c_ptr:
    if ordinal < 0 or ordinal > 0x10FFFF:
        _value_error(cstr("unicode ordinal out of range"))
        return null()
    buf = stack_alloc(8)
    store_i32(buf, 0, ordinal)
    return PyUnicode_FromKindAndData(4, buf, 1)  # PyUnicode_4BYTE_KIND


@c_abi_typed_export("PyUnicode_AsLatin1String", "ptr", ("ptr",))
def PyUnicode_AsLatin1String(unicode) -> c_ptr:
    return _encode(unicode, cstr("latin-1"), cstr("strict"))


@c_abi_typed_export("PyUnicode_AsEncodedString", "ptr", ("ptr", "ptr", "ptr"))
def PyUnicode_AsEncodedString(obj, encoding, errors) -> c_ptr:
    return _encode(obj, encoding, errors)


def _kind_supported(kind: int) -> int:
    if kind == 1 or kind == 2 or kind == 4:
        return 1
    return 0


def _read_kind(buffer, kind: int, i: int) -> int:
    if kind == 1:
        return load_i8(ptr_add(buffer, i), 0) & 0xFF
    if kind == 2:
        lo: int = load_i8(ptr_add(buffer, i * 2), 0) & 0xFF
        hi: int = load_i8(ptr_add(buffer, i * 2 + 1), 0) & 0xFF
        return lo | (hi << 8)
    return load_i32(ptr_add(buffer, i * 4), 0)


@c_abi_typed_export("PyUnicode_FromKindAndData", "ptr", ("i32", "ptr", "i64"))
def PyUnicode_FromKindAndData(kind: int, buffer, size: int) -> c_ptr:
    if size < 0:
        _value_error(cstr("negative unicode size"))
        return null()
    if size == 0:
        return py_str_new(cstr(""), 0)
    if ptr_is_null(buffer):
        _value_error(cstr("NULL unicode data with nonzero size"))
        return null()
    if _kind_supported(kind) == 0:
        _value_error(cstr("unsupported unicode kind"))
        return null()
    byte_len: int = 0
    i: int = 0
    while i < size:
        byte_len = byte_len + _utf8_codepoint_len(_read_kind(buffer, kind, i))
        i += 1
    utf8 = PyMem_Malloc(byte_len)
    if ptr_is_null(utf8):
        PyErr_NoMemory()
        return null()
    pos: int = 0
    i = 0
    while i < size:
        n = _utf8_write(ptr_add(utf8, pos), _read_kind(buffer, kind, i))
        pos = pos + n
        i += 1
    out = py_str_new(utf8, byte_len)
    PyMem_Free(utf8)
    if ptr_is_null(out):
        PyErr_NoMemory()
    return out


@c_abi_typed_export("PyUnicode_AsUCS4", "ptr", ("ptr", "ptr", "i64", "i32"))
def PyUnicode_AsUCS4(unicode, buffer, buflen: int, copy_null: int) -> c_ptr:
    unicode = py_str_payload(unicode)
    if ptr_is_null(unicode):
        _type_error(cstr("expected str"))
        return null()
    if ptr_is_null(buffer):
        _type_error(cstr("expected UCS4 buffer"))
        return null()
    if buflen < 0:
        _raise_system_error(cstr("negative UCS4 buffer length"))
        return null()
    length = _ucs4_len(unicode)
    if length < 0:
        return null()
    required = length + (1 if copy_null != 0 else 0)
    if buflen < required:
        _raise_system_error(cstr("string is longer than the UCS4 buffer"))
        return null()
    raw = py_str_utf8(unicode)
    byte_len = py_str_byte_len(unicode)
    pos: int = 0
    out_idx: int = 0
    ch_slot = stack_alloc(8)
    while pos < byte_len:
        pos_slot = stack_alloc(8)
        store_i64(pos_slot, 0, pos)
        ok = _utf8_next_u4(raw, byte_len, pos_slot, ch_slot)
        if ok <= 0:
            _value_error(cstr("invalid UTF-8 string data"))
            return null()
        pos = load_i64(pos_slot, 0)
        store_i32(ptr_add(buffer, out_idx * 4), 0, load_i32(ch_slot, 0))
        out_idx += 1
    if copy_null != 0:
        store_i32(ptr_add(buffer, out_idx * 4), 0, 0)
    return buffer


@c_abi_typed_export("PyUnicode_AsUCS4Copy", "ptr", ("ptr",))
def PyUnicode_AsUCS4Copy(unicode) -> c_ptr:
    unicode = py_str_payload(unicode)
    if ptr_is_null(unicode):
        _type_error(cstr("expected str"))
        return null()
    length = _ucs4_len(unicode)
    if length < 0:
        return null()
    buffer = PyMem_Malloc((length + 1) * 4)
    if ptr_is_null(buffer):
        PyErr_NoMemory()
        return null()
    if PyUnicode_AsUCS4(unicode, buffer, length + 1, 1) == null():
        PyMem_Free(buffer)
        return null()
    return buffer


def _raise_system_error(message) -> None:
    py_raise_owned(py_exc_new(64, message))  # SystemError


@c_abi_typed_export("PyUnicode_Decode", "ptr", ("ptr", "i64", "ptr", "ptr"))
def PyUnicode_Decode(text, size: int, encoding, errors) -> c_ptr:
    return _decode(text, size, encoding, errors)


@c_abi_typed_export("PyUnicode_FromEncodedObject", "ptr", ("ptr", "ptr", "ptr"))
def PyUnicode_FromEncodedObject(obj, encoding, errors) -> c_ptr:
    """str(obj, encoding, errors): bytes or any object that exports a buffer."""
    if ptr_is_null(obj):
        PyErr_BadInternalCall()
        return null()
    codec = _codec_argument(encoding)
    handler = _codec_argument(errors)
    result = null()
    if py_err_occurred() == 0:
        result = py_bytes_decode_with_encoding(obj, codec, handler)
    py_decref(codec)
    py_decref(handler)
    return result


# --- PyUnicode_New / KIND -------------------------------------------

@c_abi_typed_export("PyUnicode_New", "ptr", ("i64", "i64"))
def PyUnicode_New(size: int, maxchar: int) -> c_ptr:
    if size < 0:
        py_raise_owned(py_exc_new(7, cstr("negative PyUnicode_New size")))  # PY_EXC_SYSTEMERROR
        return null()
    if size == 0:
        return py_str_new(cstr(""), 0)
    if maxchar < 128:
        # The caller writes the characters before anyone else sees the str.
        made = py_str_new_ascii(null(), size)
        if not ptr_is_null(made):
            memset(ptr_add(made, 40), 0, size)  # PYSTROBJECT_DATA_OFFSET
        return made
    py_raise_owned(
        py_exc_new(11, cstr("PyUnicode_New storage for characters above 127 is not supported"))
    )  # PY_EXC_NOTIMPLEMENTEDERROR
    return null()


@c_abi_typed_export("PyUnicode_KIND", "i32", ("ptr",))
def PyUnicode_KIND(op) -> int:
    return 1
