"""bytes and bytearray methods as members of their type objects.

py_class installs one native function per operation below in the bytes and
in the bytearray type object's namespace. The native function binder binds
each call to the method's CPython 3.15 signature (py_bytes_member_signature),
so getattr, bound methods, ``bytes.upper(b)`` and receivers of unknown
static type reach one implementation. The installing entry has already
checked that the receiver is exactly the type owning the member; results
that CPython types after the receiver (``bytearray(b"a").upper()``) take its
family. Every argument conversion that can run user code (``__index__``,
truthiness) happens before the receiver's payload is read.

An instance reaches ``find`` and bytearray's append, extend, insert, pop and
reverse through the bound-method operations in py_obj_ops_dispatch first,
which need no type object; the members here serve the types themselves.

Operations 41-64 are the special methods, ``find``, ``fromhex`` and
``maketrans``; 65-83 belong to bytearray only (py_bytes_member_owned). A
bytes subclass reaches the bytes members through its MRO; py_class passes the
exact bytes its instance holds (py_bytes_payload) as the receiver, and the
bound ``self`` (argument 0) stays the instance for the messages that name its
type.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYBYTEARRAYOBJECT_CAPACITY_OFFSET,
    PYBYTEARRAYOBJECT_DATA_OFFSET,
    PYBYTEARRAYOBJECT_EXPORTS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_DICT,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_TUPLE,
)
from pcc.unsafe import (
    cstr,
    define_global_ptr_null,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    memcpy,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i8,
    store_i32,
    strlen,
)

py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)
py_bytes_concat = extern("py_bytes_concat", (c_ptr, c_ptr), c_ptr)
py_bytes_join = extern("py_bytes_join", (c_ptr, c_ptr), c_ptr)
py_bytes_repeat = extern("py_bytes_repeat", (c_ptr, c_int64), c_ptr)
py_bytearray_payload = extern("py_bytearray_payload", (c_ptr,), c_ptr)
py_bytes_mod = extern("py_bytes_mod", (c_ptr, c_ptr), c_ptr)
py_bytes_from_obj = extern("py_bytes_from_obj", (c_ptr,), c_ptr)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)
py_obj_le = extern("py_obj_le", (c_ptr, c_ptr), c_int64)
py_obj_gt = extern("py_obj_gt", (c_ptr, c_ptr), c_int64)
py_obj_ge = extern("py_obj_ge", (c_ptr, c_ptr), c_int64)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_obj_subscript = extern("py_obj_subscript", (c_ptr, c_ptr), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_bytes_family_new = extern("py_bytes_family_new", (c_ptr, c_ptr, c_int64), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytearray_take = extern("py_bytearray_take", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_bytes_upper = extern("py_bytes_upper", (c_ptr,), c_ptr)
py_bytes_lower = extern("py_bytes_lower", (c_ptr,), c_ptr)
py_bytes_strip = extern("py_bytes_strip", (c_ptr,), c_ptr)
py_bytes_lstrip = extern("py_bytes_lstrip", (c_ptr,), c_ptr)
py_bytes_rstrip = extern("py_bytes_rstrip", (c_ptr,), c_ptr)
py_bytes_strip_chars = extern("py_bytes_strip_chars", (c_ptr, c_ptr), c_ptr)
py_bytes_lstrip_chars = extern("py_bytes_lstrip_chars", (c_ptr, c_ptr), c_ptr)
py_bytes_rstrip_chars = extern("py_bytes_rstrip_chars", (c_ptr, c_ptr), c_ptr)
py_bytes_split_full = extern("py_bytes_split_full", (c_ptr, c_ptr, c_ptr, c_int64), c_ptr)
py_bytes_decode_with_encoding = extern("py_bytes_decode_with_encoding", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_isdigit = extern("py_str_isdigit", (c_ptr,), c_int64)
py_str_isalpha = extern("py_str_isalpha", (c_ptr,), c_int64)
py_str_isspace = extern("py_str_isspace", (c_ptr,), c_int64)
py_str_isalnum = extern("py_str_isalnum", (c_ptr,), c_int64)
py_str_isupper = extern("py_str_isupper", (c_ptr,), c_int64)
py_str_islower = extern("py_str_islower", (c_ptr,), c_int64)
py_str_isascii = extern("py_str_isascii", (c_ptr,), c_int64)
py_str_istitle = extern("py_str_istitle", (c_ptr,), c_int64)
py_member_signature_new = extern("py_member_signature_new", (c_int64,), c_ptr)
py_member_formal = extern("py_member_formal", (c_ptr, c_int64, c_ptr, c_int64, c_ptr), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
pcc_list_append_new = extern("pcc_list_append_new", (c_ptr, c_ptr), c_void)
py_join_items = extern("py_join_items", (c_ptr,), c_ptr)
pcc_capi_exporter_bytes = extern("pcc_capi_exporter_bytes", (c_ptr,), c_ptr)
py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_slice_index_i64 = extern("py_slice_index_i64", (c_ptr, c_int64), c_int64)
py_obj_has_index = extern("py_obj_has_index", (c_ptr,), c_int64)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_builtin_len = extern("py_builtin_len", (c_ptr,), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
_memcmp = extern("memcmp", (c_ptr, c_ptr, c_int64), c_int32)
pcc_byte_find = extern("pcc_byte_find", (c_ptr, c_int64, c_ptr, c_int64), c_int64)
pcc_byte_rfind = extern("pcc_byte_rfind", (c_ptr, c_int64, c_ptr, c_int64), c_int64)
_buffer_replace = extern("pcc_buffer_replace", (c_ptr, c_int64, c_ptr, c_int64, c_ptr, c_int64,
                                               c_ptr, c_int64, c_int64, c_int64), c_int64)
pcc_byte_occurrences = extern("pcc_byte_occurrences", (c_ptr, c_int64, c_ptr, c_int64), c_int64)
pcc_hex_digits = extern("pcc_hex_digits", (c_ptr, c_ptr, c_int64), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_argument_error = extern("py_raise_argument_error", (c_ptr, c_ptr), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_named_error = extern("py_raise_named_error", (c_int64, c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_index = extern("py_obj_index", (c_ptr,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_setitem = extern("py_obj_setitem", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_delitem = extern("py_obj_delitem", (c_ptr, c_ptr), c_int64)
py_obj_set_slice = extern("py_obj_set_slice", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_obj_del_slice = extern("py_obj_del_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_bytes_fromhex = extern("py_bytes_fromhex", (c_ptr,), c_ptr)
py_bytes_maketrans = extern("py_bytes_maketrans", (c_ptr, c_ptr), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_builtin_type_construct = extern("py_builtin_type_construct", (c_int64, c_ptr, c_ptr), c_ptr)
py_bytearray_from_obj = extern("py_bytearray_from_obj", (c_ptr,), c_ptr)
py_bytearray_append = extern("py_bytearray_append", (c_ptr, c_ptr), c_ptr)
py_bytearray_clear = extern("py_bytearray_clear", (c_ptr,), c_void)
py_bytearray_extend = extern("py_bytearray_extend", (c_ptr, c_ptr), c_ptr)
py_bytearray_insert = extern("py_bytearray_insert", (c_ptr, c_ptr, c_ptr), c_ptr)
py_bytearray_pop = extern("py_bytearray_pop", (c_ptr, c_ptr), c_ptr)
py_bytearray_reverse = extern("py_bytearray_reverse", (c_ptr,), c_void)
py_memoryview_new = extern("py_memoryview_new", (c_ptr,), c_ptr)
py_bytearray_member_view = extern("py_bytearray_member_view", (c_ptr, c_ptr), c_ptr)
py_str_concat_parts = extern("py_str_concat_parts", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_memoryview_member_call = extern("py_memoryview_member_call", (c_int64, c_ptr, c_ptr), c_ptr)

_EXC_VALUE_ERROR = 2
_EXC_TYPE_ERROR = 3
_EXC_INDEX_ERROR = 5
_EXC_OVERFLOW_ERROR = 15
_EXC_BUFFER_ERROR = 62
_MAX_INDEX = 9223372036854775807

# Native binder parameter kinds (py_func signature v1).
_SIG_POSITIONAL = 0
_SIG_POSITIONAL_ONLY = 1
_SIG_VAR_POSITIONAL = 3
_SIG_VAR_KEYWORD = 4

_BYTES_MEMBER_CAPITALIZE = 1
_BYTES_MEMBER_CENTER = 2
_BYTES_MEMBER_COUNT = 3
_BYTES_MEMBER_DECODE = 4
_BYTES_MEMBER_ENDSWITH = 5
_BYTES_MEMBER_EXPANDTABS = 6
_BYTES_MEMBER_HEX = 7
_BYTES_MEMBER_INDEX = 8
_BYTES_MEMBER_ISALNUM = 9
_BYTES_MEMBER_ISALPHA = 10
_BYTES_MEMBER_ISASCII = 11
_BYTES_MEMBER_ISDIGIT = 12
_BYTES_MEMBER_ISLOWER = 13
_BYTES_MEMBER_ISSPACE = 14
_BYTES_MEMBER_ISTITLE = 15
_BYTES_MEMBER_ISUPPER = 16
_BYTES_MEMBER_JOIN = 17
_BYTES_MEMBER_LJUST = 18
_BYTES_MEMBER_LOWER = 19
_BYTES_MEMBER_LSTRIP = 20
_BYTES_MEMBER_PARTITION = 21
_BYTES_MEMBER_REMOVEPREFIX = 22
_BYTES_MEMBER_REMOVESUFFIX = 23
_BYTES_MEMBER_REPLACE = 24
_BYTES_MEMBER_RFIND = 25
_BYTES_MEMBER_RINDEX = 26
_BYTES_MEMBER_RJUST = 27
_BYTES_MEMBER_RPARTITION = 28
_BYTES_MEMBER_RSPLIT = 29
_BYTES_MEMBER_RSTRIP = 30
_BYTES_MEMBER_SPLIT = 31
_BYTES_MEMBER_SPLITLINES = 32
_BYTES_MEMBER_STARTSWITH = 33
_BYTES_MEMBER_STRIP = 34
_BYTES_MEMBER_SWAPCASE = 35
_BYTES_MEMBER_TITLE = 36
_BYTES_MEMBER_TRANSLATE = 37
_BYTES_MEMBER_UPPER = 38
_BYTES_MEMBER_ZFILL = 39
_BYTES_MEMBER_TAKE_BYTES = 40  # bytearray only
# 41-58, 62 and 65-70 are slot wrappers in CPython (bytes.__add__ "requires a
# 'bytes' object"), the others method descriptors (bytes.__bytes__ "doesn't
# apply to"). bytes alone owns 55, 59 and 60; bytearray alone 65-83.
_BYTES_MEMBER_LEN = 41
_BYTES_MEMBER_ADD = 42
_BYTES_MEMBER_MUL = 43
_BYTES_MEMBER_RMUL = 44
_BYTES_MEMBER_MOD = 45
_BYTES_MEMBER_RMOD = 46
_BYTES_MEMBER_EQ = 47
_BYTES_MEMBER_NE = 48
_BYTES_MEMBER_LT = 49
_BYTES_MEMBER_LE = 50
_BYTES_MEMBER_GT = 51
_BYTES_MEMBER_GE = 52
_BYTES_MEMBER_CONTAINS = 53
_BYTES_MEMBER_GETITEM = 54
_BYTES_MEMBER_HASH = 55
_BYTES_MEMBER_REPR = 56
_BYTES_MEMBER_STR = 57
_BYTES_MEMBER_ITER = 58
_BYTES_MEMBER_GETNEWARGS = 59
_BYTES_MEMBER_BYTES = 60
_BYTES_MEMBER_FIND = 61
_BYTES_MEMBER_BUFFER = 62
_BYTES_MEMBER_FROMHEX = 63  # a classmethod
_BYTES_MEMBER_MAKETRANS = 64  # a staticmethod
_BYTES_MEMBER_SETITEM = 65
_BYTES_MEMBER_DELITEM = 66
_BYTES_MEMBER_IADD = 67
_BYTES_MEMBER_IMUL = 68
_BYTES_MEMBER_INIT = 69
_BYTES_MEMBER_RELEASE_BUFFER = 70
_BYTES_MEMBER_ALLOC = 71
_BYTES_MEMBER_REDUCE = 72
_BYTES_MEMBER_REDUCE_EX = 73
_BYTES_MEMBER_SIZEOF = 74
_BYTES_MEMBER_APPEND = 75
_BYTES_MEMBER_CLEAR = 76
_BYTES_MEMBER_COPY = 77
_BYTES_MEMBER_EXTEND = 78
_BYTES_MEMBER_INSERT = 79
_BYTES_MEMBER_POP = 80
_BYTES_MEMBER_REMOVE = 81
_BYTES_MEMBER_RESIZE = 82
_BYTES_MEMBER_REVERSE = 83

# py_memoryview_runtime's members: the exporting object, and release().
_VIEW_MEMBER_OBJ = 1
_VIEW_MEMBER_RELEASE = 13

# bytes.hex's ``sep`` has no representable default: an omitted separator
# differs from every passed value, None included (which has no len()). The
# binder default is this private object, made once and never released.
define_global_ptr_null("pcc_bytes_hex_no_separator")


@c_abi_export("py_bytes_member_name")
def py_bytes_member_name(operation: int):
    """The method name of bytes member ``operation`` (a static C string)."""
    if operation == _BYTES_MEMBER_CAPITALIZE:
        return cstr("capitalize")
    if operation == _BYTES_MEMBER_CENTER:
        return cstr("center")
    if operation == _BYTES_MEMBER_COUNT:
        return cstr("count")
    if operation == _BYTES_MEMBER_DECODE:
        return cstr("decode")
    if operation == _BYTES_MEMBER_ENDSWITH:
        return cstr("endswith")
    if operation == _BYTES_MEMBER_EXPANDTABS:
        return cstr("expandtabs")
    if operation == _BYTES_MEMBER_HEX:
        return cstr("hex")
    if operation == _BYTES_MEMBER_INDEX:
        return cstr("index")
    if operation == _BYTES_MEMBER_ISALNUM:
        return cstr("isalnum")
    if operation == _BYTES_MEMBER_ISALPHA:
        return cstr("isalpha")
    if operation == _BYTES_MEMBER_ISASCII:
        return cstr("isascii")
    if operation == _BYTES_MEMBER_ISDIGIT:
        return cstr("isdigit")
    if operation == _BYTES_MEMBER_ISLOWER:
        return cstr("islower")
    if operation == _BYTES_MEMBER_ISSPACE:
        return cstr("isspace")
    if operation == _BYTES_MEMBER_ISTITLE:
        return cstr("istitle")
    if operation == _BYTES_MEMBER_ISUPPER:
        return cstr("isupper")
    if operation == _BYTES_MEMBER_JOIN:
        return cstr("join")
    if operation == _BYTES_MEMBER_LJUST:
        return cstr("ljust")
    if operation == _BYTES_MEMBER_LOWER:
        return cstr("lower")
    if operation == _BYTES_MEMBER_LSTRIP:
        return cstr("lstrip")
    if operation == _BYTES_MEMBER_PARTITION:
        return cstr("partition")
    if operation == _BYTES_MEMBER_REMOVEPREFIX:
        return cstr("removeprefix")
    if operation == _BYTES_MEMBER_REMOVESUFFIX:
        return cstr("removesuffix")
    if operation == _BYTES_MEMBER_REPLACE:
        return cstr("replace")
    if operation == _BYTES_MEMBER_RFIND:
        return cstr("rfind")
    if operation == _BYTES_MEMBER_RINDEX:
        return cstr("rindex")
    if operation == _BYTES_MEMBER_RJUST:
        return cstr("rjust")
    if operation == _BYTES_MEMBER_RPARTITION:
        return cstr("rpartition")
    if operation == _BYTES_MEMBER_RSPLIT:
        return cstr("rsplit")
    if operation == _BYTES_MEMBER_RSTRIP:
        return cstr("rstrip")
    if operation == _BYTES_MEMBER_SPLIT:
        return cstr("split")
    if operation == _BYTES_MEMBER_SPLITLINES:
        return cstr("splitlines")
    if operation == _BYTES_MEMBER_STARTSWITH:
        return cstr("startswith")
    if operation == _BYTES_MEMBER_STRIP:
        return cstr("strip")
    if operation == _BYTES_MEMBER_SWAPCASE:
        return cstr("swapcase")
    if operation == _BYTES_MEMBER_TITLE:
        return cstr("title")
    if operation == _BYTES_MEMBER_TRANSLATE:
        return cstr("translate")
    if operation == _BYTES_MEMBER_UPPER:
        return cstr("upper")
    if operation == _BYTES_MEMBER_TAKE_BYTES:
        return cstr("take_bytes")
    if operation == _BYTES_MEMBER_FIND:
        return cstr("find")
    if operation >= _BYTES_MEMBER_BUFFER:
        # The names of operations 62-83, in order, each NUL-terminated.
        name = cstr(
            "__buffer__\x00fromhex\x00maketrans\x00__setitem__\x00__delitem__\x00__iadd__\x00__imul__\x00"
            "__init__\x00__release_buffer__\x00__alloc__\x00__reduce__\x00__reduce_ex__\x00__sizeof__\x00"
            "append\x00clear\x00copy\x00extend\x00insert\x00pop\x00remove\x00resize\x00reverse\x00")
        while operation > _BYTES_MEMBER_BUFFER:
            name = ptr_add(name, strlen(name) + 1)
            operation = operation - 1
        return name
    if operation >= _BYTES_MEMBER_LEN:
        return _special_member_name(operation)
    return cstr("zfill")


def _is_search(operation: int) -> int:
    if (operation == _BYTES_MEMBER_COUNT or operation == _BYTES_MEMBER_INDEX
            or operation == _BYTES_MEMBER_RFIND or operation == _BYTES_MEMBER_RINDEX
            or operation == _BYTES_MEMBER_FIND):
        return 1
    return 0


def _is_affix_test(operation: int) -> int:
    if operation == _BYTES_MEMBER_STARTSWITH or operation == _BYTES_MEMBER_ENDSWITH:
        return 1
    return 0


def _is_strip(operation: int) -> int:
    if (operation == _BYTES_MEMBER_STRIP or operation == _BYTES_MEMBER_LSTRIP
            or operation == _BYTES_MEMBER_RSTRIP):
        return 1
    return 0


def _is_justify(operation: int) -> int:
    if (operation == _BYTES_MEMBER_CENTER or operation == _BYTES_MEMBER_LJUST
            or operation == _BYTES_MEMBER_RJUST):
        return 1
    return 0


def _special_member_name(operation: int):
    if operation == _BYTES_MEMBER_LEN:
        return cstr("__len__")
    if operation == _BYTES_MEMBER_ADD:
        return cstr("__add__")
    if operation == _BYTES_MEMBER_MUL:
        return cstr("__mul__")
    if operation == _BYTES_MEMBER_RMUL:
        return cstr("__rmul__")
    if operation == _BYTES_MEMBER_MOD:
        return cstr("__mod__")
    if operation == _BYTES_MEMBER_RMOD:
        return cstr("__rmod__")
    if operation == _BYTES_MEMBER_EQ:
        return cstr("__eq__")
    if operation == _BYTES_MEMBER_NE:
        return cstr("__ne__")
    if operation == _BYTES_MEMBER_LT:
        return cstr("__lt__")
    if operation == _BYTES_MEMBER_LE:
        return cstr("__le__")
    if operation == _BYTES_MEMBER_GT:
        return cstr("__gt__")
    if operation == _BYTES_MEMBER_GE:
        return cstr("__ge__")
    if operation == _BYTES_MEMBER_CONTAINS:
        return cstr("__contains__")
    if operation == _BYTES_MEMBER_GETITEM:
        return cstr("__getitem__")
    if operation == _BYTES_MEMBER_HASH:
        return cstr("__hash__")
    if operation == _BYTES_MEMBER_REPR:
        return cstr("__repr__")
    if operation == _BYTES_MEMBER_STR:
        return cstr("__str__")
    if operation == _BYTES_MEMBER_ITER:
        return cstr("__iter__")
    if operation == _BYTES_MEMBER_GETNEWARGS:
        return cstr("__getnewargs__")
    return cstr("__bytes__")


@c_abi_export("py_bytes_member_is_slot")
def py_bytes_member_is_slot(operation: int) -> int:
    """1 for a bytes member CPython implements as a slot wrapper."""
    if operation >= _BYTES_MEMBER_LEN and operation <= _BYTES_MEMBER_ITER:
        return 1
    if operation >= _BYTES_MEMBER_SETITEM and operation <= _BYTES_MEMBER_RELEASE_BUFFER:
        return 1
    return 1 if operation == _BYTES_MEMBER_BUFFER else 0


@c_abi_export("py_bytes_member_owned")
def py_bytes_member_owned(operation: int, tag: int) -> int:
    """1 when the type ``tag``, bytes or bytearray, has member ``operation``."""
    if (operation == _BYTES_MEMBER_HASH or operation == _BYTES_MEMBER_GETNEWARGS
            or operation == _BYTES_MEMBER_BYTES):
        return 1 if tag == PY_TYPE_BYTES else 0
    if operation == _BYTES_MEMBER_TAKE_BYTES or operation >= _BYTES_MEMBER_SETITEM:
        return 1 if tag == PY_TYPE_BYTEARRAY else 0
    return 1


@c_abi_export("py_bytes_member_binding")
def py_bytes_member_binding(operation: int) -> int:
    """How member ``operation`` binds: 0 as a method, 1 as a classmethod, 2
    as a staticmethod."""
    if operation == _BYTES_MEMBER_FROMHEX:
        return 1
    return 2 if operation == _BYTES_MEMBER_MAKETRANS else 0


def _special_member_binary(operation: int) -> int:
    """1 for a special member taking one operand after ``self``."""
    return 1 if operation >= _BYTES_MEMBER_ADD and operation <= _BYTES_MEMBER_GETITEM else 0


def _member_formal_count(operation: int) -> int:
    if _is_search(operation) != 0 or _is_affix_test(operation) != 0:
        return 4
    if operation == _BYTES_MEMBER_SETITEM or operation == _BYTES_MEMBER_INIT or operation == _BYTES_MEMBER_INSERT:
        return 3
    if operation >= _BYTES_MEMBER_BUFFER:
        if (operation == _BYTES_MEMBER_ALLOC or operation == _BYTES_MEMBER_REDUCE
                or operation == _BYTES_MEMBER_SIZEOF or operation == _BYTES_MEMBER_CLEAR
                or operation == _BYTES_MEMBER_COPY or operation == _BYTES_MEMBER_REVERSE):
            return 1
        return 2
    if operation >= _BYTES_MEMBER_LEN:
        return 2 if _special_member_binary(operation) != 0 else 1
    if operation == _BYTES_MEMBER_REPLACE:
        return 4
    if (_is_justify(operation) != 0 or operation == _BYTES_MEMBER_DECODE
            or operation == _BYTES_MEMBER_HEX or operation == _BYTES_MEMBER_SPLIT
            or operation == _BYTES_MEMBER_RSPLIT or operation == _BYTES_MEMBER_TRANSLATE):
        return 3
    if (_is_strip(operation) != 0 or operation == _BYTES_MEMBER_JOIN
            or operation == _BYTES_MEMBER_PARTITION or operation == _BYTES_MEMBER_RPARTITION
            or operation == _BYTES_MEMBER_REMOVEPREFIX or operation == _BYTES_MEMBER_REMOVESUFFIX
            or operation == _BYTES_MEMBER_ZFILL or operation == _BYTES_MEMBER_EXPANDTABS
            or operation == _BYTES_MEMBER_SPLITLINES or operation == _BYTES_MEMBER_TAKE_BYTES):
        return 2
    return 1


def _int_formal(signature, index: int, name, kind: int, value: int) -> int:
    default = py_int_from_i64(value)
    if ptr_is_null(default) != 0:
        return -1
    status: int = py_member_formal(signature, index, name, kind, default)
    py_decref(default)
    return status


def _text_formal(signature, index: int, name, kind: int, text) -> int:
    default = py_str_new(text, strlen(text))
    if ptr_is_null(default) != 0:
        return -1
    status: int = py_member_formal(signature, index, name, kind, default)
    py_decref(default)
    return status


def _bytes_formal(signature, index: int, name, kind: int, text) -> int:
    default = py_bytes_new(text, strlen(text))
    if ptr_is_null(default) != 0:
        return -1
    status: int = py_member_formal(signature, index, name, kind, default)
    py_decref(default)
    return status


def _hex_no_separator():
    """The private default of bytes.hex's ``sep`` (borrowed)."""
    marker = global_load_ptr("pcc_bytes_hex_no_separator")
    if ptr_is_null(marker) == 0:
        return marker
    # Type construction runs under the builtin-type mutex: one writer.
    marker = py_tuple_new(1)
    if ptr_is_null(marker) != 0:
        return null()
    py_tuple_set_item(marker, 0, global_load_ptr("py_None"))
    global_store_ptr("pcc_bytes_hex_no_separator", marker)
    return marker


@c_abi_export("py_bytes_member_signature")
def py_bytes_member_signature(operation: int):
    """CPython's signature of bytes member ``operation`` for the native binder, NEW."""
    signature = py_member_signature_new(_member_formal_count(operation))
    if ptr_is_null(signature) != 0:
        return null()
    none = global_load_ptr("py_None")
    first = cstr("self")
    if operation == _BYTES_MEMBER_FROMHEX:
        first = cstr("type")
    elif operation == _BYTES_MEMBER_MAKETRANS:
        first = cstr("frm")
    status: int = py_member_formal(signature, 0, first, _SIG_POSITIONAL_ONLY, null())
    if operation >= _BYTES_MEMBER_BUFFER:
        status = status | _later_member_formals(signature, operation)
    elif _is_search(operation) != 0:
        status = status | py_member_formal(signature, 1, cstr("sub"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _BYTES_MEMBER_STARTSWITH:
        status = status | py_member_formal(signature, 1, cstr("prefix"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _BYTES_MEMBER_ENDSWITH:
        status = status | py_member_formal(signature, 1, cstr("suffix"), _SIG_POSITIONAL_ONLY, null())
    if _is_search(operation) != 0 or _is_affix_test(operation) != 0:
        status = status | py_member_formal(signature, 2, cstr("start"), _SIG_POSITIONAL_ONLY, none)
        status = status | py_member_formal(signature, 3, cstr("end"), _SIG_POSITIONAL_ONLY, none)
    elif _is_justify(operation) != 0:
        status = status | py_member_formal(signature, 1, cstr("width"), _SIG_POSITIONAL_ONLY, null())
        status = status | _bytes_formal(signature, 2, cstr("fillchar"), _SIG_POSITIONAL_ONLY, cstr(" "))
    elif operation == _BYTES_MEMBER_DECODE:
        status = status | _text_formal(signature, 1, cstr("encoding"), _SIG_POSITIONAL, cstr("utf-8"))
        status = status | _text_formal(signature, 2, cstr("errors"), _SIG_POSITIONAL, cstr("strict"))
    elif operation == _BYTES_MEMBER_HEX:
        marker = _hex_no_separator()
        if ptr_is_null(marker) != 0:
            py_decref(signature)
            return null()
        status = status | py_member_formal(signature, 1, cstr("sep"), _SIG_POSITIONAL, marker)
        status = status | _int_formal(signature, 2, cstr("bytes_per_sep"), _SIG_POSITIONAL, 1)
    elif operation == _BYTES_MEMBER_SPLIT or operation == _BYTES_MEMBER_RSPLIT:
        status = status | py_member_formal(signature, 1, cstr("sep"), _SIG_POSITIONAL, none)
        status = status | _int_formal(signature, 2, cstr("maxsplit"), _SIG_POSITIONAL, -1)
    elif operation == _BYTES_MEMBER_TRANSLATE:
        status = status | py_member_formal(signature, 1, cstr("table"), _SIG_POSITIONAL_ONLY, null())
        status = status | _bytes_formal(signature, 2, cstr("delete"), _SIG_POSITIONAL, cstr(""))
    elif operation == _BYTES_MEMBER_REPLACE:
        status = status | py_member_formal(signature, 1, cstr("old"), _SIG_POSITIONAL_ONLY, null())
        status = status | py_member_formal(signature, 2, cstr("new"), _SIG_POSITIONAL_ONLY, null())
        status = status | _int_formal(signature, 3, cstr("count"), _SIG_POSITIONAL, -1)
    elif _is_strip(operation) != 0:
        status = status | py_member_formal(signature, 1, cstr("bytes"), _SIG_POSITIONAL_ONLY, none)
    elif operation == _BYTES_MEMBER_JOIN:
        status = status | py_member_formal(signature, 1, cstr("iterable_of_bytes"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _BYTES_MEMBER_PARTITION or operation == _BYTES_MEMBER_RPARTITION:
        status = status | py_member_formal(signature, 1, cstr("sep"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _BYTES_MEMBER_REMOVEPREFIX:
        status = status | py_member_formal(signature, 1, cstr("prefix"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _BYTES_MEMBER_REMOVESUFFIX:
        status = status | py_member_formal(signature, 1, cstr("suffix"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _BYTES_MEMBER_ZFILL:
        status = status | py_member_formal(signature, 1, cstr("width"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _BYTES_MEMBER_EXPANDTABS:
        status = status | _int_formal(signature, 1, cstr("tabsize"), _SIG_POSITIONAL, 8)
    elif operation == _BYTES_MEMBER_SPLITLINES:
        status = status | py_member_formal(signature, 1, cstr("keepends"), _SIG_POSITIONAL,
                                           global_load_ptr("py_False"))
    elif operation == _BYTES_MEMBER_TAKE_BYTES:
        status = status | py_member_formal(signature, 1, cstr("n"), _SIG_POSITIONAL_ONLY, none)
    elif operation == _BYTES_MEMBER_CONTAINS or operation == _BYTES_MEMBER_GETITEM:
        status = status | py_member_formal(signature, 1, cstr("key"), _SIG_POSITIONAL_ONLY, null())
    elif _special_member_binary(operation) != 0:
        status = status | py_member_formal(signature, 1, cstr("value"), _SIG_POSITIONAL_ONLY, null())
    if status != 0:
        py_decref(signature)
        return null()
    return signature


def _later_member_formals(signature, operation: int) -> int:
    """The formals of members 62-83 after the first."""
    if operation == _BYTES_MEMBER_INIT:
        status: int = py_member_formal(signature, 1, cstr("args"), _SIG_VAR_POSITIONAL, null())
        return status | py_member_formal(signature, 2, cstr("kwargs"), _SIG_VAR_KEYWORD, null())
    if operation == _BYTES_MEMBER_REDUCE_EX:
        return _int_formal(signature, 1, cstr("proto"), _SIG_POSITIONAL_ONLY, 0)
    if operation == _BYTES_MEMBER_POP:
        return _int_formal(signature, 1, cstr("index"), _SIG_POSITIONAL_ONLY, -1)
    count: int = _member_formal_count(operation)
    if count == 1:
        return 0
    name = cstr("value")
    if operation == _BYTES_MEMBER_BUFFER:
        name = cstr("flags")
    elif operation == _BYTES_MEMBER_FROMHEX:
        name = cstr("string")
    elif operation == _BYTES_MEMBER_MAKETRANS:
        name = cstr("to")
    elif operation == _BYTES_MEMBER_SETITEM or operation == _BYTES_MEMBER_DELITEM:
        name = cstr("key")
    elif operation == _BYTES_MEMBER_RELEASE_BUFFER:
        name = cstr("buffer")
    elif operation == _BYTES_MEMBER_APPEND:
        name = cstr("item")
    elif operation == _BYTES_MEMBER_EXTEND:
        name = cstr("iterable_of_ints")
    elif operation == _BYTES_MEMBER_INSERT:
        name = cstr("index")
    elif operation == _BYTES_MEMBER_RESIZE:
        name = cstr("size")
    status = py_member_formal(signature, 1, name, _SIG_POSITIONAL_ONLY, null())
    if operation == _BYTES_MEMBER_SETITEM:
        status = status | py_member_formal(signature, 2, cstr("value"), _SIG_POSITIONAL_ONLY, null())
    elif operation == _BYTES_MEMBER_INSERT:
        status = status | py_member_formal(signature, 2, cstr("item"), _SIG_POSITIONAL_ONLY, null())
    return status


# ---- argument helpers --------------------------------------------------------


def _arg(args, index: int):
    """Bound argument ``index``, borrowed. ``args`` points at the words of a
    member's arguments, receiver first: the items of the argument tuple, or
    the slots of a vector call. The caller keeps them until the call returns."""
    return load_ptr(args, index * C_POINTER_SIZE)


def _tag(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return -1
    return load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _bytes_like(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    return 0 if ptr_is_null(py_bytes_data_ptr(value)) != 0 else 1


def _require_bytes_like(value) -> int:
    """0 for a bytes-like ``value``; else CPython's TypeError and -1."""
    if _bytes_like(value) != 0:
        return 0
    if py_err_occurred() != 0:
        return -1  # A memoryview whose elements are not adjacent.
    py_raise_type_named_error(cstr("a bytes-like object is required, not '"), value, cstr("'"))
    return -1


def _raise(kind: int, message):
    py_raise_owned(py_exc_new(kind, message))
    return null()


def _bool(bit: int):
    result = py_bool_from_bit(bit)
    py_incref(result)
    return result


def _is_none(value) -> int:
    if ptr_is_null(value) != 0:
        return 1
    return 1 if ptr_eq(value, global_load_ptr("py_None")) != 0 else 0


def _append_text(buffer, position: int, text) -> int:
    length: int = strlen(text)
    index: int = 0
    while index < length:
        store_i8(buffer, position + index, load_i8(text, index))
        index = index + 1
    store_i8(buffer, position + length, 0)
    return position + length


def _append_decimal(buffer, position: int, value: int) -> int:
    digits = stack_alloc(24)
    count: int = 0
    remaining: int = value
    if remaining < 0:
        store_i8(buffer, position, 45)
        position = position + 1
        remaining = 0 - remaining
    while count == 0 or remaining > 0:
        store_i8(digits, count, 48 + remaining % 10)
        remaining = remaining // 10
        count = count + 1
    while count > 0:
        count = count - 1
        store_i8(buffer, position, load_i8(digits, count))
        position = position + 1
    store_i8(buffer, position, 0)
    return position


def _same_bytes(left, right, length: int) -> int:
    return 1 if length <= 0 or _memcmp(left, right, length) == 0 else 0


def _ascii_lower(byte: int) -> int:
    return byte + 32 if byte >= 65 and byte <= 90 else byte


def _ascii_upper(byte: int) -> int:
    return byte - 32 if byte >= 97 and byte <= 122 else byte


# ---- search ------------------------------------------------------------------
# CPython's ADJUST_INDICES, then stringlib find/rfind/count over [start, end).
_SEARCH_FIND = 0
_SEARCH_RFIND = 1
_SEARCH_COUNT = 2


def _clamp_end(end: int, length: int) -> int:
    if end > length:
        return length
    if end < 0:
        end = end + length
        if end < 0:
            return 0
    return end


def _clamp_start(start: int, length: int) -> int:
    if start < 0:
        start = start + length
        if start < 0:
            return 0
    return start


def _search(data, length: int, sub, sub_length: int, start: int, end: int, mode: int) -> int:
    end = _clamp_end(end, length)
    start = _clamp_start(start, length)
    if mode == _SEARCH_COUNT:
        if end - start < sub_length:
            return 0
        if sub_length == 0:
            return end - start + 1
        return pcc_byte_occurrences(ptr_add(data, start), end - start, sub, sub_length)
    if end - start < sub_length:
        return -1
    at: int = -1
    if mode == _SEARCH_FIND:
        at = pcc_byte_find(ptr_add(data, start), end - start, sub, sub_length)
    else:
        at = pcc_byte_rfind(ptr_add(data, start), end - start, sub, sub_length)
    return -1 if at < 0 else start + at


def _bound(value, default: int) -> int:
    """A method's optional slice bound: None or an ``__index__`` value."""
    return py_method_bound_i64(value, default)


def _search_member(operation: int, receiver, args):
    # The slice bounds convert first; the subsection is checked afterwards.
    start: int = _bound(_arg(args, 2), 0)
    if py_err_occurred() != 0:
        return null()
    end: int = _bound(_arg(args, 3), _MAX_INDEX)
    if py_err_occurred() != 0:
        return null()
    sub_arg = _arg(args, 1)
    single = stack_alloc(8)
    sub = single
    sub_length: int = 1
    if _bytes_like(sub_arg) != 0:
        sub = py_bytes_data_ptr(sub_arg)
        sub_length = py_bytes_len(sub_arg)
    else:
        indexed: int = py_obj_has_index(sub_arg)
        if py_err_occurred() != 0:
            return null()
        if indexed == 0:
            py_raise_type_named_error(
                cstr("argument should be integer or bytes-like object, not '"), sub_arg, cstr("'"))
            return null()
        byte: int = py_slice_index_i64(sub_arg, 0)
        if py_err_occurred() != 0:
            return null()
        if byte < 0 or byte > 255:
            return _raise(_EXC_VALUE_ERROR, cstr("byte must be in range(0, 256)"))
        store_i8(single, 0, byte)
    mode: int = _SEARCH_FIND
    if operation == _BYTES_MEMBER_COUNT:
        mode = _SEARCH_COUNT
    elif operation == _BYTES_MEMBER_RFIND or operation == _BYTES_MEMBER_RINDEX:
        mode = _SEARCH_RFIND
    found: int = _search(py_bytes_data_ptr(receiver), py_bytes_len(receiver), sub, sub_length,
                         start, end, mode)
    if found < 0 and (operation == _BYTES_MEMBER_INDEX or operation == _BYTES_MEMBER_RINDEX):
        return _raise(_EXC_VALUE_ERROR, cstr("subsection not found"))
    return py_int_from_i64(found)


def _tail_match(receiver, affix, start: int, end: int, at_end: int) -> int:
    data = py_bytes_data_ptr(receiver)
    length: int = py_bytes_len(receiver)
    affix_data = py_bytes_data_ptr(affix)
    affix_length: int = py_bytes_len(affix)
    end = _clamp_end(end, length)
    start = _clamp_start(start, length)
    if at_end == 0:
        if start > length - affix_length:
            return 0
    else:
        if end - start < affix_length or start > length:
            return 0
        if end - affix_length > start:
            start = end - affix_length
    if end - start < affix_length:
        return 0
    return _same_bytes(ptr_add(data, start), affix_data, affix_length)


def _affix_member(operation: int, receiver, args):
    start: int = _bound(_arg(args, 2), 0)
    if py_err_occurred() != 0:
        return null()
    end: int = _bound(_arg(args, 3), _MAX_INDEX)
    if py_err_occurred() != 0:
        return null()
    at_end: int = 1 if operation == _BYTES_MEMBER_ENDSWITH else 0
    affix = _arg(args, 1)
    if _tag(affix) == PY_TYPE_TUPLE:
        count: int = py_tuple_len(affix)
        index: int = 0
        while index < count:
            item = _arg(ptr_add(affix, PYTUPLEOBJECT_ITEMS_OFFSET), index)
            if _require_bytes_like(item) != 0:
                return null()
            if _tail_match(receiver, item, start, end, at_end) != 0:
                return _bool(1)
            index = index + 1
        return _bool(0)
    if _bytes_like(affix) == 0:
        if py_err_occurred() != 0:
            return null()
        prefix = cstr("startswith first arg must be bytes or a tuple of bytes, not ")
        if at_end != 0:
            prefix = cstr("endswith first arg must be bytes or a tuple of bytes, not ")
        py_raise_type_named_error(prefix, affix, cstr(""))
        return null()
    return _bool(_tail_match(receiver, affix, start, end, at_end))


# ---- transforms ----------------------------------------------------------------
_CASE_CAPITALIZE = 0
_CASE_SWAPCASE = 1
_CASE_TITLE = 2


def _case_member(receiver, mode: int):
    length: int = py_bytes_len(receiver)
    out = py_bytes_family_new(receiver, null(), length)
    if ptr_is_null(out) != 0:
        return null()
    source = py_bytes_data_ptr(receiver)
    target = py_bytes_data_ptr(out)
    previous_cased: int = 0
    index: int = 0
    while index < length:
        byte: int = load_i8(source, index) & 255
        lower: int = 1 if byte >= 97 and byte <= 122 else 0
        upper: int = 1 if byte >= 65 and byte <= 90 else 0
        if mode == _CASE_CAPITALIZE:
            byte = _ascii_upper(byte) if index == 0 else _ascii_lower(byte)
        elif mode == _CASE_SWAPCASE:
            if lower != 0:
                byte = byte - 32
            elif upper != 0:
                byte = byte + 32
        else:
            if lower != 0:
                if previous_cased == 0:
                    byte = byte - 32
                previous_cased = 1
            elif upper != 0:
                if previous_cased != 0:
                    byte = byte + 32
                previous_cased = 1
            else:
                previous_cased = 0
        store_i8(target, index, byte)
        index = index + 1
    return out


def _predicate_member(operation: int, receiver):
    result: int = 0
    if operation == _BYTES_MEMBER_ISALNUM:
        result = py_str_isalnum(receiver)
    elif operation == _BYTES_MEMBER_ISALPHA:
        result = py_str_isalpha(receiver)
    elif operation == _BYTES_MEMBER_ISASCII:
        result = py_str_isascii(receiver)
    elif operation == _BYTES_MEMBER_ISDIGIT:
        result = py_str_isdigit(receiver)
    elif operation == _BYTES_MEMBER_ISLOWER:
        result = py_str_islower(receiver)
    elif operation == _BYTES_MEMBER_ISSPACE:
        result = py_str_isspace(receiver)
    elif operation == _BYTES_MEMBER_ISTITLE:
        result = py_str_istitle(receiver)
    else:
        result = py_str_isupper(receiver)
    return _bool(1 if result != 0 else 0)


def _fill_error(operation: int, fill):
    message = stack_alloc(160)
    position: int = _append_text(message, 0, py_bytes_member_name(operation))
    tag: int = _tag(fill)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        position = _append_text(message, position,
                                cstr("(): argument 2 must be a byte string of length 1, not a "))
        position = _append_text(message, position,
                                cstr("bytes") if tag == PY_TYPE_BYTES else cstr("bytearray"))
        position = _append_text(message, position, cstr(" object of length "))
        _append_decimal(message, position, py_bytes_len(fill))
        return _raise(_EXC_TYPE_ERROR, message)
    _append_text(message, position, cstr("() argument 2 must be a byte string of length 1, not "))
    py_raise_type_named_error(message, fill, cstr(""))
    return null()


def _pad(receiver, left: int, right: int, fill: int):
    length: int = py_bytes_len(receiver)
    out = py_bytes_family_new(receiver, null(), left + length + right)
    if ptr_is_null(out) != 0:
        return null()
    source = py_bytes_data_ptr(receiver)
    target = py_bytes_data_ptr(out)
    index: int = 0
    while index < left:
        store_i8(target, index, fill)
        index = index + 1
    index = 0
    while index < length:
        store_i8(target, left + index, load_i8(source, index))
        index = index + 1
    index = 0
    while index < right:
        store_i8(target, left + length + index, fill)
        index = index + 1
    return out


def _justify_member(operation: int, receiver, args):
    width: int = py_obj_index_i64(_arg(args, 1))
    if py_err_occurred() != 0:
        return null()
    fill = _arg(args, 2)
    tag: int = _tag(fill)
    if (tag != PY_TYPE_BYTES and tag != PY_TYPE_BYTEARRAY) or py_bytes_len(fill) != 1:
        return _fill_error(operation, fill)
    byte: int = load_i8(py_bytes_data_ptr(fill), 0) & 255
    length: int = py_bytes_len(receiver)
    margin: int = 0 if width <= length else width - length
    if operation == _BYTES_MEMBER_LJUST:
        return _pad(receiver, 0, margin, byte)
    if operation == _BYTES_MEMBER_RJUST:
        return _pad(receiver, margin, 0, byte)
    left: int = margin // 2 + (margin & width & 1)
    return _pad(receiver, left, margin - left, byte)


def _zfill_member(receiver, args):
    width: int = py_obj_index_i64(_arg(args, 1))
    if py_err_occurred() != 0:
        return null()
    length: int = py_bytes_len(receiver)
    margin: int = 0 if width <= length else width - length
    out = _pad(receiver, margin, 0, 48)
    if ptr_is_null(out) != 0 or margin == 0 or length == 0:
        return out
    target = py_bytes_data_ptr(out)
    sign: int = load_i8(target, margin) & 255
    if sign == 43 or sign == 45:
        store_i8(target, 0, sign)
        store_i8(target, margin, 48)
    return out


def _expandtabs_member(receiver, args):
    tabsize: int = py_obj_index_i64(_arg(args, 1))
    if py_err_occurred() != 0:
        return null()
    data = py_bytes_data_ptr(receiver)
    length: int = py_bytes_len(receiver)
    size: int = 0
    column: int = 0
    index: int = 0
    while index < length:
        byte: int = load_i8(data, index) & 255
        if byte == 9:
            if tabsize > 0:
                step: int = tabsize - column % tabsize
                column = column + step
                size = size + step
        else:
            column = column + 1
            size = size + 1
            if byte == 10 or byte == 13:
                column = 0
        index = index + 1
    out = py_bytes_family_new(receiver, null(), size)
    if ptr_is_null(out) != 0:
        return null()
    data = py_bytes_data_ptr(receiver)
    target = py_bytes_data_ptr(out)
    position: int = 0
    column = 0
    index = 0
    while index < length:
        byte = load_i8(data, index) & 255
        if byte == 9:
            if tabsize > 0:
                spaces: int = tabsize - column % tabsize
                column = column + spaces
                while spaces > 0:
                    store_i8(target, position, 32)
                    position = position + 1
                    spaces = spaces - 1
        else:
            store_i8(target, position, byte)
            position = position + 1
            column = column + 1
            if byte == 10 or byte == 13:
                column = 0
        index = index + 1
    return out


def _hex_digit(value: int) -> int:
    return 48 + value if value < 10 else 87 + value


def _hex_text_separator(sep) -> int:
    """The ASCII byte of a one-character str separator, or -1 with CPython's error."""
    text = py_str_payload(sep)
    data = ptr_add(text, PYSTROBJECT_DATA_OFFSET)
    size: int = load_i64(text, PYSTROBJECT_BYTE_LEN_OFFSET)
    characters: int = 0
    index: int = 0
    while index < size:
        if (load_i8(data, index) & 192) != 128:
            characters = characters + 1
        index = index + 1
    if characters != 1:
        _raise(_EXC_VALUE_ERROR, cstr("sep must be length 1."))
        return -1
    if size != 1:
        _raise(_EXC_VALUE_ERROR, cstr("sep must be ASCII."))
        return -1
    return load_i8(data, 0) & 255


def _hex_member(receiver, args):
    # bytes_per_sep converts before the separator is examined.
    group: int = py_obj_index_i64(_arg(args, 2))
    if py_err_occurred() != 0:
        return null()
    sep = _arg(args, 1)
    separator: int = 0
    if ptr_eq(sep, _hex_no_separator()) != 0:
        group = 0
    elif ptr_is_null(py_str_payload(sep)) == 0:
        separator = _hex_text_separator(sep)
        if separator < 0:
            return null()
    elif _tag(sep) == PY_TYPE_BYTES:
        if py_bytes_len(sep) != 1:
            return _raise(_EXC_VALUE_ERROR, cstr("sep must be length 1."))
        separator = load_i8(py_bytes_data_ptr(sep), 0) & 255
    else:
        size: int = py_builtin_len(sep)
        if py_err_occurred() != 0:
            return null()
        if size != 1:
            return _raise(_EXC_VALUE_ERROR, cstr("sep must be length 1."))
        return _raise(_EXC_TYPE_ERROR, cstr("sep must be str or bytes."))
    data = py_bytes_data_ptr(receiver)
    length: int = py_bytes_len(receiver)
    width: int = group if group >= 0 else 0 - group
    if width >= length:
        group = 0
    total: int = length * 2
    if group != 0:
        total = total + (length - 1) // width
    if group == 0:
        out = py_str_new(null(), total)
        if ptr_is_null(out) == 0:
            pcc_hex_digits(ptr_add(out, PYSTROBJECT_DATA_OFFSET), data, length)
        return out
    # A bytes object is the scratch buffer for the ASCII digits.
    scratch = py_bytes_family_new(receiver, null(), total)
    if ptr_is_null(scratch) != 0:
        return null()
    buffer = py_bytes_data_ptr(scratch)
    position: int = 0
    index: int = 0
    while index < length:
        # Positive groups count from the right end, negative from the left.
        if group != 0 and index > 0:
            boundary: int = (length - index) % width if group > 0 else index % width
            if boundary == 0:
                store_i8(buffer, position, separator)
                position = position + 1
        byte: int = load_i8(data, index) & 255
        store_i8(buffer, position, _hex_digit(byte >> 4))
        store_i8(buffer, position + 1, _hex_digit(byte & 15))
        position = position + 2
        index = index + 1
    out = py_str_new(buffer, position)
    py_decref(scratch)
    return out


def _partition_member(operation: int, receiver, args):
    sep = _arg(args, 1)
    if _require_bytes_like(sep) != 0:
        return null()
    sep_length: int = py_bytes_len(sep)
    if sep_length == 0:
        return _raise(_EXC_VALUE_ERROR, cstr("empty separator"))
    data = py_bytes_data_ptr(receiver)
    length: int = py_bytes_len(receiver)
    reverse: int = 1 if operation == _BYTES_MEMBER_RPARTITION else 0
    found: int = _search(data, length, py_bytes_data_ptr(sep), sep_length, 0, length,
                         _SEARCH_RFIND if reverse != 0 else _SEARCH_FIND)
    result = py_tuple_new(3)
    if ptr_is_null(result) != 0:
        return null()
    # bytes.partition returns the caller's own separator object.
    keep: int = 1 if found >= 0 and _tag(receiver) == PY_TYPE_BYTES else 0
    index: int = 0
    while index < 3:
        if keep != 0 and index == 1:
            py_tuple_set_item(result, 1, sep)
            index = 2
        offset: int = 0
        size: int = 0
        if found >= 0:
            if index == 1:
                offset = found
                size = sep_length
            elif index == 2:
                offset = found + sep_length
                size = length - offset
            else:
                size = found
        elif (index == 0 and reverse == 0) or (index == 2 and reverse != 0):
            size = length
        # Allocation may run the collector; reread the receiver's payload.
        part = py_bytes_family_new(receiver, ptr_add(py_bytes_data_ptr(receiver), offset), size)
        if ptr_is_null(part) != 0:
            py_decref(result)
            return null()
        py_tuple_set_item(result, index, part)
        py_decref(part)
        index = index + 1
    return result


def _remove_affix_member(operation: int, receiver, args):
    affix = _arg(args, 1)
    if _require_bytes_like(affix) != 0:
        return null()
    data = py_bytes_data_ptr(receiver)
    length: int = py_bytes_len(receiver)
    affix_length: int = py_bytes_len(affix)
    offset: int = 0
    size: int = length
    if affix_length > 0 and affix_length <= length:
        if operation == _BYTES_MEMBER_REMOVEPREFIX:
            if _same_bytes(data, py_bytes_data_ptr(affix), affix_length) != 0:
                offset = affix_length
                size = length - affix_length
        elif _same_bytes(ptr_add(data, length - affix_length), py_bytes_data_ptr(affix),
                         affix_length) != 0:
            size = length - affix_length
    return py_bytes_family_new(receiver, ptr_add(data, offset), size)


def _replace_member(receiver, args):
    old = _arg(args, 1)
    if _require_bytes_like(old) != 0:
        return null()
    new_value = _arg(args, 2)
    if _require_bytes_like(new_value) != 0:
        return null()
    limit: int = py_obj_index_i64(_arg(args, 3))
    if py_err_occurred() != 0:
        return null()
    return _replace(receiver, old, new_value, _MAX_INDEX if limit < 0 else limit)


@c_abi_export("py_bytes_replace")
def py_bytes_replace(receiver, old, new_value):
    if _require_bytes_like(old) != 0 or _require_bytes_like(new_value) != 0:
        return null()
    return _replace(receiver, old, new_value, _MAX_INDEX)


def _frozen_bytes(value):
    """Snapshot an admitted buffer, bypassing a subclass's __bytes__."""
    if _tag(value) != PY_TYPE_BYTES and _tag(value) != PY_TYPE_BYTEARRAY and _tag(value) != PY_TYPE_MEMORYVIEW:
        payload = py_bytes_payload(value)
        if ptr_is_null(payload):
            payload = py_bytearray_payload(value)
        if not ptr_is_null(payload):
            return py_bytes_from_obj(payload)
    return py_bytes_from_obj(value)


def _replace(receiver, old, new_value, limit: int):
    """Keep both passes on the same bytes even when an argument is mutable."""
    source = _frozen_bytes(receiver)
    if ptr_is_null(source):
        return null()
    needle = _frozen_bytes(old)
    if ptr_is_null(needle):
        py_decref(source)
        return null()
    replacement = _frozen_bytes(new_value)
    result = null()
    if not ptr_is_null(replacement):
        result = _replace_frozen(receiver, source, needle, replacement, limit)
        py_decref(replacement)
    py_decref(needle)
    py_decref(source)
    return result


def _replace_frozen(receiver, source, old, replacement, limit: int):
    length: int = py_bytes_len(source)
    m: int = py_bytes_len(old)
    k: int = py_bytes_len(replacement)
    if _tag(receiver) == PY_TYPE_BYTES and (
            limit == 0 or m > length or (m == 0 and k == 0)
            or (m > 0 and pcc_byte_find(py_bytes_data_ptr(source), length, py_bytes_data_ptr(old), m) < 0)):
        py_incref(receiver)
        return receiver
    total: int = _buffer_replace(null(), _MAX_INDEX, py_bytes_data_ptr(source), length,
                                 py_bytes_data_ptr(old), m, py_bytes_data_ptr(replacement), k, limit, 1)
    if total < 0:
        return _raise(_EXC_OVERFLOW_ERROR, cstr("replace bytes is too long"))
    out = py_bytes_family_new(receiver, null(), total)
    if ptr_is_null(out):
        return null()
    written: int = _buffer_replace(py_bytes_data_ptr(out), total, py_bytes_data_ptr(source), length,
                                   py_bytes_data_ptr(old), m, py_bytes_data_ptr(replacement), k, limit, 1)
    if written != total:
        py_decref(out)
        return _raise(_EXC_BUFFER_ERROR, cstr("buffer changed during replace"))
    return out


@c_abi_export("py_bytes_join_members")
def py_bytes_join_members(items):
    """Normalize mutable buffers and custom exporters outside the list lock."""
    tag: int = _tag(items)
    count: int = py_tuple_len(items) if tag == PY_TYPE_TUPLE else py_list_len(items)
    # The items, with the bytes of those that export a buffer in their place.
    members = py_list_new(0)
    if ptr_is_null(members) != 0:
        return null()
    index: int = 0
    while index < count:
        item = py_tuple_get(items, index) if tag == PY_TYPE_TUPLE else py_list_get(items, index)
        if ptr_is_null(item):
            py_decref(members)
            return null()
        if _bytes_like(item) == 0:
            exported = null()
            if py_err_occurred() == 0:
                exported = pcc_capi_exporter_bytes(item)
            if ptr_is_null(exported) != 0:
                py_clear_exception()
                message = stack_alloc(64)
                position: int = _append_text(message, 0, cstr("sequence item "))
                position = _append_decimal(message, position, index)
                _append_text(message, position, cstr(": expected a bytes-like object, "))
                py_raise_type_named_error(message, item, cstr(" found"))
                py_decref(item)
                py_decref(members)
                return null()
            py_decref(item)
            item = exported
        elif _tag(item) != PY_TYPE_BYTES:
            frozen = _frozen_bytes(item)
            py_decref(item)
            if ptr_is_null(frozen):
                py_decref(members)
                return null()
            item = frozen
        pcc_list_append_new(members, item)
        if py_err_occurred() != 0:
            py_decref(members)
            return null()
        index += 1
    return members


def _join_member(receiver, args):
    items = py_join_items(_arg(args, 1))
    if ptr_is_null(items) != 0:
        return null()
    out = py_bytes_join(receiver, items)
    py_decref(items)
    return out


def _strip_member(operation: int, receiver, args):
    chars = _arg(args, 1)
    if _is_none(chars) != 0:
        if operation == _BYTES_MEMBER_STRIP:
            return py_bytes_strip(receiver)
        if operation == _BYTES_MEMBER_LSTRIP:
            return py_bytes_lstrip(receiver)
        return py_bytes_rstrip(receiver)
    if _require_bytes_like(chars) != 0:
        return null()
    if operation == _BYTES_MEMBER_STRIP:
        return py_bytes_strip_chars(receiver, chars)
    if operation == _BYTES_MEMBER_LSTRIP:
        return py_bytes_lstrip_chars(receiver, chars)
    return py_bytes_rstrip_chars(receiver, chars)


def _splitlines_member(receiver, args):
    keepends: int = py_obj_truthy(_arg(args, 1))
    if py_err_occurred() != 0:
        return null()
    result = py_list_new(0)
    if ptr_is_null(result) != 0:
        return null()
    length: int = py_bytes_len(receiver)
    start: int = 0
    while start < length:
        data = py_bytes_data_ptr(receiver)
        stop: int = start
        while stop < length and (load_i8(data, stop) & 255) != 10 and (load_i8(data, stop) & 255) != 13:
            stop = stop + 1
        following: int = stop
        if stop < length:
            following = stop + 1
            if (load_i8(data, stop) & 255) == 13 and following < length and (load_i8(data, following) & 255) == 10:
                following = following + 1
        line = py_bytes_family_new(receiver, ptr_add(data, start),
                                   (following if keepends != 0 else stop) - start)
        if ptr_is_null(line) != 0:
            py_decref(result)
            return null()
        pcc_list_append_new(result, line)
        start = following
    return result


def _translate_member(receiver, args):
    # ``delete`` converts before the table is examined, as in CPython.
    delete = _arg(args, 2)
    if _require_bytes_like(delete) != 0:
        return null()
    table = _arg(args, 1)
    if _is_none(table) == 0:
        if _require_bytes_like(table) != 0:
            return null()
        if py_bytes_len(table) != 256:
            return _raise(_EXC_VALUE_ERROR, cstr("translation table must be 256 characters long"))
    removed = stack_alloc(256)
    index: int = 0
    while index < 256:
        store_i8(removed, index, 0)
        index = index + 1
    delete_data = py_bytes_data_ptr(delete)
    delete_length: int = py_bytes_len(delete)
    index = 0
    while index < delete_length:
        store_i8(removed, load_i8(delete_data, index) & 255, 1)
        index = index + 1
    data = py_bytes_data_ptr(receiver)
    length: int = py_bytes_len(receiver)
    kept: int = 0
    index = 0
    if delete_length == 0:
        kept = length
        index = length
    while index < length:
        if load_i8(removed, load_i8(data, index) & 255) == 0:
            kept = kept + 1
        index = index + 1
    out = py_bytes_family_new(receiver, null(), kept)
    if ptr_is_null(out) != 0:
        return null()
    data = py_bytes_data_ptr(receiver)
    target = py_bytes_data_ptr(out)
    mapping = null()
    if _is_none(table) == 0:
        mapping = py_bytes_data_ptr(table)
    written: int = 0
    index = 0
    if delete_length == 0 and ptr_is_null(mapping) == 0:
        while index < length:
            store_i8(target, index, load_i8(mapping, load_i8(data, index) & 255))
            index = index + 1
    while index < length:
        byte: int = load_i8(data, index) & 255
        if load_i8(removed, byte) == 0:
            if ptr_is_null(mapping) == 0:
                byte = load_i8(mapping, byte) & 255
            store_i8(target, written, byte)
            written = written + 1
        index = index + 1
    return out


def _decode_member(receiver, args):
    encoding = py_str_payload(_arg(args, 1))
    if ptr_is_null(encoding) != 0:
        py_raise_argument_error(cstr("decode() argument 'encoding' must be str, not "), _arg(args, 1))
        return null()
    errors = py_str_payload(_arg(args, 2))
    if ptr_is_null(errors) != 0:
        py_raise_argument_error(cstr("decode() argument 'errors' must be str, not "), _arg(args, 2))
        return null()
    return py_bytes_decode_with_encoding(receiver, encoding, errors)


def _take_bytes_member(receiver, args):
    """bytearray.take_bytes(n=None, /): the first ``n`` bytes, or all of them,
    removed from the receiver."""
    limit = _arg(args, 1)
    everything: int = _is_none(limit)
    wanted: int = 0
    if everything == 0:
        if py_obj_has_index(limit) == 0:
            if py_err_occurred() != 0:
                return null()
            return _raise(_EXC_TYPE_ERROR, cstr("n must be an integer or None"))
        wanted = py_obj_index_i64(limit)
        if py_err_occurred() != 0:
            return null()
    while True:
        length: int = py_bytes_len(receiver)
        count: int = wanted
        if everything != 0:
            count = length
        elif count < 0:
            count = count + length
        if count < 0 or count > length:
            message = stack_alloc(96)
            at: int = _append_text(message, 0, cstr("can't take "))
            at = _append_decimal(message, at, count)
            at = _append_text(message, at, cstr(" bytes outside size "))
            _append_decimal(message, at, length)
            return _raise(_EXC_INDEX_ERROR, message)
        taken = py_bytes_new(null(), count)
        if ptr_is_null(taken) != 0:
            return null()
        status: int = py_bytearray_take(receiver, taken, length, count)
        if status == 0:
            return taken
        py_decref(taken)
        if status < 0:
            return null()


@c_abi_export("py_bytes_member_call")
def py_bytes_member_call(operation: int, receiver, args):
    """Bytes member ``operation`` on exact bytes/bytearray ``receiver``, NEW."""
    if operation == _BYTES_MEMBER_UPPER:
        return py_bytes_upper(receiver)
    if operation == _BYTES_MEMBER_LOWER:
        return py_bytes_lower(receiver)
    if operation == _BYTES_MEMBER_CAPITALIZE:
        return _case_member(receiver, _CASE_CAPITALIZE)
    if operation == _BYTES_MEMBER_SWAPCASE:
        return _case_member(receiver, _CASE_SWAPCASE)
    if operation == _BYTES_MEMBER_TITLE:
        return _case_member(receiver, _CASE_TITLE)
    if operation >= _BYTES_MEMBER_ISALNUM and operation <= _BYTES_MEMBER_ISUPPER:
        return _predicate_member(operation, receiver)
    if _is_search(operation) != 0:
        return _search_member(operation, receiver, args)
    if _is_affix_test(operation) != 0:
        return _affix_member(operation, receiver, args)
    if _is_justify(operation) != 0:
        return _justify_member(operation, receiver, args)
    if _is_strip(operation) != 0:
        return _strip_member(operation, receiver, args)
    if operation == _BYTES_MEMBER_SPLIT or operation == _BYTES_MEMBER_RSPLIT:
        return py_bytes_split_full(receiver, _arg(args, 1), _arg(args, 2),
                                   1 if operation == _BYTES_MEMBER_RSPLIT else 0)
    if operation == _BYTES_MEMBER_PARTITION or operation == _BYTES_MEMBER_RPARTITION:
        return _partition_member(operation, receiver, args)
    if operation == _BYTES_MEMBER_REMOVEPREFIX or operation == _BYTES_MEMBER_REMOVESUFFIX:
        return _remove_affix_member(operation, receiver, args)
    if operation == _BYTES_MEMBER_REPLACE:
        return _replace_member(receiver, args)
    if operation == _BYTES_MEMBER_JOIN:
        return _join_member(receiver, args)
    if operation == _BYTES_MEMBER_ZFILL:
        return _zfill_member(receiver, args)
    if operation == _BYTES_MEMBER_EXPANDTABS:
        return _expandtabs_member(receiver, args)
    if operation == _BYTES_MEMBER_HEX:
        return _hex_member(receiver, args)
    if operation == _BYTES_MEMBER_SPLITLINES:
        return _splitlines_member(receiver, args)
    if operation == _BYTES_MEMBER_TRANSLATE:
        return _translate_member(receiver, args)
    if operation == _BYTES_MEMBER_DECODE:
        return _decode_member(receiver, args)
    if operation == _BYTES_MEMBER_TAKE_BYTES:
        return _take_bytes_member(receiver, args)
    if operation == _BYTES_MEMBER_BUFFER:
        return _buffer_member(receiver, _arg(args, 1), _arg(args, 0))
    if operation >= _BYTES_MEMBER_SETITEM:
        return _bytearray_member(operation, receiver, args)
    if operation >= _BYTES_MEMBER_LEN and operation <= _BYTES_MEMBER_BYTES:
        return _special_member(operation, receiver, args)
    return _raise(_EXC_TYPE_ERROR, cstr("unknown bytes member"))


# ---- special methods ---------------------------------------------------------


def _exact_bytes(value):
    """The exact bytes ``value`` is or, for a bytes subclass instance, holds
    (borrowed); NULL for anything else, bytearray included (PyBytes_Check)."""
    if _tag(value) == PY_TYPE_BYTES:
        return value
    return py_bytes_payload(value)


def _not_implemented():
    result = global_load_ptr("py_NotImplemented")
    py_incref(result)
    return result


def _compare_buffer(operation: int, receiver, value):
    """bytearray_richcompare: any buffer compares, by its bytes."""
    if _bytes_like(value) == 0:
        # Not a buffer, or a view whose elements are not adjacent.
        py_clear_exception()
        return _not_implemented()
    left = py_bytes_data_ptr(receiver)
    right = py_bytes_data_ptr(value)
    left_length: int = py_bytes_len(receiver)
    right_length: int = py_bytes_len(value)
    order: int = 0
    index: int = 0
    while order == 0 and index < left_length and index < right_length:
        order = (load_i8(left, index) & 255) - (load_i8(right, index) & 255)
        index = index + 1
    if order == 0:
        order = left_length - right_length
    if operation == _BYTES_MEMBER_EQ:
        return _bool(1 if order == 0 else 0)
    if operation == _BYTES_MEMBER_NE:
        return _bool(1 if order != 0 else 0)
    if operation == _BYTES_MEMBER_LT:
        return _bool(1 if order < 0 else 0)
    if operation == _BYTES_MEMBER_LE:
        return _bool(1 if order <= 0 else 0)
    if operation == _BYTES_MEMBER_GT:
        return _bool(1 if order > 0 else 0)
    return _bool(1 if order >= 0 else 0)


def _compare_member(operation: int, receiver, value):
    """bytes_richcompare: a bool, or NotImplemented for another type."""
    if _tag(receiver) == PY_TYPE_BYTEARRAY:
        return _compare_buffer(operation, receiver, value)
    other = _exact_bytes(value)
    if ptr_is_null(other) != 0:
        return _not_implemented()
    bit: int = 0
    if operation == _BYTES_MEMBER_EQ or operation == _BYTES_MEMBER_NE:
        bit = py_obj_eq(receiver, other)
        if operation == _BYTES_MEMBER_NE:
            bit = 1 if bit == 0 else 0
    elif operation == _BYTES_MEMBER_LT:
        bit = py_obj_lt(receiver, other)
    elif operation == _BYTES_MEMBER_LE:
        bit = py_obj_le(receiver, other)
    elif operation == _BYTES_MEMBER_GT:
        bit = py_obj_gt(receiver, other)
    else:
        bit = py_obj_ge(receiver, other)
    if py_err_occurred() != 0:
        return null()
    return _bool(1 if bit != 0 else 0)


def _concat_error(value, owner):
    """CPython's "can't concat X to Y", Y naming the bound receiver's type."""
    name = py_obj_type_name(owner)
    if ptr_is_null(name) != 0:
        return null()
    count: int = py_str_byte_len(name)
    if count > 200:
        count = 200
    suffix = stack_alloc(208)
    store_i8(suffix, 0, 32)   # " to "
    store_i8(suffix, 1, 116)
    store_i8(suffix, 2, 111)
    store_i8(suffix, 3, 32)
    text = py_str_utf8(name)
    index: int = 0
    while index < count:
        store_i8(suffix, 4 + index, load_i8(text, index))
        index = index + 1
    store_i8(suffix, 4 + count, 0)
    py_raise_type_named_error(cstr("can't concat "), value, suffix)
    py_decref(name)
    return null()


def _concat_member(receiver, value, owner):
    """bytes_concat: any bytes-like right operand, an exact bytes result."""
    tag: int = _tag(value)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return py_bytes_concat(receiver, value)
    other = py_bytes_payload(value)
    if ptr_is_null(other) == 0:
        return py_bytes_concat(receiver, other)
    if _bytes_like(value) == 0:
        py_clear_exception()
        return _concat_error(value, owner)
    copied = py_bytes_from_obj(value)
    if ptr_is_null(copied) != 0:
        return null()
    result = py_bytes_concat(receiver, copied)
    py_decref(copied)
    return result


@c_abi_export("py_bytes_concat_like")
def py_bytes_concat_like(receiver, value, owner):
    """``receiver + value`` for exact bytes or bytearray ``receiver`` and an
    operand that is neither, NEW or NULL with CPython's TypeError. ``owner``
    is the left operand, which keeps ``receiver`` when it is an instance."""
    if is_tagged_int(value) != 0:
        return _concat_error(value, owner)
    return _concat_member(receiver, value, owner)


def _size_argument(value, fits_index: int) -> int:
    """The Py_ssize_t ``value`` stands for by __index__. One too large raises
    OverflowError: a slot wrapper's text when ``fits_index`` is 1, a method
    argument's otherwise. The caller checks py_err_occurred."""
    number = py_obj_index(value)
    if ptr_is_null(number) != 0:
        return 0
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    size: int = py_int_to_i64(number, overflow)
    py_decref(number)
    if load_i32(overflow, 0) == 0:
        return size
    if fits_index != 0:
        py_raise_named_error(_EXC_OVERFLOW_ERROR, cstr("cannot fit '"), value,
                             cstr("' into an index-sized integer"))
    else:
        _raise(_EXC_OVERFLOW_ERROR, cstr("Python int too large to convert to C ssize_t"))
    return 0


def _repeat_member(receiver, value):
    """bytes * n through wrap_indexargfunc: ``n`` converts by __index__."""
    count: int = _size_argument(value, 1)
    if py_err_occurred() != 0:
        return null()
    if count < 0:
        count = 0
    return py_bytes_repeat(receiver, count)


def _bytearray_subclass_repr(owner, storage):
    value = py_bytes_from_obj(storage)
    if ptr_is_null(value) != 0:
        return null()
    shown = py_obj_repr(value)
    py_decref(value)
    if ptr_is_null(shown) != 0:
        return null()
    name = py_obj_type_name(owner)
    left = py_str_new(cstr("("), 1)
    right = py_str_new(cstr(")"), 1)
    result = null()
    if ptr_is_null(name) == 0 and ptr_is_null(left) == 0 and ptr_is_null(right) == 0:
        result = py_str_concat_parts(name, left, shown, right, null(), null())
    py_decref(name)
    py_decref(left)
    py_decref(shown)
    py_decref(right)
    return result


def _special_member(operation: int, receiver, args):
    """Bytes special method ``operation`` (41-60) on exact bytes ``receiver``, NEW."""
    if operation == _BYTES_MEMBER_LEN:
        return py_int_from_i64(py_bytes_len(receiver))
    if operation == _BYTES_MEMBER_HASH:
        hashed: int = py_obj_hash(receiver)
        if py_err_occurred() != 0:
            return null()
        return py_int_from_i64(hashed)
    if operation == _BYTES_MEMBER_REPR or operation == _BYTES_MEMBER_STR:
        if _tag(receiver) == PY_TYPE_BYTEARRAY and ptr_eq(receiver, _arg(args, 0)) == 0:
            return _bytearray_subclass_repr(_arg(args, 0), receiver)
        # bytes_str is bytes_repr unless -b asks for a warning.
        return py_obj_repr(receiver)
    if operation == _BYTES_MEMBER_ITER:
        return py_obj_iter(receiver)
    if operation == _BYTES_MEMBER_BYTES or operation == _BYTES_MEMBER_GETNEWARGS:
        # A subclass returns a plain bytes copy. An exact bytes is its own
        # __bytes__, and copies of length zero or one reuse the value.
        value = receiver
        length: int = py_bytes_len(receiver)
        if length > 1 and (operation == _BYTES_MEMBER_GETNEWARGS or ptr_eq(receiver, _arg(args, 0)) == 0):
            value = py_bytes_new(py_bytes_data_ptr(receiver), length)
            if ptr_is_null(value) != 0:
                return null()
        else:
            py_incref(value)
        if operation == _BYTES_MEMBER_BYTES:
            return value
        result = py_tuple_new(1)
        if ptr_is_null(result) == 0:
            py_tuple_set_item(result, 0, value)
        py_decref(value)
        return result
    value = _arg(args, 1)
    if operation >= _BYTES_MEMBER_EQ and operation <= _BYTES_MEMBER_GE:
        return _compare_member(operation, receiver, value)
    if operation == _BYTES_MEMBER_ADD:
        return _concat_member(receiver, value, _arg(args, 0))
    if operation == _BYTES_MEMBER_MUL or operation == _BYTES_MEMBER_RMUL:
        return _repeat_member(receiver, value)
    if operation == _BYTES_MEMBER_MOD:
        return py_bytes_mod(receiver, value)
    if operation == _BYTES_MEMBER_RMOD:
        # wrap_binaryfunc_r: value % self for a bytes value only; the bound
        # receiver itself is the formatting argument. A bytearray formats
        # only into another bytearray.
        template = value
        if _tag(receiver) != PY_TYPE_BYTEARRAY:
            template = _exact_bytes(value)
        elif _tag(value) != PY_TYPE_BYTEARRAY:
            template = py_bytearray_payload(value)
        if ptr_is_null(template) != 0:
            return _not_implemented()
        return py_bytes_mod(template, _arg(args, 0))
    if operation == _BYTES_MEMBER_CONTAINS:
        found: int = py_obj_contains(receiver, value)
        if py_err_occurred() != 0:
            return null()
        return _bool(1 if found != 0 else 0)
    return py_obj_subscript(receiver, value)


# ---- members both types and bytearray alone gained later (62-83) -----------------


def _none():
    result = global_load_ptr("py_None")
    py_incref(result)
    return result


def _none_unless(status: int):
    """None after a store that reported ``status``, or NULL with its error."""
    if status != 0 or py_err_occurred() != 0:
        if py_err_occurred() == 0:
            _raise(_EXC_TYPE_ERROR, cstr("bytearray item assignment failed"))
        return null()
    return _none()


def _same(receiver):
    if py_err_occurred() != 0:
        return null()
    py_incref(receiver)
    return receiver


def _buffer_member(receiver, flags, owner):
    """__buffer__(flags): a memoryview of ``receiver``."""
    request: int = _size_argument(flags, 0)
    if py_err_occurred() != 0:
        return null()
    if request > 2147483647 or request < -2147483648:
        return _raise(_EXC_OVERFLOW_ERROR, cstr("buffer flags out of range"))
    if (request & 1) != 0 and _tag(receiver) == PY_TYPE_BYTES:  # PyBUF_WRITABLE
        return _raise(_EXC_BUFFER_ERROR, cstr("Object is not writable."))
    if _tag(receiver) == PY_TYPE_BYTEARRAY:
        return py_bytearray_member_view(owner, receiver)
    return py_memoryview_new(receiver)


def _release_buffer_member(receiver, view):
    """__release_buffer__(view): end the export ``view`` holds."""
    if _tag(view) != PY_TYPE_MEMORYVIEW:
        return _raise(_EXC_TYPE_ERROR, cstr("expected a memoryview object"))
    exporter = py_memoryview_member_call(_VIEW_MEMBER_OBJ, view, null())
    if ptr_is_null(exporter) != 0:
        py_clear_exception()
        return _raise(_EXC_VALUE_ERROR, cstr("memoryview's buffer has already been released"))
    matches: int = ptr_eq(exporter, receiver)
    py_decref(exporter)
    if matches == 0:
        return _raise(_EXC_VALUE_ERROR, cstr("memoryview's buffer is not this object"))
    return py_memoryview_member_call(_VIEW_MEMBER_RELEASE, view, null())


@c_abi_export("py_bytes_maketrans_member")
def py_bytes_maketrans_member(args):
    """bytes.maketrans(frm, to): a bytes of 256 bytes, NEW."""
    return py_bytes_maketrans(_arg(args, 0), _arg(args, 1))


@c_abi_export("py_bytes_fromhex_member")
def py_bytes_fromhex_member(cls, tag: int, args):
    """bytes.fromhex or bytearray.fromhex for the class ``cls`` the
    classmethod bound: the type itself gets the value, a subclass gets
    cls(value). NEW, or NULL with the exception set."""
    value = py_bytes_fromhex(_arg(args, 1))
    if ptr_is_null(value) != 0:
        return null()
    if tag == PY_TYPE_BYTEARRAY and ptr_eq(cls, global_load_ptr("pcc_type_cls_bytearray")) != 0:
        copied = py_bytearray_from_obj(value)
        py_decref(value)
        return copied
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_bytes")) != 0:
        return value
    call_args = py_tuple_new(1)
    if ptr_is_null(call_args) != 0:
        py_decref(value)
        return null()
    py_tuple_set_item(call_args, 0, value)
    py_decref(value)
    result = py_obj_call(cls, call_args, null())
    py_decref(call_args)
    return result


@c_abi_export("py_bytearray_iconcat")
def py_bytearray_iconcat(receiver, value, owner):
    """``owner += value`` for an exact bytearray ``receiver``, or an instance
    that keeps it: any buffer extends it in place. NEW ``owner``, or NULL with
    CPython's exception."""
    if is_tagged_int(value) != 0 or _bytes_like(value) == 0:
        if py_err_occurred() != 0:
            return null()
        return _concat_error(value, owner)
    if ptr_eq(receiver, value) != 0 and py_bytes_len(receiver) > 0:
        # bytearray_iconcat holds the operand's buffer while it resizes.
        return _raise(_EXC_BUFFER_ERROR, cstr("Existing exports of data: object cannot be re-sized"))
    extended = py_bytearray_extend(receiver, value)
    if ptr_is_null(extended) != 0:
        return null()
    py_decref(extended)
    return _same(owner)


def _replace_all(receiver, value) -> int:
    """receiver[:] = value."""
    none = global_load_ptr("py_None")
    return py_obj_set_slice(receiver, none, none, none, value)


def _irepeat_member(receiver, value):
    repeated = _repeat_member(receiver, value)
    if ptr_is_null(repeated) != 0:
        return null()
    _replace_all(receiver, repeated)
    py_decref(repeated)
    return _same(receiver)


def _has_text_key(mapping, name) -> int:
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return 0
    found: int = py_dict_contains(mapping, key)
    py_decref(key)
    return 1 if found != 0 else 0


def _init_member(receiver, args):
    """bytearray.__init__(source, encoding, errors): empty ``receiver``, then
    fill it. Arguments the call cannot bind leave it as it was."""
    positional = _arg(args, 1)
    keywords = _arg(args, 2)
    given: int = py_tuple_len(positional)
    known: int = given
    if _tag(keywords) == PY_TYPE_DICT:
        given = given + py_dict_len(keywords)
        known = known + _has_text_key(keywords, cstr("source"))
        known = known + _has_text_key(keywords, cstr("encoding"))
        known = known + _has_text_key(keywords, cstr("errors"))
        if py_err_occurred() != 0:
            return null()
    if given <= 3 and known == given:
        py_bytearray_clear(receiver)
        if py_err_occurred() != 0:
            return null()
    value = py_builtin_type_construct(PY_TYPE_BYTEARRAY, positional, keywords)
    if ptr_is_null(value) != 0:
        return null()
    status: int = _replace_all(receiver, value)
    py_decref(value)
    return _none_unless(status)


def _byte_argument(value) -> int:
    """The byte ``value`` stands for by __index__, or -1 with an exception."""
    number = py_obj_index(value)
    if ptr_is_null(number) != 0:
        return -1
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    byte: int = py_int_to_i64(number, overflow)
    py_decref(number)
    if load_i32(overflow, 0) != 0 or byte < 0 or byte > 255:
        _raise(_EXC_VALUE_ERROR, cstr("byte must be in range(0, 256)"))
        return -1
    return byte


def _remove_member(receiver, value):
    byte: int = _byte_argument(value)
    if byte < 0:
        return null()
    data = py_bytes_data_ptr(receiver)
    length: int = py_bytes_len(receiver)
    index: int = 0
    while index < length and (load_i8(data, index) & 255) != byte:
        index = index + 1
    if index >= length:
        return _raise(_EXC_VALUE_ERROR, cstr("value not found in bytearray"))
    position = py_int_from_i64(index)
    popped = py_bytearray_pop(receiver, position)
    py_decref(position)
    if ptr_is_null(popped) != 0:
        return null()
    py_decref(popped)
    return _none()


def _resize_member(receiver, value):
    size: int = _size_argument(value, 0)
    if py_err_occurred() != 0:
        return null()
    return py_bytearray_resize(receiver, size)


@c_abi_export("py_bytearray_resize")
def py_bytearray_resize(receiver, size: int):
    """bytearray.resize: None, NEW, or NULL with an exception."""
    if size < 0:
        message = stack_alloc(80)
        position: int = _append_text(message, 0, cstr("Can only resize to positive sizes, got "))
        _append_decimal(message, position, size)
        return _raise(_EXC_VALUE_ERROR, message)
    length: int = py_bytes_len(receiver)
    if size == length:
        return _none()
    none = global_load_ptr("py_None")
    status: int = 0
    if size < length:
        low = py_int_from_i64(size)
        status = py_obj_del_slice(receiver, low, none, none)
        py_decref(low)
        return _none_unless(status)
    if load_i64(receiver, PYBYTEARRAYOBJECT_EXPORTS_OFFSET) != 0:
        return _raise(_EXC_BUFFER_ERROR, cstr("Existing exports of data: object cannot be re-sized"))
    single = stack_alloc(8)
    store_i8(single, 0, 0)
    zero = py_bytes_new(single, 1)
    if ptr_is_null(zero) != 0:
        return null()
    zeros = py_bytes_repeat(zero, size - length)
    py_decref(zero)
    if ptr_is_null(zeros) != 0:
        return null()
    extended = py_bytearray_extend(receiver, zeros)
    py_decref(zeros)
    return extended


def _allocated(receiver) -> int:
    """Bytes of storage, the closing NUL included."""
    capacity: int = load_i64(receiver, PYBYTEARRAYOBJECT_CAPACITY_OFFSET)
    length: int = py_bytes_len(receiver)
    if capacity > length:
        return capacity + 1
    return length + 1 if length > 0 else 0


def _bytearray_state(owner):
    method = py_obj_getattr(owner, cstr("__getstate__"))
    if ptr_is_null(method) != 0:
        return null()
    empty = py_tuple_new(0)
    state = null()
    if ptr_is_null(empty) == 0:
        state = py_obj_call(method, empty, null())
        py_decref(empty)
    py_decref(method)
    return state


def _reduce_member(receiver, protocol: int, owner):
    """(type, arguments, state), the arguments as text before protocol 3."""
    count: int = 1
    if py_bytes_len(receiver) == 0:
        count = 0
    elif protocol < 3:
        count = 2
    result = py_tuple_new(3)
    arguments = py_tuple_new(count)
    cls = py_type_builtin(owner)
    if ptr_is_null(result) == 0 and ptr_is_null(arguments) == 0 and ptr_is_null(cls) == 0:
        if count == 1:
            content = py_bytes_from_obj(receiver)
            if ptr_is_null(content) == 0:
                py_tuple_set_item(arguments, 0, content)
                py_decref(content)
        elif count == 2:
            encoding = py_str_new(cstr("latin-1"), 7)
            if ptr_is_null(encoding) == 0:
                text = py_bytes_decode_with_encoding(receiver, encoding, null())
                if ptr_is_null(text) == 0:
                    py_tuple_set_item(arguments, 0, text)
                    py_decref(text)
                py_tuple_set_item(arguments, 1, encoding)
                py_decref(encoding)
        py_tuple_set_item(result, 0, cls)
        py_tuple_set_item(result, 1, arguments)
        if ptr_eq(receiver, owner) != 0:
            py_tuple_set_item(result, 2, global_load_ptr("py_None"))
        elif py_err_occurred() == 0:
            state = _bytearray_state(owner)
            if ptr_is_null(state) == 0:
                py_tuple_set_item(result, 2, state)
                py_decref(state)
    if ptr_is_null(cls) == 0:
        py_decref(cls)
    if ptr_is_null(arguments) == 0:
        py_decref(arguments)
    if py_err_occurred() != 0 and ptr_is_null(result) == 0:
        py_decref(result)
        return null()
    return result


def _bytearray_member(operation: int, receiver, args):
    """Member ``operation`` (65-83) of an exact bytearray, NEW."""
    if operation == _BYTES_MEMBER_INIT:
        return _init_member(receiver, args)
    if operation == _BYTES_MEMBER_ALLOC:
        return py_int_from_i64(_allocated(receiver))
    if operation == _BYTES_MEMBER_SIZEOF:
        return py_int_from_i64(PYBYTEARRAYOBJECT_DATA_OFFSET + _allocated(receiver))
    if operation == _BYTES_MEMBER_REDUCE:
        return _reduce_member(receiver, 2, _arg(args, 0))
    if operation == _BYTES_MEMBER_COPY:
        return py_bytearray_from_obj(receiver)
    if operation == _BYTES_MEMBER_CLEAR:
        py_bytearray_clear(receiver)
        return _none_unless(0)
    if operation == _BYTES_MEMBER_REVERSE:
        py_bytearray_reverse(receiver)
        return _none_unless(0)
    value = _arg(args, 1)
    if operation == _BYTES_MEMBER_SETITEM:
        return _none_unless(py_obj_setitem(receiver, value, _arg(args, 2)))
    if operation == _BYTES_MEMBER_DELITEM:
        return _none_unless(py_obj_delitem(receiver, value))
    if operation == _BYTES_MEMBER_IADD:
        return py_bytearray_iconcat(receiver, value, receiver)
    if operation == _BYTES_MEMBER_IMUL:
        return _irepeat_member(receiver, value)
    if operation == _BYTES_MEMBER_RELEASE_BUFFER:
        return _release_buffer_member(_arg(args, 0), value)
    if operation == _BYTES_MEMBER_APPEND:
        return py_bytearray_append(receiver, value)
    if operation == _BYTES_MEMBER_EXTEND:
        return py_bytearray_extend(receiver, value)
    if operation == _BYTES_MEMBER_INSERT:
        return py_bytearray_insert(receiver, value, _arg(args, 2))
    if operation == _BYTES_MEMBER_REMOVE:
        return _remove_member(receiver, value)
    if operation == _BYTES_MEMBER_RESIZE:
        return _resize_member(receiver, value)
    number: int = _size_argument(value, 0)
    if py_err_occurred() != 0:
        return null()
    if operation == _BYTES_MEMBER_REDUCE_EX:
        return _reduce_member(receiver, number, _arg(args, 0))
    position = py_int_from_i64(number)
    popped = py_bytearray_pop(receiver, position)
    py_decref(position)
    return popped
