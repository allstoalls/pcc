"""pcc-Python owners for the no-libpython C-API type-token surface.

This module replaces the removed C file py_capi_shim.c type-bridge block: the builtin
Py*_Type recognition tokens (linker-visible data globals that C extensions
compare against and read tp_name/tp_flags from), the C-extension dynamic type
registry, the type objects made for pcc classes, pcc_capi_type /
pcc_capi_type_addr / pcc_capi_typecheck, the builtin tag mapping, the cext
tag management helpers, Py_SIZE-style size access, and the subtype walk.

Owned surface (stable C ABI names):

  data:  Py*_Type tokens, pcc_capi_cext_type_buckets[2048],
         pcc_capi_cext_types[2048] (1024 type pointers and 1024 links),
         pcc_capi_cext_type_count, pcc_capi_cext_type_modules[1024] (the
         first chunk of each registry; later chunks hang off
         pcc_capi_cext_type_chunks / pcc_capi_cext_type_module_chunks),
         pcc_capi_class_type_slabs[64] and pcc_capi_class_type_slab_count,
         pcc_capi_classes_by_owner and pcc_capi_classes_by_token,
         plus the pcc_capi_type_addr slots
  funcs: pcc_capi_builtin_type_token, pcc_capi_is_type_object,
         pcc_capi_is_type_object_value, pcc_capi_is_cext_type_tag,
         pcc_capi_cext_tag_for, pcc_capi_cext_type_for_object,
         pcc_capi_type, pcc_capi_type_addr, pcc_capi_typecheck,
         pcc_capi_size, pcc_capi_set_size, PyType_IsSubtype,
         pcc_capi_type_object_issubclass, pcc_capi_class_to_type,
         pcc_capi_type_to_class, pcc_capi_type_has_class

The token struct mirrors pcc/include/python/Python.h ``_typeobject`` through
tp_vectorcall (52 x 8-byte words = 416 bytes).  Only ob_base {refcount=1,
type_tag=0, flags=0}, tp_name, tp_flags and tp_base are set; everything else
is zero.

The registry maps a dynamic type tag to a permanent type pointer and its
owning module. Reverse lookups compare addresses in that same registry
and never dereference the candidate. See the chunk layout below.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_CLASS_DICT_SUBCLASS,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_CLASS,
    PY_TYPE_COMPLEX,
    PY_TYPE_DICT,
    PY_TYPE_ELLIPSIS,
    PY_TYPE_EXC,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_NONE,
    PY_TYPE_NOTIMPLEMENTED,
    PY_TYPE_PROPERTY,
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
)

from pcc.extern import c_abi_typed_export, c_double, c_int32, c_int64, c_long, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i32,
    atomic_cas_i64,
    call_ptr_ptr_i64,
    atomic_clear,
    atomic_load_i32,
    atomic_load_i64,
    atomic_store_i32,
    atomic_store_i64,
    atomic_test_and_set,
    call_i64_ptr1,
    call_i64_ptr2,
    call_i64_ptr3,
    cstr,
    define_global_cstr,
    define_global_i32,
    define_global_i64_array,
    define_thread_local_i32,
    define_thread_local_ptr_null,
    define_global_null_ptr_array,
    define_global_ptr_null,
    define_global_ptr_to_global,
    define_global_struct_words,
    f64_pair_first,
    f64_pair_make,
    f64_pair_second,
    frame_address,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_f64,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_f64,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
    strlen,
    tag_int,
    unsigned_div_i64,
    untag_int,
)

pcc_extension_call_i64_ptr3 = extern("pcc_extension_call_i64_ptr3", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)

py_tuple_check = extern("py_tuple_check", (c_ptr,), c_int64)
py_list_check = extern("py_list_check", (c_ptr,), c_int64)
py_dict_check = extern("py_dict_check", (c_ptr,), c_int64)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
PyLong_Check = extern("PyLong_Check", (c_ptr,), c_int32)
PyFloat_Check = extern("PyFloat_Check", (c_ptr,), c_int32)
pcc_capi_class_fill_slots = extern("pcc_capi_class_fill_slots", (c_ptr, c_ptr), c_void)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int64)
py_set_is_frozen = extern("py_set_is_frozen", (c_ptr,), c_int64)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)
py_iter_adapter_type = extern("py_iter_adapter_type", (c_int64,), c_ptr)
py_iter_adapter_class_kind = extern("py_iter_adapter_class_kind", (c_ptr,), c_int64)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_subs_object_root = extern("py_subs_object_root", (), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
pcc_capi_exception_type_ready = extern("pcc_capi_exception_type_ready", (c_ptr,), c_void)

# --- C-extension dynamic type registry -------------------------------
# The type per dynamic tag (PY_TYPE_CEXT_TAG_BASE + index), the count of
# registered types, and the owning module per tag.  Entries live in chunks
# of 1024: the first chunk of each table is static, the other 255 are
# calloc'd as registration reaches them, so 262144 types fit (protobuf's
# upb makes a type per message class).  A chunk never moves once made, so
# readers on other threads need no lock; read an entry through
# pcc_capi_cext_type_slot / pcc_capi_cext_type_module_slot.  Keep the ABI
# values as literals below: library-mode modules do not run module-top
# initializers before their exported functions are called.

# Each type chunk holds 1024 keys, then 1024 links to older key slots.
# A bucket contains the address of its newest key slot. The key and link
# are immutable before a reader can acquire that head. Type objects and
# registry chunks both have process lifetime, so no reader pins either.
define_global_null_ptr_array("pcc_capi_cext_types", 2048)
define_global_null_ptr_array("pcc_capi_cext_type_buckets", 2048)
define_global_null_ptr_array("pcc_capi_cext_type_modules", 1024)
define_global_null_ptr_array("pcc_capi_cext_type_chunks", 256)
define_global_null_ptr_array("pcc_capi_cext_type_module_chunks", 256)
define_global_i32("pcc_capi_cext_type_count", 0)

pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)


def _cext_bucket(o) -> c_ptr:
    word: int = ptr_to_int(o) >> 3
    bucket: int = (word ^ (word >> 11)) & 2047
    return ptr_add(global_addr("pcc_capi_cext_type_buckets"), bucket * 8)


def _cext_registered(o) -> int:
    slot = int_to_ptr(atomic_load_i64(_cext_bucket(o), 0, "acquire"))
    while not ptr_is_null(slot):
        if ptr_eq(load_ptr(slot, 0), o):
            return 1
        slot = load_ptr(slot, 8192)
    return 0


@c_abi_typed_export("pcc_capi_cext_type_slot", "ptr", ("i64",))
def pcc_capi_cext_type_slot(index: int) -> c_ptr:
    """Address of the registry entry holding the type of dynamic tag
    PY_TYPE_CEXT_TAG_BASE + index, or NULL when no chunk holds it."""
    if index < 0 or index >= 262144:
        return null()
    if index < 1024:
        return ptr_add(global_addr("pcc_capi_cext_types"), index * 8)
    chunk = int_to_ptr(atomic_load_i64(global_addr("pcc_capi_cext_type_chunks"), (index >> 10) * 8, "acquire"))
    if ptr_is_null(chunk):
        return null()
    return ptr_add(chunk, (index & 1023) * 8)


@c_abi_typed_export("pcc_capi_cext_type_module_slot", "ptr", ("i64",))
def pcc_capi_cext_type_module_slot(index: int) -> c_ptr:
    """Address of the entry holding the owning module of that type, or
    NULL when no chunk holds it."""
    if index < 0 or index >= 262144:
        return null()
    if index < 1024:
        return ptr_add(global_addr("pcc_capi_cext_type_modules"), index * 8)
    chunk = int_to_ptr(atomic_load_i64(global_addr("pcc_capi_cext_type_module_chunks"), (index >> 10) * 8, "acquire"))
    if ptr_is_null(chunk):
        return null()
    return ptr_add(chunk, (index & 1023) * 8)


@c_abi_typed_export("pcc_capi_cext_type_at", "ptr", ("i64",))
def pcc_capi_cext_type_at(index: int) -> c_ptr:
    """The registered type at index, or NULL past the registered count."""
    if index < 0 or index >= atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire"):
        return null()
    slot = pcc_capi_cext_type_slot(index)
    if ptr_is_null(slot):
        return null()
    return load_ptr(slot, 0)


def _cext_chunk(table, offset: int, words: int) -> int:
    if atomic_load_i64(table, offset, "acquire") != 0:
        return 0
    chunk = calloc_c(words, 8)
    if ptr_is_null(chunk):
        return -1
    if atomic_cas_i64(table, offset, 0, ptr_to_int(chunk), "acq_rel", "acquire") != 0:
        free_c(chunk)
    return 0


def _cext_registry_reserve(index: int) -> int:
    if index < 1024:
        return 0
    if index >= 262144:
        return -1
    offset: int = (index >> 10) * 8
    if _cext_chunk(global_addr("pcc_capi_cext_type_chunks"), offset, 2048) != 0:
        return -1
    return _cext_chunk(global_addr("pcc_capi_cext_type_module_chunks"), offset, 1024)


def _cext_tag_for_type(type_ptr) -> int:
    """Assign (or fetch the cached) dynamic pcc type_tag for a C-ext type.

    The tag is stashed in tp_version_tag (u32 at word 49); the registry maps
    it back.  Mirrors pcc_capi_cext_tag_for.
    """
    if ptr_is_null(type_ptr):
        return PY_TYPE_NONE  # PY_TYPE_NONE
    existing: int = atomic_load_i32(type_ptr, 392, "acquire")
    if existing != 0:
        return existing
    limit = global_addr("pcc_capi_cext_type_count")
    while True:
        count: int = atomic_load_i32(limit, 0, "acquire")
        # Allocate outside the graph lock. A different thread may have
        # published this type or consumed the last slot in the chunk.
        if _cext_registry_reserve(count) != 0:
            return atomic_load_i32(type_ptr, 392, "acquire")
        pcc_py_gc_minor_graph_lock()
        existing = atomic_load_i32(type_ptr, 392, "acquire")
        if existing != 0:
            pcc_py_gc_minor_graph_unlock()
            return existing
        if atomic_load_i32(limit, 0, "acquire") == count:
            break
        pcc_py_gc_minor_graph_unlock()

    tag: int = PY_TYPE_CEXT_TAG_BASE + count
    slot = pcc_capi_cext_type_slot(count)
    head = _cext_bucket(type_ptr)
    # The registry retains even heap types for the life of the process.
    # Instances rely on this reference instead of taking their own.
    store_i32(type_ptr, 12, load_i32(type_ptr, 12) | 1)
    store_ptr(slot, 0, type_ptr)
    store_ptr(slot, 8192, int_to_ptr(atomic_load_i64(head, 0, "acquire")))
    atomic_store_i64(head, 0, ptr_to_int(slot), "release")
    atomic_store_i32(limit, 0, count + 1, "release")
    atomic_store_i32(type_ptr, 392, tag, "release")
    pcc_py_gc_minor_graph_unlock()
    return tag


@c_abi_typed_export("pcc_capi_cext_tag_for", "i32", ("ptr",))
def pcc_capi_cext_tag_for(type_ptr) -> int:
    return _cext_tag_for_type(type_ptr)


@c_abi_typed_export("pcc_capi_is_cext_type_tag", "i64", ("i64",))
def pcc_capi_is_cext_type_tag(type_tag: int) -> int:
    count: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")
    offset: int = type_tag - (PY_TYPE_CEXT_TAG_BASE)
    if offset >= 0 and offset < count:
        return 1
    return 0


@c_abi_typed_export("pcc_capi_cext_type_for_object", "ptr", ("ptr",))
def pcc_capi_cext_type_for_object(o) -> c_ptr:
    if ptr_is_null(o) or is_tagged_int(o):
        return null()
    type_tag: int = load_i32(o, 8)
    return pcc_capi_cext_type_at(type_tag - (PY_TYPE_CEXT_TAG_BASE))


define_global_cstr("pcc_capi_type_name_type", "type")
define_global_cstr("pcc_capi_type_name_object", "object")
define_global_cstr("pcc_capi_type_name_tuple", "tuple")
define_global_cstr("pcc_capi_type_name_list", "list")
define_global_cstr("pcc_capi_type_name_dict", "dict")
define_global_cstr("pcc_capi_type_name_str", "str")
define_global_cstr("pcc_capi_type_name_long", "int")
define_global_cstr("pcc_capi_type_name_float", "float")
define_global_cstr("pcc_capi_type_name_bool", "bool")
define_global_cstr("pcc_capi_type_name_bytes", "bytes")
define_global_cstr("pcc_capi_type_name_bytearray", "bytearray")
define_global_cstr("pcc_capi_type_name_set", "set")
define_global_cstr("pcc_capi_type_name_frozenset", "frozenset")
define_global_cstr("pcc_capi_type_name_slice", "slice")
define_global_cstr("pcc_capi_type_name_range", "range")
define_global_cstr("pcc_capi_type_name_complex", "complex")
define_global_cstr("pcc_capi_type_name_module", "module")
define_global_cstr("pcc_capi_type_name_function", "function")
define_global_cstr("pcc_capi_type_name_cfunction", "builtin_function_or_method")
define_global_cstr("pcc_capi_type_name_member_descr", "member_descriptor")
define_global_cstr("pcc_capi_type_name_getset_descr", "getset_descriptor")
define_global_cstr("pcc_capi_type_name_method_descr", "method_descriptor")
define_global_cstr("pcc_capi_type_name_wrapper_descr", "wrapper_descriptor")
define_global_cstr("pcc_capi_type_name_classmethod_descr", "classmethod_descriptor")
define_global_cstr("pcc_capi_type_name_dictproxy", "mappingproxy")
define_global_cstr("pcc_capi_type_name_memoryview", "memoryview")
define_global_cstr("pcc_capi_type_name_none", "NoneType")
define_global_cstr("pcc_capi_type_name_notimplemented", "NotImplementedType")
define_global_cstr("pcc_capi_type_name_ellipsis", "ellipsis")

# --- Builtin type tokens ---------------------------------------------
# Each token is the fake_libc _typeobject layout (52 x 8-byte words):
# ob_base {refcount=1, type_tag=0, flags=PY_FLAG_IMMORTAL}, tp_name at word 4,
# tp_flags at word 22 and tp_base at word 33, everything else zero. C code
# owns the type a call returns and releases it, so the token is immortal, as
# CPython's static types are; its count would otherwise reach 0.
# tp_flags is READY (0x1000) plus the Py_TPFLAGS_*_SUBCLASS bit CPython
# gives the type (int and bool 1 << 24, list 1 << 25, tuple 1 << 26,
# bytes 1 << 27, str 1 << 28, dict 1 << 29, type 1 << 31). As in CPython,
# every type but object derives from object; bool derives from int.

# object comes first: the other types name it as their tp_base, and a struct
# word may only name a global already defined.
define_global_struct_words(
    "PyBaseObject_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_object",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
# type's own tp_basicsize is sizeof(PyHeapTypeObject) (912), as in CPython:
# a metatype keeps its own data after it (upb reads `type.__basicsize__`).
# Its function slots are filled by pcc_capi_type_type_ready, since a struct
# word cannot name a function.
define_global_struct_words(
    "PyType_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_type",
    912, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x80001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyTuple_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_tuple",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x4001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyList_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_list",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x2001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyDict_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_dict",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x20001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyUnicode_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_str",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x10001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyLong_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_long",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyFloat_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_float",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
# bool derives from int: tp_base (offset 264) is PyLong_Type, so
# PyObject_TypeCheck(True, &PyLong_Type) and PyType_IsSubtype hold.
define_global_struct_words(
    "PyBool_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_bool",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyLong_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyBytes_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_bytes",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x8001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyByteArray_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_bytearray",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PySet_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_set",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyFrozenSet_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_frozenset",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PySlice_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_slice",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyRange_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_range",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyComplex_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_complex",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyModule_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_module",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyFunction_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_function",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyCFunction_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_cfunction",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyMemberDescr_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_member_descr",
    56, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyGetSetDescr_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_getset_descr",
    56, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyMethodDescr_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_method_descr",
    56, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyClassMethodDescr_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_classmethod_descr",
    56, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyWrapperDescr_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_wrapper_descr",
    56, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyDictProxy_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_dictproxy",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyMemoryView_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_memoryview",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
# The singletons' types, under CPython's exported names: Py_TYPE(Py_None)
# is &_PyNone_Type, Py_TYPE(Py_NotImplemented) &_PyNotImplemented_Type and
# Py_TYPE(Py_Ellipsis) &PyEllipsis_Type.
define_global_struct_words(
    "_PyNone_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_none",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "_PyNotImplemented_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_notimplemented",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyEllipsis_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_ellipsis",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)

# --- Builtin tag -> token mapping ------------------------------------

# Py_TYPE(o) is *pcc_capi_type_addr(o), an lvalue holding o's type object.
# A type object keeps its own type in its ob_type slot. Any other object
# gets a slot that holds its type for good, one no later call rewrites,
# so Py_TYPE(a) == Py_TYPE(b) compares two types even when the compiler
# makes both calls before either load: a builtin token's entry in
# pcc_capi_static_type_slots, or the word a pcc class's type object keeps
# its own address in.
define_global_ptr_to_global("pcc_capi_tagged_int_type", "PyLong_Type")
define_global_ptr_null("pcc_capi_unknown_type")
define_global_ptr_null("pcc_capi_other_type")
define_global_null_ptr_array("pcc_capi_static_type_slots", 32)

# py_iter._RANGE_CLASS is distinct from its iterator classes. The negative
# tag is private to this bridge, as range has no dedicated object tag.
_RANGE_CLASS_KIND = 8
_RANGE_CLASS_TAG = -7

# The member types of structmember.h that the bridge reads or makes.
_T_OBJECT_EX = 16
_T_PYSSIZET = 19


def _static_type_index(o) -> int:
    """The builtin token o is, as its index in pcc_capi_static_type_slots,
    or -1. Compares addresses only."""
    if ptr_is_null(o) or is_tagged_int(o):
        return -1
    if ptr_eq(o, global_addr("PyType_Type")):
        return 0
    if ptr_eq(o, global_addr("PyBaseObject_Type")):
        return 1
    if ptr_eq(o, global_addr("PyTuple_Type")):
        return 2
    if ptr_eq(o, global_addr("PyList_Type")):
        return 3
    if ptr_eq(o, global_addr("PyDict_Type")):
        return 4
    if ptr_eq(o, global_addr("PyUnicode_Type")):
        return 5
    if ptr_eq(o, global_addr("PyLong_Type")):
        return 6
    if ptr_eq(o, global_addr("PyFloat_Type")):
        return 7
    if ptr_eq(o, global_addr("PyBool_Type")):
        return 8
    if ptr_eq(o, global_addr("PyBytes_Type")):
        return 9
    if ptr_eq(o, global_addr("PyByteArray_Type")):
        return 10
    if ptr_eq(o, global_addr("PySet_Type")):
        return 11
    if ptr_eq(o, global_addr("PyFrozenSet_Type")):
        return 12
    if ptr_eq(o, global_addr("PySlice_Type")):
        return 13
    if ptr_eq(o, global_addr("PyComplex_Type")):
        return 14
    if ptr_eq(o, global_addr("PyModule_Type")):
        return 15
    if ptr_eq(o, global_addr("PyFunction_Type")):
        return 16
    if ptr_eq(o, global_addr("PyCFunction_Type")):
        return 17
    if ptr_eq(o, global_addr("PyMemberDescr_Type")):
        return 18
    if ptr_eq(o, global_addr("PyGetSetDescr_Type")):
        return 19
    if ptr_eq(o, global_addr("PyMethodDescr_Type")):
        return 20
    if ptr_eq(o, global_addr("PyDictProxy_Type")):
        return 21
    if ptr_eq(o, global_addr("PyMemoryView_Type")):
        return 22
    if ptr_eq(o, global_addr("_PyNone_Type")):
        return 23
    if ptr_eq(o, global_addr("_PyNotImplemented_Type")):
        return 24
    if ptr_eq(o, global_addr("PyEllipsis_Type")):
        return 25
    if ptr_eq(o, global_addr("PyRange_Type")):
        return 26
    if ptr_eq(o, global_addr("PyWrapperDescr_Type")):
        return 27
    if ptr_eq(o, global_addr("PyClassMethodDescr_Type")):
        return 28
    return -1


def _is_type_object(o) -> int:
    if ptr_is_null(o) or is_tagged_int(o):
        return 0
    if _static_type_index(o) >= 0:
        return 1
    if _class_type_tag(o) >= 0:
        return 1
    return _cext_registered(o)


@c_abi_typed_export("pcc_capi_is_type_object", "i32", ("ptr",))
def pcc_capi_is_type_object(o) -> int:
    return _is_type_object(o)


@c_abi_typed_export("pcc_capi_is_type_object_value", "i64", ("ptr",))
def pcc_capi_is_type_object_value(value) -> int:
    return _is_type_object(value)


@c_abi_typed_export("pcc_capi_builtin_type_token", "ptr", ("ptr",))
def pcc_capi_builtin_type_token(value) -> c_ptr:
    tag: int = py_builtin_type_class_tag(value)
    if tag == PY_TYPE_BOOL:  # PY_TYPE_BOOL
        return global_addr("PyBool_Type")
    if tag == PY_TYPE_INT:  # PY_TYPE_INT
        return global_addr("PyLong_Type")
    if tag == PY_TYPE_FLOAT:  # PY_TYPE_FLOAT
        return global_addr("PyFloat_Type")
    if tag == PY_TYPE_STR:  # PY_TYPE_STR
        return global_addr("PyUnicode_Type")
    if tag == PY_TYPE_LIST:  # PY_TYPE_LIST
        return global_addr("PyList_Type")
    if tag == PY_TYPE_DICT:  # PY_TYPE_DICT
        return global_addr("PyDict_Type")
    if tag == PY_TYPE_TUPLE:  # PY_TYPE_TUPLE
        return global_addr("PyTuple_Type")
    if tag == PY_TYPE_SET:  # PY_TYPE_SET
        return global_addr("PySet_Type")
    if tag == -6:  # frozenset
        return global_addr("PyFrozenSet_Type")
    if tag == PY_TYPE_CLASS:  # PY_TYPE_CLASS
        return global_addr("PyType_Type")
    if tag == PY_TYPE_COMPLEX:  # PY_TYPE_COMPLEX
        return global_addr("PyComplex_Type")
    if tag == PY_TYPE_BYTES:  # PY_TYPE_BYTES
        return global_addr("PyBytes_Type")
    if tag == PY_TYPE_BYTEARRAY:  # PY_TYPE_BYTEARRAY
        return global_addr("PyByteArray_Type")
    if tag == PY_TYPE_MEMORYVIEW:  # PY_TYPE_MEMORYVIEW
        return global_addr("PyMemoryView_Type")
    if tag == -1:  # object class
        return global_addr("PyBaseObject_Type")
    if tag == PY_TYPE_NONE:
        return global_addr("_PyNone_Type")
    if tag == PY_TYPE_NOTIMPLEMENTED:
        return global_addr("_PyNotImplemented_Type")
    if tag == PY_TYPE_ELLIPSIS:
        return global_addr("PyEllipsis_Type")
    if tag == PY_TYPE_FUNC:
        return global_addr("PyFunction_Type")
    if tag == -4:  # builtin_function_or_method
        return global_addr("PyCFunction_Type")
    # slice and module are classes the runtime makes when first needed.
    if ptr_eq(value, global_load_ptr("pcc_slice_cls")):
        return global_addr("PySlice_Type")
    if ptr_eq(value, int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))):
        return global_addr("PyModule_Type")
    if tag == -2 and py_iter_adapter_class_kind(value) == _RANGE_CLASS_KIND:
        return global_addr("PyRange_Type")
    return value


def _static_type_class_tag(index: int) -> int:
    """The builtin tag (py_builtin_type_for_tag's) of the class the builtin
    token at that index stands for; -1 for object, -2 for slice and -3 for
    module, whose classes the runtime keeps in globals, and -100 for a token
    no pcc class stands behind (the descriptor and mappingproxy types
    stay C types). frozenset is -6, as py_builtin_type_for_tag names it."""
    if index == 0:
        return PY_TYPE_CLASS
    if index == 1:
        return -1
    if index == 2:
        return PY_TYPE_TUPLE
    if index == 3:
        return PY_TYPE_LIST
    if index == 4:
        return PY_TYPE_DICT
    if index == 5:
        return PY_TYPE_STR
    if index == 6:
        return PY_TYPE_INT
    if index == 7:
        return PY_TYPE_FLOAT
    if index == 8:
        return PY_TYPE_BOOL
    if index == 9:
        return PY_TYPE_BYTES
    if index == 10:
        return PY_TYPE_BYTEARRAY
    if index == 11:
        return PY_TYPE_SET
    if index == 12:
        return -6  # frozenset
    if index == 13:
        return -2  # slice
    if index == 14:
        return PY_TYPE_COMPLEX
    if index == 15:
        return -3  # module
    if index == 16:
        return PY_TYPE_FUNC
    if index == 17:
        return -4  # builtin_function_or_method
    if index == 22:
        return PY_TYPE_MEMORYVIEW
    if index == 23:
        return PY_TYPE_NONE
    if index == 24:
        return PY_TYPE_NOTIMPLEMENTED
    if index == 25:
        return PY_TYPE_ELLIPSIS
    if index == 26:
        return _RANGE_CLASS_TAG
    return -100


# --- Type objects for pcc classes --------------------------------------
# C code sees a pcc class as a type object of its own, made the first time
# it is asked for: a PyHeapTypeObject-sized block (912 bytes) followed by
# two words of ours, the block's own address at 912 (set last, so it marks
# the block as made; it is also the Py_TYPE slot of the class's instances)
# and the class at 920. Slab k holds the blocks of class tags k * 1024 to
# k * 1024 + 1023, 928 bytes apart. Class tags are never reused, so a block
# serves one class for the life of the process, and it holds a reference to
# the class, which outlives every pointer to the block C code keeps, as a
# CPython heap type outlives its instances. A slab never moves once made, so
# readers need no lock.
define_global_null_ptr_array("pcc_capi_class_type_slabs", 64)
define_global_i32("pcc_capi_class_type_slab_count", 0)


# Classes beyond the compact tag range share PY_TYPE_INSTANCE. Only a
# class exposed to C needs a permanent token. The two links after the
# ordinary block support lookup by class and by untrusted token address.
_CLASS_BY_OWNER = 928
_CLASS_BY_TOKEN = 936
_CLASS_ENTRY_BYTES = 944
define_global_null_ptr_array("pcc_capi_classes_by_owner", 2048)
# C code names frozendict's type object itself (PyFrozenDict_Type), so the
# block of that class, which a Python module of the runtime defines, has a
# place of its own. An extension that names it links the module.
define_global_cstr("pcc_capi_type_name_frozendict", "frozendict")
define_global_struct_words(
    "PyFrozenDict_Type",
    1, 0x100000000, 0, 0, "pcc_capi_type_name_frozendict",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_null_ptr_array("pcc_capi_classes_by_token", 2048)


def _class_bucket(table, key) -> c_ptr:
    word: int = ptr_to_int(key) >> 3
    return ptr_add(table, ((word ^ (word >> 11)) & 2047) * 8)


def _shared_tag_lookup(bucket, cls) -> c_ptr:
    token = int_to_ptr(atomic_load_i64(bucket, 0, "acquire"))
    while not ptr_is_null(token):
        if ptr_eq(load_ptr(token, 920), cls):
            return token
        token = load_ptr(token, _CLASS_BY_OWNER)
    return null()


def _shared_tag_type(cls) -> c_ptr:
    bucket = _class_bucket(global_addr("pcc_capi_classes_by_owner"), cls)
    found = _shared_tag_lookup(bucket, cls)
    if not ptr_is_null(found):
        return found
    made = calloc_c(1, _CLASS_ENTRY_BYTES)
    if ptr_is_null(made):
        return null()
    # Resolve bases and acquire the owner before entering the publication
    # transaction. Only the winning block keeps its reference.
    _class_type_make(cls, made)
    reverse = _class_bucket(global_addr("pcc_capi_classes_by_token"), made)
    pcc_py_gc_minor_graph_lock()
    found = _shared_tag_lookup(bucket, cls)
    if ptr_is_null(found):
        store_ptr(made, _CLASS_BY_OWNER, int_to_ptr(atomic_load_i64(bucket, 0, "acquire")))
        store_ptr(made, _CLASS_BY_TOKEN, int_to_ptr(atomic_load_i64(reverse, 0, "acquire")))
        atomic_store_i64(reverse, 0, ptr_to_int(made), "release")
        atomic_store_i64(bucket, 0, ptr_to_int(made), "release")
        pcc_py_gc_minor_graph_unlock()
        return made
    pcc_py_gc_minor_graph_unlock()
    py_decref(cls)
    free_c(made)
    return found


def _class_type_slab(index: int, create: int) -> c_ptr:
    slabs = global_addr("pcc_capi_class_type_slabs")
    address: int = atomic_load_i64(slabs, index * 8, "acquire")
    if address != 0 or create == 0:
        return int_to_ptr(address)
    slab = calloc_c(1024, 928)
    if ptr_is_null(slab):
        return null()
    observed: int = atomic_cas_i64(slabs, index * 8, 0, ptr_to_int(slab), "acq_rel", "acquire")
    if observed != 0:
        free_c(slab)
        return int_to_ptr(observed)
    # _class_type_tag scans the slabs below this count.
    count_slot = global_addr("pcc_capi_class_type_slab_count")
    count: int = atomic_load_i32(count_slot, 0, "acquire")
    while count < index + 1:
        previous: int = atomic_cas_i32(count_slot, 0, count, index + 1, "acq_rel", "acquire")
        if previous == count:
            return slab
        count = previous
    return slab


def _class_type_tag(o) -> int:
    """The class layout tag of a known C type object, or -1.
    Read only registry storage, never the candidate address itself."""
    if ptr_is_null(o) or is_tagged_int(o):
        return -1
    address: int = ptr_to_int(o)
    if ptr_eq(o, global_addr("PyFrozenDict_Type")):
        if atomic_load_i64(o, 912, "acquire") != address:
            return -1
        return load_i32(load_ptr(o, 920), 92)
    slabs = global_addr("pcc_capi_class_type_slabs")
    count: int = atomic_load_i32(global_addr("pcc_capi_class_type_slab_count"), 0, "acquire")
    index: int = 0
    while index < count:
        base: int = atomic_load_i64(slabs, index * 8, "acquire")
        offset: int = address - base
        if base != 0 and offset >= 0 and offset < 950272:  # 1024 * 928
            if offset % 928 != 0:
                return -1
            if atomic_load_i64(int_to_ptr(base), offset + 912, "acquire") != address:
                return -1
            return index * 1024 + offset // 928
        index += 1
    bucket = _class_bucket(global_addr("pcc_capi_classes_by_token"), o)
    token = int_to_ptr(atomic_load_i64(bucket, 0, "acquire"))
    while not ptr_is_null(token):
        if ptr_eq(token, o):
            return PY_TYPE_INSTANCE
        token = load_ptr(token, _CLASS_BY_TOKEN)
    return -1


def _class_type(cls) -> c_ptr:
    """The type object C code sees for a class: a builtin's token, a C
    type itself, or the type object of a pcc class. NULL when cls is no
    class or memory runs out."""
    if ptr_is_null(cls) or is_tagged_int(cls):
        return null()
    if load_i32(cls, 8) != PY_TYPE_CLASS:
        # A token or a C type stands for itself.
        if _is_type_object(cls) != 0:
            return cls
        return null()
    builtin = pcc_capi_builtin_type_token(cls)
    if not ptr_eq(builtin, cls):
        return builtin
    tag: int = load_i32(cls, 92)  # type_tag_alloc
    if ptr_to_int(cls) == atomic_load_i64(global_addr("pcc_frozendict_type_bits"), 0, "acquire"):
        made = global_addr("PyFrozenDict_Type")
        if atomic_load_i64(made, 912, "acquire") == 0:
            _class_type_make(cls, made)
    elif tag == PY_TYPE_INSTANCE:
        made = _shared_tag_type(cls)
        if ptr_is_null(made):
            return null()
    else:
        if tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE:
            return global_addr("PyBaseObject_Type")
        slab = _class_type_slab(tag >> 10, 1)
        if ptr_is_null(slab):
            return null()
        made = ptr_add(slab, (tag & 1023) * 928)
        if atomic_load_i64(made, 912, "acquire") == 0:
            _class_type_make(cls, made)
    # Its slots follow the class: the word the public struct ends with keeps
    # the class epoch they were chosen at, plus one.
    epoch: int = atomic_load_i32(global_addr("py_class_attr_cache_epoch"), 0, "acquire") + 1
    if atomic_load_i64(made, 904, "acquire") != epoch:
        pcc_capi_class_fill_slots(made, cls)
        if py_builtin_type_class_tag(cls) == PY_TYPE_PROPERTY:
            _property_slots(made)
        atomic_store_i64(made, 904, epoch, "release")
    return made


def _class_type_make(cls, made) -> None:
    # Its type is the metaclass's type object, type by default. tp_base is
    # the first base's; PyObject_TypeCheck and PyType_IsSubtype follow the
    # class's MRO, so a later base counts as well.
    meta_type = global_addr("PyType_Type")
    meta = load_ptr(cls, 112)  # metaclass
    if not ptr_is_null(meta) and not ptr_eq(meta, cls):
        found_meta = _class_type(meta)
        if not ptr_is_null(found_meta):
            meta_type = found_meta
    base_type = global_addr("PyBaseObject_Type")
    if load_i32(cls, 24) > 0:  # n_bases
        found_base = _class_type(load_ptr(load_ptr(cls, 32), 0))  # bases[0]
        if not ptr_is_null(found_base):
            base_type = found_base
    # A dict subclass may name dict after another base.
    dict_type = global_addr("PyDict_Type")
    if ((load_i32(cls, 12) & PY_FLAG_CLASS_DICT_SUBCLASS) != 0
            and _tp_base_is(base_type, dict_type) == 0):
        base_type = dict_type
    # READY | BASETYPE | HAVE_GC, and the *_SUBCLASS bit of the base. A
    # class a program makes is a heap type; the runtime's own classes are
    # immortal, as CPython's static types are, and are not.
    flags: int = 0x1000 | 0x400 | 0x4000
    if (load_i32(cls, 12) & 1) == 0:  # PY_FLAG_IMMORTAL
        flags = flags | 0x200  # Py_TPFLAGS_HEAPTYPE
    flags = flags | (load_i64(base_type, 176) & 0xFF000000)
    store_i64(made, 0, 1)
    store_i32(made, 8, PY_TYPE_NONE)  # tag 0, as every type token carries
    store_i32(made, 12, 1)  # PY_FLAG_IMMORTAL: Py_INCREF and Py_DECREF leave it
    store_ptr(made, 16, meta_type)  # ob_type
    store_ptr(made, 32, load_ptr(cls, 16))  # tp_name: the class owns the text
    store_i64(made, 40, load_i32(cls, 88))  # tp_basicsize: the instance size
    store_i64(made, 176, flags)  # tp_flags
    store_ptr(made, 264, base_type)  # tp_base
    # A C type over the class ends its tp_dealloc with the tp_free of its base.
    store_ptr(made, 328, function_addr("pcc_capi_type_default_free"))
    store_ptr(made, 920, cls)
    if py_exc_matches(cls, pcc_gc_load_ptr(null(), global_addr("py_exc_classes"))) != 0:
        pcc_capi_exception_type_ready(made)
    # Two threads may fill the block at once. They write the same words, and
    # the one that publishes it takes the reference to the class.
    if atomic_cas_i64(made, 912, 0, ptr_to_int(made), "acq_rel", "acquire") == 0:
        py_incref(cls)


# C extensions can reserve non-object pointers (notably (PyObject *)1).
# Never expose the immediate encodings of the shared Python integers as
# such pointers. The C address must agree across constructors, borrowed
# container elements and arguments, even across calls and threads.
define_global_null_ptr_array("pcc_capi_shared_ints", 1030)
py_int_new_heap = extern("py_int_new_heap", (c_int64,), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
pcc_gc_immortalize = extern("pcc_gc_immortalize", (c_ptr,), c_void)


def _shared_int_address(value) -> c_ptr:
    n: int = untag_int(value)
    if n < -5 or n > 1024:
        return value
    table = global_addr("pcc_capi_shared_ints")
    offset: int = (n + 5) * 8
    bits: int = atomic_load_i64(table, offset, "acquire")
    if bits == 0:
        candidate = py_int_new_heap(n)
        if ptr_is_null(candidate):
            return null()
        # The table owns the winner's original reference. Each publisher
        # retires its own losing candidate before returning a borrowed view.
        bits = atomic_cas_i64(table, offset, 0, ptr_to_int(candidate), "acq_rel", "acquire")
        if bits == 0:
            bits = ptr_to_int(candidate)
        else:
            py_decref(candidate)
    result = int_to_ptr(bits)
    if (atomic_load_i32(result, 12, "acquire") & 1) == 0:
        pcc_gc_immortalize(result)
    return result


@c_abi_typed_export("pcc_capi_integer_to_value", "ptr", ("ptr",))
def pcc_capi_integer_to_value(value) -> c_ptr:
    """Only the shared C representatives cross back as immediate integers.
    An independently allocated int keeps its identity even at equal value."""
    if ptr_is_null(value) or is_tagged_int(value) or load_i32(value, 8) != PY_TYPE_INT:
        return value
    if (load_i32(value, 12) & 1) == 0:
        return value
    n: int = py_int_value_i64(value)
    if n >= -5 and n <= 1024:
        if atomic_load_i64(global_addr("pcc_capi_shared_ints"), (n + 5) * 8, "acquire") == ptr_to_int(value):
            return tag_int(n)
    return value


@c_abi_typed_export("pcc_capi_class_to_type", "ptr", ("ptr",))
def pcc_capi_class_to_type(value) -> c_ptr:
    """The value C code receives for value: a class becomes its type
    object, as a class passed to C is in CPython; anything else is itself."""
    if is_tagged_int(value):
        return _shared_int_address(value)
    if ptr_is_null(value):
        return value
    if load_i32(value, 8) != PY_TYPE_CLASS:
        return value
    made = _class_type(value)
    if ptr_is_null(made):
        return value
    return made


@c_abi_typed_export("pcc_capi_class_type_owner", "ptr", ("ptr",))
def pcc_capi_class_type_owner(t) -> c_ptr:
    """Borrow the managed class retained by its published C type object."""
    if _class_type_tag(t) < 0:
        return null()
    return load_ptr(t, 920)


@c_abi_typed_export("pcc_capi_type_to_class", "ptr", ("ptr",))
def pcc_capi_type_to_class(t) -> c_ptr:
    """The class a type object stands for, as a new reference: a pcc class's
    for its type object, a builtin class for its token. NULL for a C type
    and for anything else, which stays itself."""
    cls = pcc_capi_class_type_owner(t)
    if not ptr_is_null(cls):
        py_incref(cls)
        return cls
    builtin_tag: int = _static_type_class_tag(_static_type_index(t))
    if builtin_tag == -100:
        return null()
    cls = null()
    if builtin_tag == -1:
        cls = py_subs_object_root()
    elif builtin_tag == -2:
        cls = global_load_ptr("pcc_slice_cls")
    elif builtin_tag == -3:
        cls = int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))
    elif builtin_tag == _RANGE_CLASS_TAG:
        return py_iter_adapter_type(_RANGE_CLASS_KIND)
    else:
        return py_builtin_type_for_tag(builtin_tag)
    if not ptr_is_null(cls):
        py_incref(cls)
    return cls


# A class has two faces. Python code and every pcc container hold the class;
# C code reads a PyTypeObject, so it gets the type object, whichever slot, API
# function or container the class reaches it through. The functions below cross
# that border. The type object keeps its class alive and is never freed.


@c_abi_typed_export("pcc_capi_class_to_type_new", "ptr", ("ptr",))
def pcc_capi_class_to_type_new(value) -> c_ptr:
    """pcc_capi_class_to_type for a reference the caller hands over."""
    shown = pcc_capi_class_to_type(value)
    if not ptr_eq(shown, value):
        py_decref(value)
    return shown


@c_abi_typed_export("pcc_capi_type_to_value_new", "ptr", ("ptr",))
def pcc_capi_type_to_value_new(value) -> c_ptr:
    """pcc_capi_type_to_value for a reference the caller hands over."""
    if ptr_is_null(value) or is_tagged_int(value) or load_i32(value, 8) != PY_TYPE_NONE:
        return pcc_capi_integer_to_value(value)
    if ptr_eq(value, global_load_ptr("py_None")):
        return value
    cls = pcc_capi_type_to_class(value)
    if ptr_is_null(cls):
        _adopt_static_instance(value)
        return value
    return cls


pcc_capi_publish_static_header = extern("pcc_capi_publish_static_header", (c_ptr,), c_void)
pcc_gc_pointer_is_managed = extern("pcc_gc_pointer_is_managed", (c_ptr,), c_int64)
pcc_gc_pointer_register = extern("pcc_gc_pointer_register", (c_ptr,), c_int64)
pcc_gc_pointer_unregister = extern("pcc_gc_pointer_unregister", (c_ptr,), c_int64)


def _adopt_static_instance(o) -> int:
    """Tag ``o`` when it is an instance C code initialized statically with
    PyObject_HEAD_INIT(type), and return 1. The initializer can name the type
    but not its tag, which exists only once the type is registered, so the
    first call that needs the tag stores it. Like CPython's, such an instance
    is never freed. ``o`` has tag 0 and is not None; 0 for a type object."""
    pcc_capi_publish_static_header(o)
    kind = load_ptr(o, 16)  # ob_type
    if ptr_is_null(kind) or _is_metatype(kind) != 0:
        return 0
    if _static_type_index(kind) >= 0 or _class_type_tag(kind) >= 0:
        return 0
    store_i32(o, 12, load_i32(o, 12) | 1)  # PY_FLAG_IMMORTAL
    store_i32(o, 8, _cext_tag_for_type(kind))
    return 1


@c_abi_typed_export("pcc_capi_type_to_value", "ptr", ("ptr",))
def pcc_capi_type_to_value(value) -> c_ptr:
    """BORROW the object pcc keeps for a value C code passes: the class behind
    a type object, anything else, a plain C type included, itself."""
    kept = pcc_capi_type_to_value_new(value)
    if not ptr_eq(kept, value):
        py_decref(kept)
    return kept


@c_abi_typed_export("pcc_capi_type_has_class", "i64", ("ptr",))
def pcc_capi_type_has_class(t) -> int:
    """Whether pcc_capi_type_to_class finds a class for t. It allocates
    nothing and compares addresses only."""
    if _class_type_tag(t) >= 0:
        return 1
    builtin_tag: int = _static_type_class_tag(_static_type_index(t))
    if builtin_tag == -2:
        if ptr_is_null(global_load_ptr("pcc_slice_cls")):
            return 0
        return 1
    if builtin_tag == -3:
        if ptr_is_null(int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))):
            return 0
        return 1
    if builtin_tag != -100:
        return 1
    return 0


@c_abi_typed_export("pcc_capi_type", "ptr", ("ptr",))
def pcc_capi_type(o) -> c_ptr:
    if ptr_is_null(o):
        return null()
    if is_tagged_int(o):
        return global_addr("PyLong_Type")
    # An instance of a pcc class, or an exception: the type object of its
    # class. No type object carries these tags, so this goes first.
    instance_tag: int = load_i32(o, 8)
    if (instance_tag == PY_TYPE_INSTANCE or instance_tag == PY_TYPE_EXC
            or (instance_tag >= PY_TYPE_USER_CLASS_START and instance_tag < PY_TYPE_CEXT_TAG_BASE)):
        return _class_type(pcc_gc_load_ptr(o, ptr_add(o, 16)))
    if _is_type_object(o) != 0:
        # Registered type objects may carry a custom metaclass in the
        # compatibility ob_type slot; preserve it instead of flattening to
        # the builtin `type`.
        ob_type: c_ptr = load_ptr(o, 16)
        if not ptr_is_null(ob_type):
            return ob_type
        return global_addr("PyType_Type")
    # None's tag is 0, which a static type token also carries, so it is
    # matched by identity; the other two singletons have tags of their own.
    if ptr_eq(o, global_load_ptr("py_None")):
        return global_addr("_PyNone_Type")
    if load_i32(o, 8) == PY_TYPE_NONE:
        _adopt_static_instance(o)
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_NOTIMPLEMENTED:
        return global_addr("_PyNotImplemented_Type")
    if tag == PY_TYPE_ELLIPSIS:
        return global_addr("PyEllipsis_Type")
    count: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")
    if tag >= (PY_TYPE_CEXT_TAG_BASE) and tag < (PY_TYPE_CEXT_TAG_BASE) + count:
        return pcc_capi_cext_type_at(tag - PY_TYPE_CEXT_TAG_BASE)
    if tag == PY_TYPE_BOOL:  # PY_TYPE_BOOL
        return global_addr("PyBool_Type")
    if tag == PY_TYPE_INT:  # PY_TYPE_INT
        return global_addr("PyLong_Type")
    if tag == PY_TYPE_FLOAT:  # PY_TYPE_FLOAT
        return global_addr("PyFloat_Type")
    if tag == PY_TYPE_STR:  # PY_TYPE_STR
        return global_addr("PyUnicode_Type")
    if tag == PY_TYPE_LIST:  # PY_TYPE_LIST
        return global_addr("PyList_Type")
    if tag == PY_TYPE_DICT:  # PY_TYPE_DICT
        return global_addr("PyDict_Type")
    if tag == PY_TYPE_TUPLE:  # PY_TYPE_TUPLE
        return global_addr("PyTuple_Type")
    if tag == PY_TYPE_SET:  # PY_TYPE_SET
        if py_set_is_frozen(o) != 0:
            return global_addr("PyFrozenSet_Type")
        return global_addr("PySet_Type")
    if tag == PY_TYPE_COMPLEX:  # PY_TYPE_COMPLEX
        return global_addr("PyComplex_Type")
    if tag == PY_TYPE_BYTES:  # PY_TYPE_BYTES
        return global_addr("PyBytes_Type")
    if tag == PY_TYPE_BYTEARRAY:  # PY_TYPE_BYTEARRAY
        return global_addr("PyByteArray_Type")
    if tag == PY_TYPE_FUNC:  # PY_TYPE_FUNC
        capi_method: c_ptr = load_ptr(o, 16)
        if not ptr_is_null(capi_method):
            return global_addr("PyCFunction_Type")
        return global_addr("PyFunction_Type")
    if tag == PY_TYPE_CLASS:
        # A pcc class is an instance of its metaclass, type by default.
        meta = load_ptr(o, 112)  # metaclass
        if not ptr_is_null(meta):
            meta_type = _class_type(meta)
            if not ptr_is_null(meta_type):
                return meta_type
        return global_addr("PyType_Type")
    # Any other object (an iterator, a generator, a property): the type
    # object of the class type() gives it.
    cls = py_type_builtin(o)
    if ptr_is_null(cls):
        return null()
    found = _class_type(cls)
    py_decref(cls)
    return found


@c_abi_typed_export("pcc_capi_type_addr", "ptr", ("ptr",))
def pcc_capi_type_addr(o) -> c_ptr:
    if ptr_is_null(o):
        return global_addr("pcc_capi_unknown_type")
    if is_tagged_int(o):
        return global_addr("pcc_capi_tagged_int_type")
    if _is_type_object(o) != 0:
        # Lazy-populate the compatibility ob_type slot so Py_TYPE reads it.
        ob_type: c_ptr = load_ptr(o, 16)
        if ptr_is_null(ob_type):
            store_ptr(o, 16, global_addr("PyType_Type"))
        return ptr_add(o, 16)
    if load_i32(o, 8) == PY_TYPE_NONE and not ptr_eq(o, global_load_ptr("py_None")):
        _adopt_static_instance(o)
    tag: int = load_i32(o, 8)
    count: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")
    if tag >= (PY_TYPE_CEXT_TAG_BASE) and tag < (PY_TYPE_CEXT_TAG_BASE) + count:
        # A PyDescrObject keeps its declaring type at +16. Its own type is
        # a builtin token and has a stable Py_TYPE slot below.
        cls = pcc_capi_cext_type_at(tag - PY_TYPE_CEXT_TAG_BASE)
        if (not ptr_eq(cls, global_addr("PyMemberDescr_Type"))
                and not ptr_eq(cls, global_addr("PyGetSetDescr_Type"))
                and not ptr_eq(cls, global_addr("PyMethodDescr_Type"))
                and not ptr_eq(cls, global_addr("PyClassMethodDescr_Type"))
                and not ptr_eq(cls, global_addr("PyWrapperDescr_Type"))):
            return ptr_add(o, 16)
    found = pcc_capi_type(o)
    index: int = _static_type_index(found)
    if index >= 0:
        slot = ptr_add(global_addr("pcc_capi_static_type_slots"), index * 8)
        store_ptr(slot, 0, found)
        return slot
    if _class_type_tag(found) >= 0:
        return ptr_add(found, 912)
    if ptr_is_null(found):
        return global_addr("pcc_capi_unknown_type")
    # A C type reached through no slot of its own shares this one.
    store_ptr(global_addr("pcc_capi_other_type"), 0, found)
    return global_addr("pcc_capi_other_type")


@c_abi_typed_export("pcc_capi_size", "i64", ("ptr",))
def pcc_capi_size(o) -> int:
    if ptr_is_null(o) or is_tagged_int(o):
        return 0
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_LIST:  # PY_TYPE_LIST
        return py_list_len(o)
    if tag == PY_TYPE_TUPLE:  # PY_TYPE_TUPLE
        return py_tuple_len(o)
    if tag == PY_TYPE_DICT:  # CPython keeps the number of a dict's items in the place of a size.
        return py_dict_len(o)
    if tag == PY_TYPE_STR:  # PY_TYPE_STR
        return py_str_len(o)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:  # BYTES / BYTEARRAY / MEMORYVIEW
        return py_bytes_len(o)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        # cext var objects store ob_size at header + ob_type (offset 24).
        return load_i64(o, 24)
    # An instance of a subclass has the size of the value that it holds.
    held = py_tuple_payload(o)
    if not ptr_is_null(held):
        return py_tuple_len(held)
    held = py_bytes_payload(o)
    if ptr_is_null(held):
        held = py_bytearray_payload(o)
    if not ptr_is_null(held):
        return py_bytes_len(held)
    held = py_list_payload(o)
    if not ptr_is_null(held):
        return py_list_len(held)
    held = pcc_capi_dict_to_read(o)  # a frozendict as well
    if not ptr_is_null(held):
        return py_dict_len(held)
    return 0


@c_abi_typed_export("pcc_capi_set_size", "void", ("ptr", "i64"))
def pcc_capi_set_size(o, size: int) -> None:
    if ptr_is_null(o) or is_tagged_int(o):
        return
    tag: int = load_i32(o, 8)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        store_i64(o, 24, size)


@c_abi_typed_export("pcc_capi_typecheck", "i32", ("ptr", "ptr"))
def pcc_capi_typecheck(o, t) -> int:
    if ptr_is_null(o) or ptr_is_null(t):
        return 0
    t = _as_type(t)
    if ptr_eq(t, global_addr("PyBaseObject_Type")):
        # Every object is an instance of object.
        return 1
    ot: c_ptr = pcc_capi_type(o)
    if ptr_is_null(ot):
        # No type object could be made for it: answer the builtin checks
        # from the object, as its Py*_Check does.
        if ptr_eq(t, global_addr("PyTuple_Type")):
            return 1 if py_tuple_check(o) != 0 else 0
        if ptr_eq(t, global_addr("PyList_Type")):
            return 1 if py_list_check(o) != 0 else 0
        if ptr_eq(t, global_addr("PyDict_Type")):
            return 1 if py_dict_check(o) != 0 else 0
        if ptr_eq(t, global_addr("PyUnicode_Type")):
            return 1 if py_str_check(o) != 0 else 0
        if ptr_eq(t, global_addr("PyLong_Type")):
            return 1 if PyLong_Check(o) != 0 else 0
        if ptr_eq(t, global_addr("PyFloat_Type")):
            return 1 if PyFloat_Check(o) != 0 else 0
        return 0
    return _type_is_subtype(ot, t)


def _as_type(t) -> c_ptr:
    """A pcc class C code passes where a type is due (one it got from a C-API
    call that hands back Python values) stands for its type object."""
    if ptr_is_null(t) or is_tagged_int(t) or load_i32(t, 8) != PY_TYPE_CLASS:
        return t
    made = _class_type(t)
    if ptr_is_null(made):
        return t
    return made


pcc_capi_type_derives = extern("pcc_capi_type_derives", (c_ptr, c_ptr), c_int64)


def _tp_base_is(a, b) -> int:
    guard: int = 0
    while not ptr_is_null(a) and guard < 64:
        if ptr_eq(a, b):
            return 1
        a = load_ptr(a, 264)  # tp_base
        guard += 1
    return 0


def _type_is_subtype(a, b) -> int:
    """1 when b is a or a base of a: along the MRO of the class whose type
    object a is, which holds every base, along tp_mro for any other type."""
    if _class_type_tag(a) < 0:
        return pcc_capi_type_derives(a, b)
    cls = load_ptr(a, 920)
    count: int = load_i32(cls, 40)  # n_mro
    mro = load_ptr(cls, 48)
    if count <= 0 or ptr_is_null(mro):
        return _tp_base_is(a, b)
    index: int = 0
    while index < count:
        entry = _class_type(load_ptr(mro, index * 8))
        if ptr_eq(entry, b):
            return 1
        # A C type or a token in the MRO brings its own bases.
        if not ptr_is_null(entry) and _class_type_tag(entry) < 0 and pcc_capi_type_derives(entry, b) != 0:
            return 1
        index += 1
    # A base the MRO does not list (dict, for a dict subclass) is on tp_base.
    return _tp_base_is(load_ptr(a, 264), b)


@c_abi_typed_export("PyType_IsSubtype", "i32", ("ptr", "ptr"))
def PyType_IsSubtype(a, b) -> int:
    a = _as_type(a)
    b = _as_type(b)
    if not ptr_is_null(a) and ptr_eq(b, global_addr("PyBaseObject_Type")):
        # Every type derives from object, whether or not its tp_base says so.
        return 1
    return _type_is_subtype(a, b)


@c_abi_typed_export("pcc_capi_type_object_issubclass", "i64", ("ptr", "ptr"))
def pcc_capi_type_object_issubclass(derived, cls) -> int:
    if _is_type_object(derived) == 0 or _is_type_object(cls) == 0:
        return 0
    return PyType_IsSubtype(derived, cls)


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


# --- PyComplex_* numeric bridge ---------------------------------------
# Owns the 7 PyComplex_* C-API symbols.  PyComplexObject layout: 16-byte
# header, real at offset 16, imag at offset 24 (py_internal.h).  Complex
# values are built through the pcc-Python py_complex_new owner.

py_bytearray_payload = extern("py_bytearray_payload", (c_ptr,), c_ptr)
py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)
py_complex_payload = extern("py_complex_payload", (c_ptr,), c_ptr)
py_list_payload = extern("py_list_payload", (c_ptr,), c_ptr)
pcc_capi_dict_to_read = extern("pcc_capi_dict_to_read", (c_ptr,), c_ptr)
py_tuple_payload = extern("py_tuple_payload", (c_ptr,), c_ptr)
py_complex_new = extern("py_complex_new", (c_double, c_double), c_ptr)
PyFloat_AsDouble = extern("PyFloat_AsDouble", (c_ptr,), c_double)


def _is_complex(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_COMPLEX:  # PY_TYPE_COMPLEX
        return 1
    return 0


@c_abi_typed_export("PyComplex_FromDoubles", "ptr", ("f64", "f64"))
def PyComplex_FromDoubles(real: float, imag: float) -> c_ptr:
    return py_complex_new(real, imag)


pcc_capi_builtin_kind = extern("pcc_capi_builtin_kind", (c_ptr,), c_int64)
py_complex_special = extern("py_complex_special", (c_ptr,), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)


def _complex_parts(obj, parts) -> int:
    """Read ``obj`` as a complex into two doubles: a complex or an instance of
    a C type below it, what ``__complex__`` returns, else a real number. -1
    with an exception."""
    store_f64(parts, 0, -1.0)
    store_f64(parts, 8, 0.0)
    if ptr_is_null(obj):
        _type_error(cstr("bad argument type for built-in operation"))
        return -1
    payload = py_complex_payload(obj)
    if not ptr_is_null(payload):
        store_f64(parts, 0, load_f64(payload, 16))
        store_f64(parts, 8, load_f64(payload, 24))
        return 0
    if _is_c_complex(obj) != 0:
        store_f64(parts, 0, load_f64(obj, 24))
        store_f64(parts, 8, load_f64(obj, 32))
        return 0
    converted = py_complex_special(obj)
    if not ptr_is_null(converted):
        store_f64(parts, 0, load_f64(converted, 16))
        store_f64(parts, 8, load_f64(converted, 24))
        py_decref(converted)
        return 0
    if py_err_occurred() != 0:
        return -1
    real: float = PyFloat_AsDouble(obj)
    store_f64(parts, 0, real)
    if real == -1.0 and py_err_occurred() != 0:
        return -1
    return 0


def _is_c_complex(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    return pcc_capi_builtin_kind(pcc_capi_cext_type_for_object(obj)) == PY_TYPE_COMPLEX


@c_abi_typed_export("PyComplex_RealAsDouble", "f64", ("ptr",))
def PyComplex_RealAsDouble(obj) -> float:
    parts = stack_alloc(16)
    _complex_parts(obj, parts)
    return load_f64(parts, 0)


@c_abi_typed_export("PyComplex_ImagAsDouble", "f64", ("ptr",))
def PyComplex_ImagAsDouble(obj) -> float:
    parts = stack_alloc(16)
    if _complex_parts(obj, parts) != 0:
        return -1.0
    return load_f64(parts, 8)


@c_abi_typed_export("PyComplex_Check", "i32", ("ptr",))
def PyComplex_Check(obj) -> int:
    if not ptr_is_null(py_complex_payload(obj)):
        return 1
    return _is_c_complex(obj)


@c_abi_typed_export("PyComplex_CheckExact", "i32", ("ptr",))
def PyComplex_CheckExact(obj) -> int:
    return _is_complex(obj)


@c_abi_typed_export("PyComplex_FromCComplex", "ptr", ("{f64,f64}",))
def PyComplex_FromCComplex(value: complex) -> c_ptr:
    return PyComplex_FromDoubles(
        f64_pair_first(value),
        f64_pair_second(value),
    )


@c_abi_typed_export("PyComplex_AsCComplex", "{f64,f64}", ("ptr",))
def PyComplex_AsCComplex(obj) -> complex:
    parts = stack_alloc(16)
    _complex_parts(obj, parts)
    return f64_pair_make(load_f64(parts, 0), load_f64(parts, 8))


# --- PyMutex_* / PyGILState_* / PyOS_* -------------------------------
# There is no GIL. The GIL calls tell a stop of the world which threads may
# touch objects.  The integer and floating scanners are owned by the
# pcc-Python freestanding libc layer, so Linux acquires no host scanner.

pcc_strtod = extern("strtod", (c_ptr, c_ptr), c_double)
strtol_c = extern("strtol", (c_ptr, c_ptr, c_int32), c_long)
strtoul_c = extern("strtoul", (c_ptr, c_ptr, c_int32), c_long)


pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_extension_lock_enter = extern("pcc_extension_lock_enter", (), c_int64)
pcc_extension_lock_leave = extern("pcc_extension_lock_leave", (c_int64,), c_void)
pcc_thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)


pcc_capi_critical_sections_suspend = extern("pcc_capi_critical_sections_suspend", (), c_void)
pcc_capi_critical_sections_resume = extern("pcc_capi_critical_sections_resume", (), c_void)


@c_abi_typed_export("PyMutex_Lock", "void", ("ptr",))
def PyMutex_Lock(m) -> None:
    # Python.h permits adjacent, zero-initialized one-byte locks. Never
    # widen the exchange to the containing word. On contention publish a
    # stable frame while sleeping and rejoin before touching the byte.
    if atomic_test_and_set(m, 0, "acquire") == 0:
        return
    pcc_capi_critical_sections_suspend()
    while atomic_test_and_set(m, 0, "acquire") != 0:
        entered: int = pcc_thread_blocking_enter(frame_address())
        pcc_platform_sleep_ns(50000)
        pcc_thread_blocking_leave(entered)
    pcc_capi_critical_sections_resume()


@c_abi_typed_export("PyMutex_Unlock", "void", ("ptr",))
def PyMutex_Unlock(m) -> None:
    # An unlock of an unlocked mutex is a fatal C API misuse. Test it
    # atomically so that another thread can be trying to acquire the byte.
    if atomic_test_and_set(m, 0, "relaxed") == 0:
        pcc_platform_abort()
        return
    atomic_clear(m, 0, "release")


# PyGILState nesting on this thread, whether its first Ensure attached it, and
# the blocking regions that an Ensure interrupted, innermost first. Each entry
# is (the next entry, the region's frame, the nesting depth of that Ensure).
define_thread_local_i32("pcc_tls_gilstate_depth", 0)
define_thread_local_i32("pcc_tls_gilstate_attached", 0)
define_thread_local_ptr_null("pcc_tls_gilstate_interrupted")
define_thread_local_ptr_null("pcc_tls_gilstate_locked")
_INTERRUPTED_FRAME: int = 8
_INTERRUPTED_DEPTH: int = 16
_INTERRUPTED_BYTES: int = 24
malloc_c = extern("malloc", (c_int64,), c_ptr)
free_c = extern("free", (c_ptr,), c_void)
pcc_thread_registered = extern("pcc_thread_registered", (), c_int64)
pcc_thread_is_running = extern("pcc_thread_is_running", (), c_int64)
pcc_thread_blocking_interrupt = extern("pcc_thread_blocking_interrupt", (), c_ptr)
pcc_current_thread_id = extern("pcc_current_thread_id", (), c_int64)
pcc_thread_unregister_current = extern(
    "pcc_thread_unregister_current", (), c_void
)


@c_abi_typed_export("PyGILState_Ensure", "i64", ())
def PyGILState_Ensure() -> int:
    """Attach the calling thread before it touches an object.

    A thread the runtime has not seen joins the live set here; nested calls
    count. A thread inside Py_BEGIN_ALLOW_THREADS, as in a callback from a
    library, runs again until the matching Release: a collector takes a
    detached thread for one that touches no object. Returns
    PyGILState_UNLOCKED (1) when the thread was detached before."""
    detached: int = 0
    depth: int = load_i32(global_addr("pcc_tls_gilstate_depth"), 0) + 1
    if depth == 1 and pcc_thread_registered() == 0:
        store_i32(global_addr("pcc_tls_gilstate_attached"), 0, 1)
        pcc_current_thread_id()
        detached = 1
    frame = pcc_thread_blocking_interrupt()
    if not ptr_is_null(frame):
        entry = malloc_c(_INTERRUPTED_BYTES)
        if ptr_is_null(entry):
            pcc_platform_abort()
            return 0
        store_ptr(entry, 0, global_load_ptr("pcc_tls_gilstate_interrupted"))
        store_ptr(entry, _INTERRUPTED_FRAME, frame)
        store_i64(entry, _INTERRUPTED_DEPTH, depth)
        global_store_ptr("pcc_tls_gilstate_interrupted", entry)
        pcc_capi_critical_sections_resume()
        detached = 1
    store_i32(global_addr("pcc_tls_gilstate_depth"), 0, depth)
    if pcc_extension_lock_enter() != 0:
        # Release finds in bit depth & 63 that this Ensure took a turn.
        global_store_ptr("pcc_tls_gilstate_locked", int_to_ptr(
            ptr_to_int(global_load_ptr("pcc_tls_gilstate_locked")) | (1 << (depth & 63))))
    return detached


@c_abi_typed_export("PyGILState_Release", "void", ("i64",))
def PyGILState_Release(state: int) -> None:
    """Put the thread back as the matching Ensure found it.

    The outermost release of a thread Ensure attached leaves the live set,
    as CPython deletes the thread state that Ensure created."""
    depth: int = load_i32(global_addr("pcc_tls_gilstate_depth"), 0)
    if depth <= 0:
        return
    locked: int = ptr_to_int(global_load_ptr("pcc_tls_gilstate_locked"))
    if (locked & (1 << (depth & 63))) != 0:
        global_store_ptr("pcc_tls_gilstate_locked", int_to_ptr(locked ^ (1 << (depth & 63))))
        pcc_extension_lock_leave(1)
    store_i32(global_addr("pcc_tls_gilstate_depth"), 0, depth - 1)
    entry = global_load_ptr("pcc_tls_gilstate_interrupted")
    if not ptr_is_null(entry) and load_i64(entry, _INTERRUPTED_DEPTH) == depth:
        frame = load_ptr(entry, _INTERRUPTED_FRAME)
        global_store_ptr("pcc_tls_gilstate_interrupted", load_ptr(entry, 0))
        free_c(entry)
        pcc_capi_critical_sections_suspend()
        if pcc_thread_blocking_enter(frame) != 1:
            pcc_platform_abort()
        return
    if depth == 1 and load_i32(global_addr("pcc_tls_gilstate_attached"), 0) != 0:
        store_i32(global_addr("pcc_tls_gilstate_attached"), 0, 0)
        pcc_thread_unregister_current()


@c_abi_typed_export("PyGILState_Check", "i32", ())
def PyGILState_Check() -> int:
    """0 inside Py_BEGIN_ALLOW_THREADS. A thread that no call has counted yet may be the only one."""
    if pcc_thread_registered() != 0 and pcc_thread_is_running() == 0:
        return 0
    return 1


@c_abi_typed_export("PyOS_strtol", "long", ("ptr", "ptr", "i32"))
def PyOS_strtol(text, endptr, base: int) -> int:
    return strtol_c(text, endptr, base)


@c_abi_typed_export("PyOS_strtoul", "long", ("ptr", "ptr", "i32"))
def PyOS_strtoul(text, endptr, base: int) -> int:
    return strtoul_c(text, endptr, base)


@c_abi_typed_export("PyOS_string_to_double", "f64", ("ptr", "ptr", "ptr"))
def PyOS_string_to_double(text, endptr, overflow_exc) -> float:
    return pcc_strtod(text, endptr)


# --- PyType core (Ready/GenericAlloc/GenericNew/FromSpec/GetSlot/GetFlags/
# Modified) ----------------------------------------------------------
# Owns the heap-type creation and allocation surface.  PyTypeObject slot
# offsets are pinned from the fake-libc _typeobject mirror (tp_basicsize@40,
# tp_itemsize@48, tp_flags@176, tp_base@264, tp_alloc@312, tp_new@320,
# tp_name@32); PyType_Spec has name@0, basicsize@8, itemsize@12, flags@16,
# slots@24; PyType_Slot has slot@0, pfunc@8.

pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
calloc_c = extern("calloc", (c_int64, c_int64), c_ptr)
PyObject_Free = extern("PyObject_Free", (c_ptr,), c_void)
PyErr_NoMemory = extern("PyErr_NoMemory", (), c_ptr)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)


py_gc_track = extern("py_gc_track", (c_ptr,), c_void)


@c_abi_typed_export("pcc_capi_type_is_gc", "i64", ("ptr",))
def pcc_capi_type_is_gc(type_obj) -> int:
    """Whether the cycle collector tracks the type's instances: CPython's
    PyType_IS_GC (Py_TPFLAGS_HAVE_GC), with a tp_traverse to visit them."""
    if ptr_is_null(type_obj):
        return 0
    if (load_i64(type_obj, 176) & 16384) == 0:  # Py_TPFLAGS_HAVE_GC
        return 0
    if ptr_is_null(load_ptr(type_obj, 192)):  # tp_traverse
        return 0
    return 1


@c_abi_typed_export("PyType_GenericAlloc", "ptr", ("ptr", "i64"))
def PyType_GenericAlloc(type_obj, nitems: int) -> c_ptr:
    """Allocate an instance and, for a GC type, track it, as CPython does:
    the cycle collector finds cycles through extension objects only among
    the objects it tracks."""
    obj = pcc_capi_type_alloc_untracked(type_obj, nitems)
    if not ptr_is_null(obj) and pcc_capi_type_is_gc(type_obj) != 0:
        py_gc_track(obj)
    return obj


@c_abi_typed_export("pcc_capi_type_alloc_untracked", "ptr", ("ptr", "i64"))
def pcc_capi_type_alloc_untracked(type_obj, nitems: int) -> c_ptr:
    """An instance the collector does not track yet (PyObject_New,
    PyObject_GC_New: C code tracks it with PyObject_GC_Track once its fields
    are set)."""
    if ptr_is_null(type_obj):
        return null()
    tag: int = _cext_tag_for_type(type_obj)
    minsz: int = 16 + 8  # PyObjectHeader + ob_type slot
    basic: int = load_i64(type_obj, 40)  # tp_basicsize
    if basic < minsz:
        basic = minsz
    itemsize: int = load_i64(type_obj, 48)  # tp_itemsize
    if nitems < 0 or itemsize < 0:
        return PyErr_NoMemory()
    if itemsize != 0:
        # The ob_size word follows ob_type. Leave room for pointer alignment
        # before multiplying a caller-supplied item count.
        if basic < 32:
            basic = 32
        if basic > 9223372036854775800 or nitems > unsigned_div_i64(9223372036854775800 - basic, itemsize):
            return PyErr_NoMemory()
    size: int = basic + nitems * itemsize
    if itemsize != 0:
        size = (size + 7) & ~7
    obj = pcc_gc_alloc(size, tag, 0)
    if not ptr_is_null(obj):
        store_ptr(obj, 16, type_obj)  # ob_type slot
        if itemsize != 0:
            store_i64(obj, 24, nitems)  # ob_size
    return obj


@c_abi_typed_export("PyType_GenericNew", "ptr", ("ptr", "ptr", "ptr"))
def PyType_GenericNew(type_obj, args, kwds) -> c_ptr:
    if not ptr_is_null(type_obj):
        alloc = load_ptr(type_obj, 312)
        if not ptr_is_null(alloc):
            return call_ptr_ptr_i64(alloc, type_obj, 0)
    return PyType_GenericAlloc(type_obj, 0)


pcc_capi_type_inherit = extern("pcc_capi_type_inherit", (c_ptr,), c_int32)


_MANAGED_DICT: int = 1 << 4


def _ready_managed_dict(type_obj) -> int:
    """Give a fixed-size heap instance one aligned, collector-visible slot.

    PCC stores it after the extension's fields. The allocation size and
    dictionary offset always describe the same layout. A Python subclass
    adds slots after the complete base and keeps the base's dictionary.
    A C subclass can add fields directly after the base's C struct, so
    place the managed slot after those fields instead.
    """
    flags: int = load_i64(type_obj, 176)
    base = load_ptr(type_obj, 264)
    inherited: int = 0
    if not ptr_is_null(base):
        inherited = load_i64(base, 176) & _MANAGED_DICT
    if ((flags | inherited) & _MANAGED_DICT) == 0:
        return 0
    if (flags & 0x200) == 0 or pcc_capi_type_is_gc(type_obj) == 0:
        py_raise_owned(py_exc_new(64, cstr("a managed dictionary requires a GC heap type")))
        return -1
    if load_i64(type_obj, 48) != 0:
        _type_error(cstr("a variable-size extension type cannot reserve a fixed dictionary slot"))
        return -1
    size: int = load_i64(type_obj, 40)
    offset: int = load_i64(type_obj, 296)
    if inherited != 0 and offset == load_i64(base, 296):
        if size == load_i64(base, 40) or pcc_capi_type_is_python_class(type_obj) != 0:
            store_i64(type_obj, 176, flags | _MANAGED_DICT)
            return 0
    elif offset != 0:
        _type_error(cstr("a managed dictionary cannot have an explicit tp_dictoffset"))
        return -1
    if size < 24:
        size = 24
    if size > 9223372036854775792:
        PyErr_NoMemory()
        return -1
    offset = (size + 7) & ~7
    store_i64(type_obj, 296, offset)
    store_i64(type_obj, 40, offset + 8)
    store_i64(type_obj, 176, flags | _MANAGED_DICT)
    return 0


@c_abi_typed_export("PyType_Ready", "i32", ("ptr",))
def PyType_Ready(type_obj) -> int:
    """CPython's PyType_Ready: the MRO, and every slot the type leaves NULL
    from the classes of its MRO (py_capi_type_inherit_runtime)."""
    if ptr_is_null(type_obj):
        return -1
    if (load_i64(type_obj, 176) & (0x1000)) != 0:  # Py_TPFLAGS_READY
        return 0
    pcc_capi_type_type_ready()
    if (load_i64(type_obj, 176) & 0x200) == 0:  # Py_TPFLAGS_HEAPTYPE
        # A static type is immutable (Py_TPFLAGS_IMMUTABLETYPE).
        store_i64(type_obj, 176, load_i64(type_obj, 176) | 0x100)
    # The MRO tuple retains this exact address before the type registry
    # assigns its tag. A static header belongs to the extension image.
    # A freshly allocated PyHeapTypeObject can still be freed on error.
    pcc_capi_publish_static_header(type_obj)
    registered: int = 0
    if pcc_gc_pointer_is_managed(type_obj) == 0:
        registered = pcc_gc_pointer_register(type_obj)
        if registered < 0:
            PyErr_NoMemory()
            return -1
    if pcc_capi_type_inherit(type_obj) != 0 or _ready_managed_dict(type_obj) != 0:
        if registered == 1:
            pcc_gc_pointer_unregister(type_obj)
        return -1
    if ptr_is_null(load_ptr(type_obj, 16)):  # ob_type
        meta = load_ptr(load_ptr(type_obj, 264), 16)
        if ptr_is_null(meta):
            meta = global_addr("PyType_Type")
        store_ptr(type_obj, 16, meta)
    _cext_tag_for_type(type_obj)
    # tp_alloc on a metaclass initially gives a heap type the tag of an
    # ordinary extension instance. Once registered, dispatch it as a type
    # token just like PyType_FromSpec does. Its ob_type keeps the metaclass.
    if load_i32(type_obj, 8) >= PY_TYPE_CEXT_TAG_BASE:
        store_i32(type_obj, 8, PY_TYPE_NONE)
    store_i64(type_obj, 176, load_i64(type_obj, 176) | (0x1000))  # Py_TPFLAGS_READY
    return 0


@c_abi_typed_export("PyType_Modified", "void", ("ptr",))
def PyType_Modified(type_obj) -> None:
    return


@c_abi_typed_export("PyType_GetFlags", "i64", ("ptr",))
def PyType_GetFlags(type_obj) -> int:
    if ptr_is_null(type_obj):
        return 0
    return load_i64(type_obj, 176)  # tp_flags


# Where the function of each slot id (typeslots.h, 1 Py_bf_getbuffer to 82
# Py_tp_vectorcall) stands. The first array has the field of PyTypeObject that
# points to its method table: tp_as_async (88), tp_as_number (104),
# tp_as_sequence (112), tp_as_mapping (120), tp_as_buffer (168), or 0 for a
# field of the type itself. The second has the offset in that table.
define_global_i64_array(
    "pcc_capi_slot_tables",
    168, 168, 120, 120, 120, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104,
    104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104, 104,
    112, 112, 112, 112, 112, 112, 112, 112, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 104, 104, 88, 88, 88, 0, 88, 0,
)
define_global_i64_array(
    "pcc_capi_slot_offsets",
    0, 8, 16, 0, 8, 64, 0, 104, 72, 32, 144, 232, 264, 152, 208, 248, 192, 168, 224, 184, 176,
    200, 160, 256, 216, 128, 80, 88, 16, 48, 120, 56, 40, 24, 96, 8, 240, 112, 40, 8, 56, 64, 72,
    24, 0, 16, 312, 264, 344, 136, 200, 56, 384, 280, 288, 184, 72, 152, 128, 304, 336, 224, 232,
    240, 320, 96, 208, 80, 160, 144, 192, 248, 256, 328, 272, 280, 0, 8, 16, 400, 24, 408,
)


@c_abi_typed_export("PyType_GetSlot", "ptr", ("ptr", "i32"))
def PyType_GetSlot(type_obj, slot: int) -> c_ptr:
    if slot >= 88 and slot <= 91:  # The numbers of Python 3.15 for the first four.
        slot -= 87
    if ptr_is_null(type_obj) or slot < 1 or slot > 82:
        PyErr_BadInternalCall()
        return null()
    table = type_obj
    field: int = load_i64(global_addr("pcc_capi_slot_tables"), (slot - 1) * 8)
    if field != 0:
        table = load_ptr(type_obj, field)
        if ptr_is_null(table):
            # As in CPython, a slot of a method table the type lacks.
            return null()
    return load_ptr(table, load_i64(global_addr("pcc_capi_slot_offsets"), (slot - 1) * 8))


def _spec_slot_place(type_obj, slot: int) -> c_ptr:
    """The address that holds a slot of a type made from a spec.

    PyHeapTypeObject (912 bytes) carries the method tables: as_async@416,
    as_number@448, as_mapping@736, as_sequence@760, as_buffer@840. The type
    has one of them once its spec gives a slot from it.
    """
    table = type_obj
    field: int = load_i64(global_addr("pcc_capi_slot_tables"), (slot - 1) * 8)
    if field != 0:
        place: int = 840
        if field == 88:
            place = 416
        elif field == 104:
            place = 448
        elif field == 112:
            place = 760
        elif field == 120:
            place = 736
        table = ptr_add(type_obj, place)
        store_ptr(type_obj, field, table)
    return ptr_add(table, load_i64(global_addr("pcc_capi_slot_offsets"), (slot - 1) * 8))


py_property_new = extern("py_property_new", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_descriptor_property_init = extern("pcc_descriptor_property_init", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_descriptor_owned = extern("pcc_descriptor_owned", (c_ptr, c_int64), c_ptr)
py_descriptor_get = extern("py_descriptor_get", (c_ptr, c_ptr, c_ptr), c_ptr)
py_descriptor_set = extern("py_descriptor_set", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)


def _property_slots(token) -> None:
    """A C subtype has a PyObject header and one owned descriptor. Keep
    the base slots callable even when the C subtype replaces them."""
    if load_i64(token, 40) < 32:
        store_i64(token, 40, 32)
    store_ptr(token, 56, function_addr("pcc_capi_property_dealloc"))
    store_ptr(token, 192, function_addr("pcc_capi_property_traverse"))
    store_ptr(token, 200, function_addr("pcc_capi_property_clear"))
    store_ptr(token, 280, function_addr("pcc_capi_property_get"))
    store_ptr(token, 288, function_addr("pcc_capi_property_set"))
    store_ptr(token, 304, function_addr("pcc_capi_property_init"))
    store_ptr(token, 320, function_addr("pcc_capi_property_new"))


@c_abi_typed_export("pcc_capi_property_payload_slot", "ptr", ("ptr",))
def pcc_capi_property_payload_slot(value) -> c_ptr:
    base = pcc_capi_cext_type_for_object(value)
    while not ptr_is_null(base):
        cls = pcc_capi_class_type_owner(base)
        if not ptr_is_null(cls) and py_builtin_type_class_tag(cls) == PY_TYPE_PROPERTY:
            return ptr_add(value, 24)
        base = load_ptr(base, 264)
    return null()


@c_abi_typed_export("pcc_capi_property_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_property_new(type_obj, args, kwargs) -> c_ptr:
    if not ptr_is_null(pcc_capi_class_type_owner(type_obj)):
        return py_property_new(null(), null(), null())
    return PyType_GenericNew(type_obj, args, kwargs)


@c_abi_typed_export("pcc_capi_property_init", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_property_init(obj, args, kwargs) -> int:
    return pcc_descriptor_property_init(obj, args, kwargs)


@c_abi_typed_export("pcc_capi_property_get", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_property_get(obj, instance, owner) -> c_ptr:
    if ptr_is_null(instance) or ptr_eq(instance, global_load_ptr("py_None")):
        py_incref(obj)
        return obj
    held = pcc_descriptor_owned(obj, PY_TYPE_PROPERTY)
    if ptr_is_null(held):
        return null()
    result = py_descriptor_get(held, pcc_capi_type_to_value(instance), pcc_capi_type_to_value(owner))
    py_decref(held)
    return pcc_capi_class_to_type_new(result)


@c_abi_typed_export("pcc_capi_property_set", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_property_set(obj, instance, value) -> int:
    held = pcc_descriptor_owned(obj, PY_TYPE_PROPERTY)
    if ptr_is_null(held):
        return -1
    status: int = py_descriptor_set(held, pcc_capi_type_to_value(instance), pcc_capi_type_to_value(value))
    py_decref(held)
    return status


@c_abi_typed_export("pcc_capi_property_traverse", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_property_traverse(obj, visit, arg) -> int:
    slot = pcc_capi_property_payload_slot(obj)
    if not ptr_is_null(slot) and not ptr_is_null(load_ptr(slot, 0)):
        return _signed_i32(call_i64_ptr2(visit, load_ptr(slot, 0), arg))
    return 0


@c_abi_typed_export("pcc_capi_property_clear", "i32", ("ptr",))
def pcc_capi_property_clear(obj) -> int:
    slot = pcc_capi_property_payload_slot(obj)
    if not ptr_is_null(slot):
        pcc_gc_store_field_ptr(obj, slot, null())
    return 0


@c_abi_typed_export("pcc_capi_property_dealloc", "void", ("ptr",))
def pcc_capi_property_dealloc(obj) -> None:
    pcc_capi_property_clear(obj)


@c_abi_typed_export("pcc_capi_type_default_free", "void", ("ptr",))
def pcc_capi_type_default_free(op) -> None:
    # During tp_dealloc the runtime still owns the body. PyObject_Free
    # leaves that object for the outer deallocator to retire once.
    PyObject_Free(op)


PyTuple_Size = extern("PyTuple_Size", (c_ptr,), c_int64)
pcc_capi_raise_type_named = extern("pcc_capi_raise_type_named", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
PyTuple_GetItem = extern("PyTuple_GetItem", (c_ptr, c_int64), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)


def _instance_size(type_obj) -> int:
    """``tp_basicsize``, at least the object header, which object's own type
    object leaves out."""
    size: int = load_i64(type_obj, 40)
    return 24 if size < 24 else size


def _storage_base(type_obj) -> c_ptr:
    """CPython's solid_base: the last type of the tp_base chain that adds
    storage to the instances, apart from a ``__dict__`` or weak reference
    list at their end. The exception classes share one layout. Any other pcc
    class keeps its attributes outside of the C layout."""
    current = type_obj
    guard: int = 0
    while guard < 512:
        base = load_ptr(current, 264)  # tp_base
        if ptr_is_null(base):
            return current
        size: int = _instance_size(current)
        if _static_type_index(current) >= 0:
            return current
        if _class_type_tag(current) >= 0:
            if _instance_size(base) != size and (load_i64(current, 176) & 0x40000000) != 0:
                return current  # BaseException
        else:
            for_dict: int = load_i64(current, 296)
            for_weak: int = load_i64(current, 216)
            if for_weak != 0 and load_i64(base, 216) == 0 and for_weak + 8 == size:
                size -= 8
            if for_dict != 0 and load_i64(base, 296) == 0 and for_dict + 8 == size:
                size -= 8
            if size != _instance_size(base) or load_i64(current, 48) != load_i64(base, 48):
                return current
        current = base
        guard += 1
    return current


def _spec_bases_base(type_obj, bases) -> int:
    """Set tp_base, and tp_bases for several bases, from a bases tuple or a
    single type. As CPython's best_base does, tp_base is the base whose
    storage the instances extend. type itself, or a metatype, is a base like
    any other: _type_from_spec then gives the new metatype type's slots.
    Returns 0, or -1 with an exception set.
    """
    base = bases
    count: int = 1
    several: int = 0
    if not is_tagged_int(bases) and load_i32(bases, 8) == PY_TYPE_TUPLE:
        count = PyTuple_Size(bases)
        if count == 0:
            return 0
        several = 1
        base = PyTuple_GetItem(bases, 0)
    index: int = 0
    storage = null()
    while index < count:
        entry = base
        if index > 0:
            entry = PyTuple_GetItem(bases, index)
        if ptr_is_null(entry) or _is_type_object(entry) == 0:
            pcc_capi_raise_type_named(3, cstr("bases must be types; got '"), entry, cstr("'"))
            return -1
        if count > 1:
            if (load_i64(entry, 176) & 0x1000) == 0 and PyType_Ready(entry) < 0:  # Py_TPFLAGS_READY
                return -1
            wanted = _storage_base(entry)
            if ptr_is_null(storage):
                storage = wanted
            elif PyType_IsSubtype(storage, wanted) == 0:
                if PyType_IsSubtype(wanted, storage) == 0:
                    _type_error(cstr("multiple bases have instance lay-out conflict"))
                    return -1
                storage = wanted
                base = entry
        index += 1
    store_ptr(type_obj, 264, base)  # tp_base
    if several != 0 and count > 1:
        py_incref(bases)
        store_ptr(type_obj, 344, bases)  # tp_bases
    return 0


def _discard_spec_type(type_obj) -> None:
    bases = load_ptr(type_obj, 344)
    if not ptr_is_null(bases):
        py_decref(bases)
    # Its copies of the doc string, the members and the name.
    free_c(load_ptr(type_obj, 184))
    free_c(load_ptr(type_obj, 248))
    free_c(load_ptr(type_obj, 896))
    free_c(type_obj)


# --- type itself as a metatype base ------------------------------------
# PyTypeObject offsets of the slots type's instances (classes) use.  A
# metatype derives from type, so a spec metatype inherits each slot its spec
# leaves NULL, the way CPython's inherit_slots copies them.

def _is_metatype(type_obj) -> int:
    """1 when type_obj is type or derives from it through tp_base."""
    current = type_obj
    guard: int = 0
    while not ptr_is_null(current) and guard < 64:
        if ptr_eq(current, global_addr("PyType_Type")):
            return 1
        current = load_ptr(current, 264)  # tp_base
        guard += 1
    return 0


@c_abi_typed_export("pcc_capi_type_type_ready", "void", ())
def pcc_capi_type_type_ready() -> None:
    """Give the PyType_Type token type's own function slots, once.

    C code reads them straight from the token (upb finds type's tp_dealloc
    at the offset where a subtype keeps its own), so the extension loader
    calls this before an extension's PyInit runs.
    """
    token = global_addr("PyType_Type")
    if not ptr_is_null(load_ptr(token, 320)):  # tp_new
        return
    store_ptr(token, 56, function_addr("pcc_capi_type_dealloc"))
    store_ptr(token, 152, function_addr("pcc_capi_type_tp_getattro"))
    store_ptr(token, 160, function_addr("pcc_capi_type_setattro"))
    store_ptr(token, 192, function_addr("pcc_capi_type_traverse"))
    store_ptr(token, 200, function_addr("pcc_capi_type_clear"))
    # An extension can allocate a heap type directly from the metatype
    # before it has called PyType_Ready on any type of its own. Metaclasses
    # inherit these two slots just as they inherit type's constructor.
    store_ptr(token, 312, function_addr("PyType_GenericAlloc"))
    store_ptr(token, 328, function_addr("pcc_capi_type_default_free"))
    store_ptr(token, 336, function_addr("pcc_capi_type_tp_is_gc"))
    # A metatype inherits tp_traverse and tp_clear with this flag.
    store_i64(token, 176, load_i64(token, 176) | 0x4000)  # Py_TPFLAGS_HAVE_GC
    # A class's own dictionary is its tp_dict: C code that sets a class
    # attribute through type.__dictoffset__ finds it there.
    store_i64(token, 296, 272)  # tp_dictoffset
    pcc_capi_builtin_slots_ready()
    store_ptr(token, 320, function_addr("pcc_capi_type_new"))


pcc_capi_builtin_slots_ready = extern("pcc_capi_builtin_slots_ready", (), c_void)


@c_abi_typed_export("pcc_capi_type_tp_is_gc", "i32", ("ptr",))
def pcc_capi_type_tp_is_gc(type_obj) -> int:
    """type's tp_is_gc: a class is a collected object when it is a heap type."""
    if (load_i64(type_obj, 176) & 0x200) != 0:  # Py_TPFLAGS_HEAPTYPE
        return 1
    return 0


pcc_capi_type_getattro = extern("pcc_capi_type_getattro", (c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("pcc_capi_type_tp_getattro", "ptr", ("ptr", "ptr"))
def pcc_capi_type_tp_getattro(type_obj, name) -> c_ptr:
    """type's tp_getattro slot.  The lookup lives with the other type
    attribute code (py_capi_type_descriptor_runtime); function_addr only
    names a function of this module."""
    return pcc_capi_type_getattro(type_obj, name)


@c_abi_typed_export("pcc_capi_type_dealloc", "void", ("ptr",))
def pcc_capi_type_dealloc(type_obj) -> None:
    """type's tp_dealloc.  pcc keeps every C type it has seen (the tag
    registry holds raw pointers to them), so a class is never freed."""
    return


@c_abi_typed_export("pcc_capi_type_traverse", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_type_traverse(type_obj, visit, arg) -> int:
    """type's tp_traverse: the objects a class owns, its dict and bases."""
    if ptr_is_null(type_obj) or ptr_is_null(visit):
        return 0
    type_dict = load_ptr(type_obj, 272)  # tp_dict
    if not ptr_is_null(type_dict):
        status: int = _signed_i32(call_i64_ptr2(visit, type_dict, arg))
        if status != 0:
            return status
    type_bases = load_ptr(type_obj, 344)  # tp_bases
    if not ptr_is_null(type_bases):
        return _signed_i32(call_i64_ptr2(visit, type_bases, arg))
    return 0


@c_abi_typed_export("pcc_capi_type_clear", "i32", ("ptr",))
def pcc_capi_type_clear(type_obj) -> int:
    """type's tp_clear.  A class outlives every cycle it is in (see
    pcc_capi_type_dealloc), so there is nothing to break."""
    return 0


def _signed_i32(value: int) -> int:
    low: int = value & 4294967295
    if low >= 2147483648:
        return low - 4294967296
    return low


# --- type's tp_setattro ------------------------------------------------

PyType_GetQualName = extern("PyType_GetQualName", (c_ptr,), c_ptr)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
PyDict_SetItem = extern("PyDict_SetItem", (c_ptr, c_ptr, c_ptr), c_int32)
PyDict_DelItem = extern("PyDict_DelItem", (c_ptr, c_ptr), c_int32)
PyDict_Copy = extern("PyDict_Copy", (c_ptr,), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_obj_issubclass = extern("py_obj_issubclass", (c_ptr, c_ptr), c_int64)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)


def _type_dict(type_obj) -> c_ptr:
    """The class's own attribute dict, created on first use.  The type
    object holds the only reference; it is not GC-tracked memory, so the
    collector sees that reference as external and keeps the dict alive."""
    type_dict = load_ptr(type_obj, 272)  # tp_dict
    if ptr_is_null(type_dict):
        type_dict = py_dict_new()
        if not ptr_is_null(type_dict):
            store_ptr(type_obj, 272, type_dict)
    return type_dict


@c_abi_typed_export("pcc_capi_type_setattro", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_type_setattro(type_obj, name, value) -> int:
    """type.__setattr__ for a C type: the class dict, value NULL deletes."""
    if ptr_is_null(name) or is_tagged_int(name) or load_i32(name, 8) != PY_TYPE_STR:
        _type_error(cstr("attribute name must be string"))
        return -1
    name_text = PyUnicode_AsUTF8(name)
    if ptr_is_null(name_text):
        return -1
    if (PyType_GetFlags(type_obj) & 0x100) != 0:  # Py_TPFLAGS_IMMUTABLETYPE
        pcc_capi_raise_joined(
            3, cstr("cannot set '"), name_text, cstr("' attribute of immutable type '"),
            load_ptr(type_obj, 32), cstr("'"),
        )
        return -1
    handled = stack_alloc(8)
    store_i64(handled, 0, 0)
    status: int = pcc_capi_metatype_setattr(type_obj, name, value, handled)
    if load_i64(handled, 0) != 0:
        return status
    type_dict = _type_dict(type_obj)
    if ptr_is_null(type_dict):
        return -1
    if strcmp(name_text, cstr("__name__")) == 0 or strcmp(name_text, cstr("__qualname__")) == 0:
        return _set_type_name(type_obj, name_text, value)
    if ptr_is_null(value):
        if PyDict_DelItem(type_dict, name) != 0:
            py_clear_exception()
            pcc_capi_raise_joined(
                6, cstr("type object '"), load_ptr(type_obj, 32), cstr("' has no attribute '"),
                name_text, cstr("'"),
            )
            return -1
    elif PyDict_SetItem(type_dict, name, value) != 0:
        return -1
    if load_i8(name_text, 0) == 95 and load_i8(name_text, 1) == 95:
        return pcc_capi_type_special_changed(type_obj, name_text)
    return 0


pcc_capi_metatype_setattr = extern("pcc_capi_metatype_setattr", (c_ptr, c_ptr, c_ptr, c_ptr), c_int32)
pcc_capi_type_special_changed = extern("pcc_capi_type_special_changed", (c_ptr, c_ptr), c_int32)
py_clear_exception = extern("py_clear_exception", (), c_void)
pcc_capi_raise_joined = extern(
    "pcc_capi_raise_joined", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_void
)


def _set_type_name(type_obj, name_text, value) -> int:
    """Set or refuse to delete ``__name__`` or ``__qualname__``."""
    if ptr_is_null(value):
        pcc_capi_raise_joined(
            3, cstr("cannot delete '"), name_text, cstr("' attribute of type '"), load_ptr(type_obj, 32), cstr("'"),
        )
        return -1
    qualified: int = 1 if strcmp(name_text, cstr("__qualname__")) == 0 else 0
    if is_tagged_int(value) or load_i32(value, 8) != PY_TYPE_STR:
        pcc_capi_raise_joined(
            3, cstr("can only assign string to "), load_ptr(type_obj, 32),
            cstr(".__qualname__, not '") if qualified != 0 else cstr(".__name__, not '"),
            load_ptr(pcc_capi_type(value), 32), cstr("'"),
        )
        return -1
    previous = load_ptr(type_obj, 872)  # ht_qualname
    if qualified != 0:
        py_incref(value)
        store_ptr(type_obj, 872, value)
        if not ptr_is_null(previous):
            py_decref(previous)
        return 0
    if ptr_is_null(previous):
        # The qualified name stays what it was, also where it was the name.
        store_ptr(type_obj, 872, PyType_GetQualName(type_obj))
    text = _strdup(PyUnicode_AsUTF8(value))
    if ptr_is_null(text):
        PyErr_NoMemory()
        return -1
    # C code may still hold the old tp_name.
    store_ptr(type_obj, 32, text)
    return 0


# --- type's own methods, which every C type has ------------------------

define_global_null_ptr_array("pcc_capi_type_own_methods", 20)  # five PyMethodDef
PyList_Append = extern("PyList_Append", (c_ptr, c_ptr), c_int32)
PyList_New = extern("PyList_New", (c_int64,), c_ptr)
PyBool_FromLong = extern("PyBool_FromLong", (c_int64,), c_ptr)
py_obj_isinstance_real = extern("py_obj_isinstance_real", (c_ptr, c_ptr), c_int64)
py_obj_issubclass_real = extern("py_obj_issubclass_real", (c_ptr, c_ptr), c_int64)
pcc_capi_type_mro_classes = extern("pcc_capi_type_mro_classes", (c_ptr,), c_ptr)
pcc_capi_method_func_new = extern("pcc_capi_method_func_new", (c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("pcc_capi_type_mro_method", "ptr", ("ptr", "ptr"))
def pcc_capi_type_mro_method(type_obj, unused) -> c_ptr:
    """``cls.mro()``: the MRO as a list."""
    classes = pcc_capi_type_mro_classes(type_obj)
    result = PyList_New(0)
    if ptr_is_null(classes) or ptr_is_null(result):
        return null()
    count: int = PyTuple_Size(classes)
    index: int = 0
    while index < count:
        if PyList_Append(result, PyTuple_GetItem(classes, index)) != 0:
            return null()
        index += 1
    py_decref(classes)
    return result


@c_abi_typed_export("pcc_capi_type_subclasses_method", "ptr", ("ptr", "ptr"))
def pcc_capi_type_subclasses_method(type_obj, unused) -> c_ptr:
    """``cls.__subclasses__()``: the C types that name ``cls`` as a base."""
    result = PyList_New(0)
    if ptr_is_null(result):
        return null()
    count: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")
    index: int = 0
    while index < count:
        candidate = pcc_capi_cext_type_at(index)
        if not ptr_is_null(candidate) and _names_base(candidate, type_obj) != 0:
            if PyList_Append(result, candidate) != 0:
                return null()
        index += 1
    return result


def _names_base(candidate, type_obj) -> int:
    bases = load_ptr(candidate, 344)  # tp_bases
    if ptr_is_null(bases):
        return 0
    count: int = PyTuple_Size(bases)
    index: int = 0
    while index < count:
        if ptr_eq(PyTuple_GetItem(bases, index), type_obj):
            return 1
        index += 1
    return 0


@c_abi_typed_export("pcc_capi_type_instancecheck_method", "ptr", ("ptr", "ptr"))
def pcc_capi_type_instancecheck_method(type_obj, instance) -> c_ptr:
    matched: int = py_obj_isinstance_real(instance, type_obj)
    if matched < 0:
        return null()
    return PyBool_FromLong(matched)


@c_abi_typed_export("pcc_capi_type_subclasscheck_method", "ptr", ("ptr", "ptr"))
def pcc_capi_type_subclasscheck_method(type_obj, derived) -> c_ptr:
    matched: int = py_obj_issubclass_real(derived, type_obj)
    if matched < 0:
        return null()
    return PyBool_FromLong(matched)


def _own_method_row(index: int, name, function, flags: int) -> None:
    row = ptr_add(global_addr("pcc_capi_type_own_methods"), index * 32)
    store_ptr(row, 8, function)
    store_i64(row, 16, flags)
    store_ptr(row, 0, name)


@c_abi_typed_export("pcc_capi_type_member", "ptr", ("ptr", "ptr"))
def pcc_capi_type_member(type_obj, name) -> c_ptr:
    """NEW value of a method type gives every class, bound to ``type_obj``;
    NULL without an exception for another name."""
    rows = global_addr("pcc_capi_type_own_methods")
    if ptr_is_null(load_ptr(rows, 0)):
        _own_method_row(3, cstr("__subclasscheck__"), function_addr("pcc_capi_type_subclasscheck_method"), 8)
        _own_method_row(2, cstr("__instancecheck__"), function_addr("pcc_capi_type_instancecheck_method"), 8)
        _own_method_row(1, cstr("__subclasses__"), function_addr("pcc_capi_type_subclasses_method"), 4)
        _own_method_row(0, cstr("mro"), function_addr("pcc_capi_type_mro_method"), 4)
    index: int = 0
    while index < 4:
        row = ptr_add(rows, index * 32)
        if strcmp(load_ptr(row, 0), name) == 0:
            return pcc_capi_method_func_new(type_obj, row)
        index += 1
    return null()


@c_abi_typed_export("pcc_capi_type_object_setattr", "i64", ("ptr", "ptr", "ptr"))
def pcc_capi_type_object_setattr(type_obj, name, value) -> int:
    """setattr(cls, name, value) on a C type: the metatype's tp_setattro
    when it defines its own, else type's.  ``name`` is a C string. A builtin
    token or a pcc class's type object sets it on its class."""
    cls = pcc_capi_type_to_class(type_obj)
    if not ptr_is_null(cls):
        status_cls: int = py_obj_setattr(cls, name, value)
        py_decref(cls)
        return status_cls
    name_obj = py_str_new(name, _cstr_length(name))
    if ptr_is_null(name_obj):
        return -1
    pcc_capi_type_type_ready()
    setattro = function_addr("pcc_capi_type_setattro")
    meta = load_ptr(type_obj, 16)  # ob_type
    if not ptr_is_null(meta) and not ptr_is_null(load_ptr(meta, 160)):
        setattro = load_ptr(meta, 160)  # tp_setattro
    status: int = _signed_i32(pcc_extension_call_i64_ptr3(setattro, type_obj, name_obj, value))
    py_decref(name_obj)
    return status


def _cstr_length(text) -> int:
    i: int = 0
    while load_i8(text, i) != 0:
        i += 1
    return i


pcc_capi_type_mro_at = extern("pcc_capi_type_mro_at", (c_ptr, c_int64), c_ptr)


@c_abi_typed_export("pcc_capi_type_native_base_issubclass", "i64", ("ptr", "ptr"))
def pcc_capi_type_native_base_issubclass(type_obj, cls) -> int:
    """issubclass(C type, class): a C type is a subclass of the builtin and
    pcc classes its MRO holds (np.float64 of float) and of their bases."""
    root = global_addr("PyBaseObject_Type")
    index: int = 1
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            return 0
        if not ptr_eq(entry, root) and pcc_capi_type_has_class(entry) != 0:
            base = pcc_capi_type_to_class(entry)
            if not ptr_is_null(base):
                matched: int = py_obj_issubclass(base, cls)
                py_decref(base)
                if matched != 0:
                    return matched
        index += 1
    return 0


# --- type_new: a class made by calling a metatype ----------------------
# CPython's type.__new__(metatype, name, bases, dict) for the C-API: a heap
# type of metatype->tp_basicsize bytes (a metatype's own data follows the
# PyHeapTypeObject part), whose instances have the layout of its one C
# extension base.  pcc classes among the bases stay in tp_bases, where
# attribute lookup and isinstance/issubclass find them.



def _strdup(text) -> c_ptr:
    length: int = _cstr_length(text)
    copy = malloc_c(length + 1)
    if ptr_is_null(copy):
        return null()
    i: int = 0
    while i <= length:
        store_i8(copy, i, load_i8(text, i))
        i += 1
    return copy


def _tuple_item(items, index: int) -> c_ptr:
    """BORROW an item as the tuple holds it: a pcc class stays a class."""
    item = py_tuple_get(items, index)
    if not ptr_is_null(item) and not is_tagged_int(item):
        py_decref(item)
    return item


def _type_new_solid_base(bases) -> c_ptr:
    """The one C type among bases whose layout instances take, or
    object's token when there is none.  NULL with TypeError when two C
    bases neither of which derives from the other, or a base that is not a
    class."""
    solid = null()
    count: int = PyTuple_Size(bases)
    index: int = 0
    while index < count:
        base = _tuple_item(bases, index)
        if ptr_is_null(base) or is_tagged_int(base):
            _type_error(cstr("bases must be types"))
            return null()
        if _is_type_object(base) != 0:
            if ptr_is_null(solid) or PyType_IsSubtype(base, solid) != 0:
                solid = base
            elif PyType_IsSubtype(solid, base) == 0:
                _type_error(cstr("multiple bases have instance lay-out conflict"))
                return null()
        elif load_i32(base, 8) != PY_TYPE_CLASS:
            _type_error(cstr("bases must be types"))
            return null()
        index += 1
    if ptr_is_null(solid):
        return global_addr("PyBaseObject_Type")
    return solid


@c_abi_typed_export("pcc_capi_type_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_type_new(metatype, args, kwds) -> c_ptr:
    if (
        ptr_is_null(args)
        or is_tagged_int(args)
        or load_i32(args, 8) != PY_TYPE_TUPLE
        or PyTuple_Size(args) != 3
    ):
        _type_error(cstr("type.__new__() takes exactly 3 arguments"))
        return null()
    name = PyTuple_GetItem(args, 0)
    bases = PyTuple_GetItem(args, 1)
    namespace = PyTuple_GetItem(args, 2)
    if ptr_is_null(name) or is_tagged_int(name) or load_i32(name, 8) != PY_TYPE_STR:
        _type_error(cstr("type.__new__() argument 1 must be str"))
        return null()
    if ptr_is_null(bases) or is_tagged_int(bases) or load_i32(bases, 8) != PY_TYPE_TUPLE:
        _type_error(cstr("type.__new__() argument 2 must be tuple"))
        return null()
    if (
        ptr_is_null(namespace)
        or is_tagged_int(namespace)
        or load_i32(namespace, 8) != PY_TYPE_DICT
    ):
        _type_error(cstr("type.__new__() argument 3 must be dict"))
        return null()
    if ptr_is_null(metatype) or _is_metatype(metatype) == 0:
        _type_error(cstr("type.__new__(X): X is not a type object"))
        return null()
    solid = _type_new_solid_base(bases)
    if ptr_is_null(solid):
        return null()
    name_text = PyUnicode_AsUTF8(name)
    if ptr_is_null(name_text):
        return null()
    size: int = load_i64(metatype, 40)  # the metatype's tp_basicsize
    if size < 912:
        size = 912  # sizeof(PyHeapTypeObject)
    type_obj = calloc_c(1, size)
    if ptr_is_null(type_obj):
        PyErr_NoMemory()
        return null()
    type_name = _strdup(name_text)
    type_dict = PyDict_Copy(namespace)
    if ptr_is_null(type_name) or ptr_is_null(type_dict):
        if not ptr_is_null(type_name):
            free_c(type_name)
        free_c(type_obj)
        if ptr_is_null(type_dict):
            return null()
        PyErr_NoMemory()
        return null()
    store_i64(type_obj, 0, 1)  # refcount
    store_i32(type_obj, 8, PY_TYPE_NONE)
    store_ptr(type_obj, 16, metatype)  # ob_type
    store_ptr(type_obj, 32, type_name)  # tp_name
    # A heap type owns its method tables, so an inherited slot and one the
    # class body overrides can stand side by side.
    store_ptr(type_obj, 88, ptr_add(type_obj, 416))  # tp_as_async
    store_ptr(type_obj, 104, ptr_add(type_obj, 448))  # tp_as_number
    store_ptr(type_obj, 112, ptr_add(type_obj, 760))  # tp_as_sequence
    store_ptr(type_obj, 120, ptr_add(type_obj, 736))  # tp_as_mapping
    store_ptr(type_obj, 168, ptr_add(type_obj, 840))  # tp_as_buffer
    store_i64(type_obj, 176, 0x200 | 0x400)  # HEAPTYPE | BASETYPE
    store_ptr(type_obj, 264, solid)  # tp_base
    store_ptr(type_obj, 272, type_dict)  # tp_dict
    py_incref(bases)
    store_ptr(type_obj, 344, bases)  # tp_bases
    if (
        _type_new_qualname(type_obj, name, type_dict) != 0
        or _implicit_method(type_dict, cstr("__new__"), 0) != 0
        or _implicit_method(type_dict, cstr("__init_subclass__"), 1) != 0
        or _implicit_method(type_dict, cstr("__class_getitem__"), 1) != 0
        or _type_new_instance_dict(type_obj, solid, type_dict) != 0
        or PyType_Ready(type_obj) < 0
        or pcc_capi_type_fix_slots(type_obj) != 0
    ):
        return null()
    inherits_hook: int = _inherits_init_subclass(type_obj)
    if inherits_hook < 0 or pcc_class_finish_native_type(type_obj, type_dict, inherits_hook, kwds) != 0:
        return null()
    return type_obj


py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int64), c_ptr)
pcc_class_finish_native_type = extern("pcc_class_finish_native_type", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)


def _inherits_init_subclass(type_obj) -> int:
    """1 when a base of ``type_obj`` other than object defines
    ``__init_subclass__``, else 0; -1 with an exception set."""
    key = py_str_new(cstr("__init_subclass__"), 17)
    if ptr_is_null(key):
        return -1
    found: int = 0
    index: int = 1
    while found == 0 and index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry) or ptr_eq(entry, global_addr("PyBaseObject_Type")):
            break
        owner = pcc_capi_class_type_owner(entry)
        attrs = load_ptr(entry, 272)  # tp_dict
        if not ptr_is_null(owner):
            attrs = py_class_attrs_dict(owner, 0)
        if not ptr_is_null(attrs) and py_dict_contains(attrs, key) != 0:
            found = 1
        index += 1
    py_decref(key)
    return found


pcc_capi_type_fix_slots = extern("pcc_capi_type_fix_slots", (c_ptr,), c_int32)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)


py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_func_kind = extern("py_func_kind", (c_ptr,), c_int64)
py_staticmethod_new = extern("py_staticmethod_new", (c_ptr,), c_ptr)
py_classmethod_new = extern("py_classmethod_new", (c_ptr,), c_ptr)


def _type_new_qualname(type_obj, name, type_dict) -> int:
    """Take ``__qualname__`` out of the namespace. Without one the qualified name
    is the name."""
    key = py_str_new(cstr("__qualname__"), 12)
    if ptr_is_null(key):
        return -1
    declared = py_dict_get(type_dict, key)
    status: int = 0
    if ptr_is_null(declared):
        status = -1 if py_err_occurred() != 0 else 0
        declared = name
        py_incref(declared)
    elif is_tagged_int(declared) or load_i32(declared, 8) != PY_TYPE_STR:
        pcc_capi_raise_type_named(3, cstr("type __qualname__ must be a str, not "), declared, cstr(""))
        status = -1
    else:
        status = PyDict_DelItem(type_dict, key)
    py_decref(key)
    store_ptr(type_obj, 872, declared)  # ht_qualname
    return status


def _implicit_method(type_dict, name, of_class: int) -> int:
    """A plain function under one of the names type.__new__ treats specially
    becomes a static method, or a class method."""
    key = py_str_new(name, _cstr_length(name))
    if ptr_is_null(key):
        return -1
    value = py_dict_get(type_dict, key)
    status: int = 0
    if (
        not ptr_is_null(value)
        and not is_tagged_int(value)
        and load_i32(value, 8) == PY_TYPE_FUNC
        and py_func_kind(value) == 0
    ):
        wrapped = null()
        if of_class != 0:
            wrapped = py_classmethod_new(value)
        else:
            wrapped = py_staticmethod_new(value)
        if ptr_is_null(wrapped):
            status = -1
        else:
            py_dict_set(type_dict, key, wrapped)
            py_decref(wrapped)
    if not ptr_is_null(value) and not is_tagged_int(value):
        py_decref(value)
    py_decref(key)
    return status


def _type_new_instance_dict(type_obj, solid, type_dict) -> int:
    """Give instances, after the base's own data, the places that the class
    body names in ``__slots__``, or else a ``__dict__`` unless the base has
    one."""
    size: int = load_i64(solid, 40)  # tp_basicsize
    if size < 24:
        size = 24
    store_i64(type_obj, 40, size)
    key = py_str_new(cstr("__slots__"), 9)
    if ptr_is_null(key):
        return -1
    declared = py_dict_get(type_dict, key)
    py_decref(key)
    wants_dict: int = 1
    if not ptr_is_null(declared):
        wants_dict = _type_new_slots(type_obj, solid, type_dict, declared)
        if not is_tagged_int(declared):
            py_decref(declared)
        if wants_dict < 0:
            return -1
    if wants_dict != 0 and load_i64(solid, 296) == 0 and load_i64(solid, 48) == 0:
        size = (load_i64(type_obj, 40) + 7) & ~7
        store_i64(type_obj, 296, size)  # tp_dictoffset
        store_i64(type_obj, 40, size + 8)
        _type_new_collected(type_obj)
    return 0


def _type_new_collected(type_obj) -> None:
    store_i64(type_obj, 176, load_i64(type_obj, 176) | 0x4000)  # Py_TPFLAGS_HAVE_GC
    store_ptr(type_obj, 192, function_addr("pcc_capi_subtype_traverse"))
    store_ptr(type_obj, 200, function_addr("pcc_capi_subtype_clear"))


def _type_new_slots(type_obj, solid, type_dict, declared) -> int:
    """Give instances a place, and the type a member, for each name in the
    class body's ``__slots__``. 1 when ``__dict__`` is among them, else 0; -1
    with an exception."""
    if not is_tagged_int(declared) and load_i32(declared, 8) == PY_TYPE_STR:
        names = PyTuple_New(1)
        if not ptr_is_null(names):
            py_incref(declared)
            PyTuple_SetItem(names, 0, declared)
    else:
        names = PySequence_Tuple(declared)
    if ptr_is_null(names):
        return -1
    count: int = PyTuple_Size(names)
    wants_dict: int = -1
    members = calloc_c(count + 1, 40)
    if ptr_is_null(members):
        PyErr_NoMemory()
    elif count > 0 and load_i64(solid, 48) != 0:
        _build_error(3, cstr("nonempty __slots__ not supported for subtype of '"), load_ptr(solid, 32), cstr("'"))
    else:
        store_ptr(type_obj, 248, members)  # tp_members
        wants_dict = _fill_slot_members(type_obj, solid, type_dict, names, members)
    py_decref(names)
    return wants_dict


def _fill_slot_members(type_obj, solid, type_dict, names, members) -> int:
    offset: int = (load_i64(type_obj, 40) + 7) & ~7
    wants_dict: int = 0
    filled: int = 0
    index: int = 0
    while index < PyTuple_Size(names):
        name = PyTuple_GetItem(names, index)
        index += 1
        if is_tagged_int(name) or load_i32(name, 8) != PY_TYPE_STR:
            pcc_capi_raise_type_named(3, cstr("__slots__ items must be strings, not '"), name, cstr("'"))
            return -1
        text = PyUnicode_AsUTF8(name)
        if ptr_is_null(text):
            return -1
        if py_str_isidentifier(name) == 0:
            _type_error(cstr("__slots__ must be identifiers"))
            return -1
        if strcmp(text, cstr("__dict__")) == 0:
            if load_i64(solid, 296) != 0 or wants_dict != 0:
                _type_error(cstr("__dict__ slot disallowed: we already got one"))
                return -1
            wants_dict = 1
        elif strcmp(text, cstr("__weakref__")) != 0:
            text = pcc_class_slot_field(load_ptr(type_obj, 32), text)
            if ptr_is_null(text):
                return -1
            key = py_str_new(text, _cstr_length(text))
            if ptr_is_null(key):
                return -1
            taken: int = py_dict_contains(type_dict, key)
            py_decref(key)
            if taken != 0:
                return _build_error(2, cstr("'"), text, cstr("' in __slots__ conflicts with class variable"))
            member = ptr_add(members, filled * 40)
            store_ptr(member, 0, text)
            store_i32(member, 8, _T_OBJECT_EX)
            store_i64(member, 16, offset)
            offset += 8
            filled += 1
    if filled > 0:
        store_i64(type_obj, 40, offset)
        _type_new_collected(type_obj)
    return wants_dict


def _subtype_layout_base(type_obj) -> c_ptr:
    """The base whose C code laid out the instance: the first one that does
    not use the slots type_new gives a class."""
    mine = function_addr("pcc_capi_subtype_traverse")
    base = load_ptr(type_obj, 264)
    guard: int = 0
    while not ptr_is_null(base) and guard < 64:
        if not ptr_eq(load_ptr(base, 192), mine):
            return base
        base = load_ptr(base, 264)
        guard += 1
    return null()


def _subtype_member(type_obj, index: int) -> c_ptr:
    """Place ``index`` among those that ``__slots__`` gives the instances of a
    class and of its Python bases, or NULL after the last."""
    mine = function_addr("pcc_capi_subtype_traverse")
    guard: int = 0
    while not ptr_is_null(type_obj) and guard < 64 and ptr_eq(load_ptr(type_obj, 192), mine):
        member = load_ptr(type_obj, 248)
        while not ptr_is_null(member) and not ptr_is_null(load_ptr(member, 0)):
            if index == 0:
                return member
            index -= 1
            member = ptr_add(member, 40)
        type_obj = load_ptr(type_obj, 264)
        guard += 1
    return null()


def _subtype_dict_slot(o, type_obj) -> c_ptr:
    # The defining extension type already visits its managed dictionary.
    if (load_i64(type_obj, 176) & _MANAGED_DICT) != 0:
        return null()
    offset: int = load_i64(type_obj, 296)
    if offset <= 0:
        return null()
    return ptr_add(o, offset)


@c_abi_typed_export("pcc_capi_subtype_traverse", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_subtype_traverse(o, visit, arg) -> int:
    """tp_traverse of a class type_new made: the instance's ``__dict__``, then
    what the C base's instances hold."""
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj) or ptr_is_null(visit):
        return 0
    slot = _subtype_dict_slot(o, type_obj)
    if not ptr_is_null(slot):
        held = load_ptr(slot, 0)
        if not ptr_is_null(held):
            status: int = _signed_i32(call_i64_ptr2(visit, held, arg))
            if status != 0:
                return status
    index: int = 0
    member = _subtype_member(type_obj, index)
    while not ptr_is_null(member):
        held = load_ptr(o, load_i64(member, 16))
        if not ptr_is_null(held):
            status = _signed_i32(call_i64_ptr2(visit, held, arg))
            if status != 0:
                return status
        index += 1
        member = _subtype_member(type_obj, index)
    base = _subtype_layout_base(type_obj)
    if not ptr_is_null(base):
        traverse = load_ptr(base, 192)
        if not ptr_is_null(traverse):
            return _signed_i32(call_i64_ptr3(traverse, o, visit, arg))
    return 0


@c_abi_typed_export("pcc_capi_subtype_clear", "i32", ("ptr",))
def pcc_capi_subtype_clear(o) -> int:
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return 0
    base = _subtype_layout_base(type_obj)
    if not ptr_is_null(base):
        clear = load_ptr(base, 200)
        if not ptr_is_null(clear):
            call_i64_ptr1(clear, o)
    pcc_capi_subtype_release(o, type_obj)
    return 0


@c_abi_typed_export("pcc_capi_subtype_release", "void", ("ptr", "ptr"))
def pcc_capi_subtype_release(o, type_obj) -> None:
    """Drop the ``__dict__`` and the ``__slots__`` that type_new added, which
    the C base's tp_dealloc does not know about."""
    if ptr_eq(load_ptr(type_obj, 192), function_addr("pcc_capi_subtype_traverse")):
        slot = _subtype_dict_slot(o, type_obj)
        if not ptr_is_null(slot):
            pcc_gc_store_ptr(o, slot, null())
        index: int = 0
        member = _subtype_member(type_obj, index)
        while not ptr_is_null(member):
            pcc_gc_store_ptr(o, ptr_add(o, load_i64(member, 16)), null())
            index += 1
            member = _subtype_member(type_obj, index)


@c_abi_typed_export("pcc_capi_type_is_python_class", "i64", ("ptr",))
def pcc_capi_type_is_python_class(type_obj) -> int:
    """Whether type_new made the type (a class statement over a C type)."""
    if ptr_eq(load_ptr(type_obj, 104), ptr_add(type_obj, 448)):
        return 1
    return 0


PySequence_Tuple = extern("PySequence_Tuple", (c_ptr,), c_ptr)
py_str_isidentifier = extern("py_str_isidentifier", (c_ptr,), c_int64)
pcc_class_slot_field = extern("pcc_class_slot_field", (c_ptr, c_ptr), c_ptr)
PyTuple_New = extern("PyTuple_New", (c_int64,), c_ptr)
PyTuple_SetItem = extern("PyTuple_SetItem", (c_ptr, c_int64, c_ptr), c_int32)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)
PyObject_Call = extern("PyObject_Call", (c_ptr, c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("pcc_capi_type_from_namespace", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_type_from_namespace(name, bases, namespace) -> c_ptr:
    """pcc_capi_type_from_objects for the C string ``name``."""
    name_obj = PyUnicode_FromString(name)
    if ptr_is_null(name_obj):
        return null()
    result = pcc_capi_type_from_objects(name_obj, bases, namespace, null())
    py_decref(name_obj)
    return result


@c_abi_typed_export("pcc_capi_type_from_objects", "ptr", ("ptr", "ptr", "ptr", "ptr"))
def pcc_capi_type_from_objects(name_obj, bases, namespace, keywords) -> c_ptr:
    """CPython's ``type(name, bases, namespace, **keywords)`` for ``bases``
    that name a C extension type. ``keywords`` is a dict or NULL.

    The metaclass is the most derived ``type(base)`` of the C bases
    (_PyType_CalculateMetaclass). ``type`` itself builds the heap type here;
    another metaclass is called, and like upb's MessageMeta may return a
    class that is not an instance of it.
    """
    winner = global_addr("PyType_Type")
    count: int = PyTuple_Size(bases)
    index: int = 0
    while index < count:
        base = _tuple_item(bases, index)
        if _is_type_object(base) != 0:
            meta = load_ptr(base, 16)  # ob_type
            if ptr_is_null(meta):
                meta = global_addr("PyType_Type")
            if PyType_IsSubtype(winner, meta) == 0:
                if PyType_IsSubtype(meta, winner) == 0:
                    _type_error(cstr("metaclass conflict: the metaclass of a derived class must be a (non-strict) subclass of the metaclasses of all its bases"))
                    return null()
                winner = meta
        index += 1
    args = PyTuple_New(3)
    if ptr_is_null(args):
        return null()
    py_incref(name_obj)
    PyTuple_SetItem(args, 0, name_obj)
    py_incref(bases)
    PyTuple_SetItem(args, 1, bases)
    py_incref(namespace)
    PyTuple_SetItem(args, 2, namespace)
    if ptr_eq(winner, global_addr("PyType_Type")):
        result = pcc_capi_type_new(winner, args, keywords)
    else:
        result = PyObject_Call(winner, args, keywords)
    py_decref(args)
    return result


@c_abi_typed_export("PyType_FromSpec", "ptr", ("ptr",))
def PyType_FromSpec(spec) -> c_ptr:
    return _type_from_spec(spec, null(), null())


@c_abi_typed_export("PyType_FromSpecWithBases", "ptr", ("ptr", "ptr"))
def PyType_FromSpecWithBases(spec, bases) -> c_ptr:
    return _type_from_spec(spec, bases, null())


@c_abi_typed_export("pcc_capi_type_spec_meta", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_type_spec_meta(spec, bases, metaclass) -> c_ptr:
    return _type_from_spec(spec, bases, metaclass)


def _spec_metaclass(requested, type_obj):
    # Select the most derived compatible metaclass of the bases before
    # publishing any type registry entry.
    default = global_addr("PyType_Type")
    winner = requested
    if ptr_is_null(winner):
        winner = default
    if not _is_type_object(winner) or not _is_metatype(winner):
        _type_error(cstr("metaclass conflict: the metaclass of a derived class must be a (non-strict) subclass of the metaclasses of all its bases"))
        return null()
    bases = load_ptr(type_obj, 344)
    count: int = 1
    if not ptr_is_null(bases):
        count = PyTuple_Size(bases)
    index: int = 0
    while index < count:
        base = load_ptr(type_obj, 264)
        if not ptr_is_null(bases):
            base = PyTuple_GetItem(bases, index)
        index += 1
        if ptr_is_null(base):
            continue
        inherited = load_ptr(base, 16)
        if not ptr_is_null(inherited) and not PyType_IsSubtype(winner, inherited):
            if not PyType_IsSubtype(inherited, winner):
                _type_error(cstr("metaclass conflict: the metaclass of a derived class must be a (non-strict) subclass of the metaclasses of all its bases"))
                return null()
            winner = inherited
    if not ptr_eq(winner, default):
        pcc_capi_type_type_ready()
        # NULL is a metaclass that cannot be called, which a spec may still use.
        make = load_ptr(winner, 320)  # tp_new
        if not ptr_is_null(make) and not ptr_eq(make, load_ptr(default, 320)):
            _type_error(cstr("Metaclasses with custom tp_new are not supported."))
            return null()
        if load_i64(winner, 40) > 912:
            _type_error(cstr("pcc: metaclass instance exceeds the heap type layout"))
            return null()
    return winner


pcc_capi_slots_gather = extern("pcc_capi_slots_gather", (c_ptr, c_ptr, c_int32, c_int32), c_int32)
pcc_capi_type_frozen_base = extern("pcc_capi_type_frozen_base", (c_ptr, c_ptr), c_int32)
pcc_capi_type_size_error = extern("pcc_capi_type_size_error", (c_ptr, c_int64, c_ptr, c_int64), c_int32)


pcc_capi_join_parts = extern("pcc_capi_join_parts", (c_ptr, c_ptr, c_int64), c_void)
PyErr_WarnEx = extern("PyErr_WarnEx", (c_ptr, c_ptr, c_int64), c_int32)


def _system_error(message) -> None:
    py_raise_owned(py_exc_new(64, message))


def _build_error(kind: int, before, name, after) -> int:
    pcc_capi_raise_joined(kind, before, name, after, cstr(""), cstr(""))
    return -1


def _spec_offset_member(type_obj, name, offset: int) -> None:
    """The members through which a type gives the struct's three offsets."""
    if strcmp(name, cstr("__dictoffset__")) == 0:
        store_i64(type_obj, 296, offset)
    elif strcmp(name, cstr("__weaklistoffset__")) == 0:
        store_i64(type_obj, 216, offset)
    elif strcmp(name, cstr("__vectorcalloffset__")) == 0:
        store_i64(type_obj, 64, offset)


def _build_members(type_obj, given, start: int, extra: int) -> int:
    """Copy the PyMemberDef array. An offset with Py_RELATIVE_OFFSET counts
    from ``start``, where the type's own storage begins; ``extra`` is the size
    of that storage, 0 for a type that gives its whole size."""
    count: int = 0
    while not ptr_is_null(load_ptr(given, count * 40)):
        count += 1
    members = calloc_c(count + 1, 40)
    if ptr_is_null(members):
        PyErr_NoMemory()
        return -1
    memcpy(members, given, count * 40)
    store_ptr(type_obj, 248, members)  # tp_members
    member = members
    while not ptr_is_null(load_ptr(member, 0)):
        offset: int = load_i64(member, 16)
        flags: int = load_i32(member, 24)
        if (flags & 8) != 0:  # Py_RELATIVE_OFFSET
            if extra == 0:
                _system_error(cstr("With Py_RELATIVE_OFFSET, basicsize must be extended"))
                return -1
            if offset < 0:
                _system_error(cstr("Member offset must not be negative"))
                return -1
            if offset >= extra:
                _system_error(cstr("Member offset out of range (0..extra_basicsize)"))
                return -1
            offset += start
            store_i64(member, 16, offset)
            store_i32(member, 24, flags & ~8)
        if load_i32(member, 8) == _T_PYSSIZET:
            _spec_offset_member(type_obj, load_ptr(member, 0), offset)
        member = ptr_add(member, 40)
    return 0


def _accepts_subtypes(base) -> int:
    """Py_TPFLAGS_BASETYPE. The runtime's own type objects do not carry it."""
    index: int = _static_type_index(base)
    if index < 0:
        return 1 if (load_i64(base, 176) & 0x400) != 0 else 0
    tag: int = _static_type_class_tag(index)
    if tag == PY_TYPE_BOOL or tag == -2 or tag == PY_TYPE_MEMORYVIEW or tag == PY_TYPE_NONE:
        return 0
    return 0 if tag == PY_TYPE_NOTIMPLEMENTED or tag == PY_TYPE_ELLIPSIS or tag == PY_TYPE_FUNC else 1


def _build_bases(type_obj, table, bases) -> int:
    """The bases: an argument outranks Py_tp_bases, and that Py_tp_base."""
    if ptr_is_null(bases):
        bases = load_ptr(table, 16 + 49 * 8)  # Py_tp_bases
    if not ptr_is_null(bases) and _spec_bases_base(type_obj, bases) != 0:
        return -1
    if ptr_is_null(load_ptr(type_obj, 264)):
        store_ptr(type_obj, 264, global_addr("PyBaseObject_Type"))
    several = load_ptr(type_obj, 344)
    count: int = 1
    if not ptr_is_null(several):
        count = PyTuple_Size(several)
    index: int = 0
    while index < count:
        base = load_ptr(type_obj, 264)
        if not ptr_is_null(several):
            base = PyTuple_GetItem(several, index)
        index += 1
        if _is_type_object(base) == 0 and (load_i64(base, 176) & 0x1000) == 0 and PyType_Ready(base) < 0:
            return -1
        if _accepts_subtypes(base) == 0:
            return _build_error(3, cstr("type '"), load_ptr(base, 32), cstr("' is not an acceptable base type"))
        if (load_i64(type_obj, 176) & 0x100) != 0:  # Py_TPFLAGS_IMMUTABLETYPE
            if pcc_capi_type_frozen_base(type_obj, base) != 0:
                return -1
    return 0


@c_abi_typed_export("pcc_capi_type_build", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_type_build(table, bases, metaclass) -> c_ptr:
    """A heap type from the table that pcc_capi_slots_gather filled: the type
    slots, and of the slots with numbers from 95 on the name, the size, the
    extra size, the item size and the flags. The type keeps copies of the
    name, the doc string and the members, as in CPython."""
    type_obj = calloc_c(1, 912)  # sizeof(PyHeapTypeObject)
    if ptr_is_null(type_obj):
        PyErr_NoMemory()
        return null()
    store_i64(type_obj, 0, 1)  # refcount
    store_i32(type_obj, 8, PY_TYPE_NONE)
    # The constructor owns the HEAPTYPE bit.
    store_i64(type_obj, 176, load_i64(table, 16 + 99 * 8) | 0x200)
    name = _duplicate(load_ptr(table, 8))
    store_ptr(type_obj, 896, name)  # _ht_tpname
    store_ptr(type_obj, 32, name)  # tp_name
    if ptr_is_null(name) or _build_type(type_obj, table, bases, metaclass) != 0:
        _discard_spec_type(type_obj)
        return null()
    if _set_module(type_obj) != 0:
        return null()  # The runtime knows the type for good.
    return type_obj


def _set_module(type_obj) -> int:
    """``__module__`` from the name, or the warning for one without a module;
    0 unless there is an error."""
    name = load_ptr(type_obj, 32)
    length: int = -1
    index: int = 0
    while load_i8(name, index) != 0:
        if load_i8(name, index) == 46:  # '.'
            length = index
        index += 1
    if length >= 0:
        key = py_str_new(cstr("__module__"), 10)
        module = py_str_new(name, length)
        if not ptr_is_null(key) and not ptr_is_null(module):
            if py_dict_contains(load_ptr(type_obj, 272), key) == 0:
                py_dict_set(load_ptr(type_obj, 272), key, module)
        if not ptr_is_null(key):
            py_decref(key)
        if not ptr_is_null(module):
            py_decref(module)
        return 0 if py_err_occurred() == 0 else -1
    message = stack_alloc(1024)
    parts = stack_alloc(24)
    store_ptr(parts, 0, cstr("builtin type "))
    store_ptr(parts, 8, name)
    store_ptr(parts, 16, cstr(" has no __module__ attribute"))
    pcc_capi_join_parts(message, parts, 3)
    return PyErr_WarnEx(global_load_ptr("PyExc_DeprecationWarning"), message, 1)


def _duplicate(text) -> c_ptr:
    size: int = strlen(text) + 1
    copy = calloc_c(1, size)
    if ptr_is_null(copy):
        PyErr_NoMemory()
    else:
        memcpy(copy, text, size)
    return copy


def _build_type(type_obj, table, bases, metaclass) -> int:
    slot: int = 5
    while slot < 92:
        value = load_ptr(table, 16 + slot * 8)
        if ptr_is_null(value) or slot == 49 or slot == 72 or slot >= 83 and slot <= 87:
            pass  # Nothing given, or read below: the bases, the members and the token.
        elif slot == 56:  # Py_tp_doc
            value = _duplicate(value)
            if ptr_is_null(value):
                return -1
            store_ptr(type_obj, 184, value)
        elif slot >= 88:  # The newer numbers of Py_bf_getbuffer (1) to Py_mp_length (4).
            store_ptr(_spec_slot_place(type_obj, slot - 87), 0, value)
        else:
            store_ptr(_spec_slot_place(type_obj, slot), 0, value)
        slot += 1
    store_ptr(type_obj, 880, load_ptr(table, 16 + 83 * 8))  # Py_tp_token
    if _build_bases(type_obj, table, bases) != 0:
        return -1
    base = load_ptr(type_obj, 264)
    items: int = load_i64(table, 16 + 98 * 8)
    size: int = load_i64(table, 16 + 96 * 8)
    added: int = load_i64(table, 16 + 97 * 8)
    extra: int = (added + 15) & -16
    start: int = (_instance_size(base) + 15) & -16
    if extra != 0:
        if load_i64(base, 48) != 0 and ((load_i64(base, 176) | load_i64(type_obj, 176)) & 0x800000) == 0:
            _system_error(cstr("Cannot extend variable-size class without Py_TPFLAGS_ITEMS_AT_END."))
            return -1
        size = start + extra
    elif size == 0:
        size = _instance_size(base)
    elif size < _instance_size(base):
        return pcc_capi_type_size_error(load_ptr(type_obj, 32), size, load_ptr(base, 32), _instance_size(base))
    store_i64(type_obj, 40, size)  # tp_basicsize
    store_i64(type_obj, 48, items)  # tp_itemsize
    members = load_ptr(table, 16 + 72 * 8)
    if not ptr_is_null(members) and _build_members(type_obj, members, start, added) != 0:
        return -1
    if (load_i64(type_obj, 176) & 0x4000) != 0 and ptr_is_null(load_ptr(type_obj, 192)):
        return _build_error(64, cstr("type "), load_ptr(type_obj, 32),
                            cstr(" has the Py_TPFLAGS_HAVE_GC flag but has no traverse function"))
    winner = _spec_metaclass(metaclass, type_obj)
    if ptr_is_null(winner):
        return -1
    store_ptr(type_obj, 16, winner)  # ob_type
    return PyType_Ready(type_obj)


def _type_from_spec(spec, bases, metaclass) -> c_ptr:
    if ptr_is_null(spec) or ptr_is_null(load_ptr(spec, 0)):
        _type_error(cstr("invalid PyType_Spec"))
        return null()
    table = stack_alloc(1016)
    memset(table, 0, 1016)
    store_i64(table, 0, 1)
    store_ptr(table, 8, load_ptr(spec, 0))
    if pcc_capi_slots_gather(table, load_ptr(spec, 24), 1, 0) != 0:
        return null()
    size: int = load_i32(spec, 8)
    if size < 0:
        store_i64(table, 16 + 97 * 8, 0 - size)  # Py_tp_extra_basicsize
    else:
        store_i64(table, 16 + 96 * 8, size)
    store_i64(table, 16 + 98 * 8, load_i32(spec, 12))
    store_i64(table, 16 + 99 * 8, load_i32(spec, 16) & 0xFFFFFFFF)  # The flags are unsigned.
    if load_i8(table, 904 + 83) != 0 and ptr_is_null(load_ptr(table, 16 + 83 * 8)):
        store_ptr(table, 16 + 83 * 8, spec)  # Py_TP_USE_SPEC
    return pcc_capi_type_build(table, bases, metaclass)
