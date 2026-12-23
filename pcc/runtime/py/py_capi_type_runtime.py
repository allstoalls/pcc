"""pcc-Python owners for the no-libpython C-API type-token surface.

This module replaces the removed C file py_capi_shim.c type-bridge block: the builtin
Py*_Type recognition tokens (linker-visible data globals that C extensions
compare against and read tp_name/tp_flags from), the C-extension dynamic type
registry, the type objects made for pcc classes, pcc_capi_type /
pcc_capi_type_addr / pcc_capi_typecheck, the builtin tag mapping, the cext
tag management helpers, Py_SIZE-style size access, and the subtype walk.

Owned surface (stable C ABI names):

  data:  Py*_Type tokens, pcc_capi_cext_types[1024],
         pcc_capi_cext_type_count, pcc_capi_cext_type_modules[1024] (the
         first chunk of each registry; later chunks hang off
         pcc_capi_cext_type_chunks / pcc_capi_cext_type_module_chunks),
         pcc_capi_class_type_slabs[64] and pcc_capi_class_type_slab_count,
         plus the pcc_capi_type_addr slots
  funcs: pcc_capi_builtin_type_token, pcc_capi_is_type_object,
         pcc_capi_is_type_object_value, pcc_capi_is_cext_type_tag,
         pcc_capi_cext_tag_for, pcc_capi_cext_type_for_object,
         pcc_capi_type, pcc_capi_type_addr, pcc_capi_typecheck,
         pcc_capi_size, pcc_capi_set_size, PyType_IsSubtype,
         pcc_capi_type_object_issubclass, pcc_capi_class_to_type,
         pcc_capi_type_to_class, pcc_capi_type_has_class

The token struct mirrors fake_libc_include/Python.h ``_typeobject`` through
tp_vectorcall (52 x 8-byte words = 416 bytes).  Only ob_base {refcount=1,
type_tag=0, flags=0}, tp_name, tp_flags and tp_base are set; everything else
is zero.

Registry contract (shared with the retained C helpers that stay in
the removed py_capi_shim.c for later slices): pcc_capi_cext_types holds the registered
PyTypeObject* pointers, pcc_capi_cext_type_count the next free slot, and
pcc_capi_cext_type_modules the owning module per dynamic tag.  The C side
declares these extern and keeps writing through them.

PyType_Ready / PyType_Modified / PyType_GenericAlloc / PyType_FromSpec /
PyType_GetSlot / PyType_GetFlags and the cext object helpers stay C-side for
now; they call the exported pcc-Python helpers below via extern.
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
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
)

from pcc.extern import c_abi_typed_export, c_double, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i32,
    atomic_cas_i64,
    call_ptr_ptr_i64,
    atomic_clear,
    atomic_load_i32,
    atomic_load_i64,
    atomic_test_and_set,
    call_i64_ptr2,
    call_i64_ptr3,
    cstr,
    define_global_cstr,
    define_global_i32,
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
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
)

py_tuple_check = extern("py_tuple_check", (c_ptr,), c_int64)
py_list_check = extern("py_list_check", (c_ptr,), c_int64)
py_dict_check = extern("py_dict_check", (c_ptr,), c_int64)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
PyLong_Check = extern("PyLong_Check", (c_ptr,), c_int32)
PyFloat_Check = extern("PyFloat_Check", (c_ptr,), c_int32)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int64)
py_set_is_frozen = extern("py_set_is_frozen", (c_ptr,), c_int64)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)
py_iter_adapter_type = extern("py_iter_adapter_type", (c_int64,), c_ptr)
py_iter_adapter_class_kind = extern("py_iter_adapter_class_kind", (c_ptr,), c_int64)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_subs_object_root = extern("py_subs_object_root", (), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)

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

define_global_null_ptr_array("pcc_capi_cext_types", 1024)
define_global_null_ptr_array("pcc_capi_cext_type_modules", 1024)
define_global_null_ptr_array("pcc_capi_cext_type_chunks", 256)
define_global_null_ptr_array("pcc_capi_cext_type_module_chunks", 256)
define_global_i32("pcc_capi_cext_type_count", 0)


@c_abi_typed_export("pcc_capi_cext_type_slot", "ptr", ("i64",))
def pcc_capi_cext_type_slot(index: int) -> c_ptr:
    """Address of the registry entry holding the type of dynamic tag
    PY_TYPE_CEXT_TAG_BASE + index, or NULL when no chunk holds it."""
    if index < 0 or index >= 262144:
        return null()
    if index < 1024:
        return ptr_add(global_addr("pcc_capi_cext_types"), index * 8)
    chunk = load_ptr(global_addr("pcc_capi_cext_type_chunks"), (index >> 10) * 8)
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
    chunk = load_ptr(global_addr("pcc_capi_cext_type_module_chunks"), (index >> 10) * 8)
    if ptr_is_null(chunk):
        return null()
    return ptr_add(chunk, (index & 1023) * 8)


@c_abi_typed_export("pcc_capi_cext_type_at", "ptr", ("i64",))
def pcc_capi_cext_type_at(index: int) -> c_ptr:
    """The registered type at index, or NULL past the registered count."""
    if index < 0 or index >= load_i32(global_addr("pcc_capi_cext_type_count"), 0):
        return null()
    slot = pcc_capi_cext_type_slot(index)
    if ptr_is_null(slot):
        return null()
    return load_ptr(slot, 0)


def _cext_registry_reserve(index: int) -> int:
    """Make the chunks that hold entry index; 0 on success."""
    if index < 1024:
        return 0
    if index >= 262144:
        return -1
    chunk_offset: int = (index >> 10) * 8
    types_chunk = load_ptr(global_addr("pcc_capi_cext_type_chunks"), chunk_offset)
    if ptr_is_null(types_chunk):
        types_chunk = calloc_c(1024, 8)
        if ptr_is_null(types_chunk):
            return -1
        store_ptr(global_addr("pcc_capi_cext_type_chunks"), chunk_offset, types_chunk)
    modules_chunk = load_ptr(global_addr("pcc_capi_cext_type_module_chunks"), chunk_offset)
    if ptr_is_null(modules_chunk):
        modules_chunk = calloc_c(1024, 8)
        if ptr_is_null(modules_chunk):
            return -1
        store_ptr(global_addr("pcc_capi_cext_type_module_chunks"), chunk_offset, modules_chunk)
    return 0


def _cext_tag_for_type(type_ptr) -> int:
    """Assign (or fetch the cached) dynamic pcc type_tag for a C-ext type.

    The tag is stashed in tp_version_tag (u32 at word 49); the registry maps
    it back.  Mirrors pcc_capi_cext_tag_for.
    """
    if ptr_is_null(type_ptr):
        return PY_TYPE_NONE  # PY_TYPE_NONE
    existing: int = load_i32(type_ptr, 392)  # tp_version_tag
    if existing != 0:
        return existing
    count: int = load_i32(global_addr("pcc_capi_cext_type_count"), 0)
    if _cext_registry_reserve(count) != 0:
        return 0
    tag: int = (PY_TYPE_CEXT_TAG_BASE) + count
    store_ptr(pcc_capi_cext_type_slot(count), 0, type_ptr)
    store_i32(global_addr("pcc_capi_cext_type_count"), 0, count + 1)
    store_i32(type_ptr, 392, tag)
    # The registry keeps this pointer for the life of the process and tags
    # are never reused, so the type must never be freed.  Instances do not
    # hold a reference to their type here (pcc frees an extension object's
    # body itself), so C code that drops its last reference to a heap type
    # while instances live, as CPython allows, would free it under them.
    # PY_FLAG_IMMORTAL is 1 in the header flags word.
    store_i32(type_ptr, 12, load_i32(type_ptr, 12) | 1)
    return tag


@c_abi_typed_export("pcc_capi_cext_tag_for", "i32", ("ptr",))
def pcc_capi_cext_tag_for(type_ptr) -> int:
    return _cext_tag_for_type(type_ptr)


@c_abi_typed_export("pcc_capi_is_cext_type_tag", "i64", ("i64",))
def pcc_capi_is_cext_type_tag(type_tag: int) -> int:
    count: int = load_i32(global_addr("pcc_capi_cext_type_count"), 0)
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
define_global_cstr("pcc_capi_type_name_dictproxy", "mappingproxy")
define_global_cstr("pcc_capi_type_name_memoryview", "memoryview")
define_global_cstr("pcc_capi_type_name_none", "NoneType")
define_global_cstr("pcc_capi_type_name_notimplemented", "NotImplementedType")
define_global_cstr("pcc_capi_type_name_ellipsis", "ellipsis")

# --- Builtin type tokens ---------------------------------------------
# Each token is the fake_libc _typeobject layout (52 x 8-byte words):
# ob_base {refcount=1, type_tag=0, flags=0}, tp_name at word 4,
# tp_flags at word 22 and tp_base at word 33, everything else zero.
# tp_flags is READY (0x1000) plus the Py_TPFLAGS_*_SUBCLASS bit CPython
# gives the type (int and bool 1 << 24, list 1 << 25, tuple 1 << 26,
# bytes 1 << 27, str 1 << 28, dict 1 << 29, type 1 << 31). As in CPython,
# every type but object derives from object; bool derives from int.

# object comes first: the other types name it as their tp_base, and a struct
# word may only name a global already defined.
define_global_struct_words(
    "PyBaseObject_Type",
    1, 0, 0, 0, "pcc_capi_type_name_object",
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
    1, 0, 0, 0, "pcc_capi_type_name_type",
    912, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x80001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyTuple_Type",
    1, 0, 0, 0, "pcc_capi_type_name_tuple",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x4001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyList_Type",
    1, 0, 0, 0, "pcc_capi_type_name_list",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x2001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyDict_Type",
    1, 0, 0, 0, "pcc_capi_type_name_dict",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x20001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyUnicode_Type",
    1, 0, 0, 0, "pcc_capi_type_name_str",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x10001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyLong_Type",
    1, 0, 0, 0, "pcc_capi_type_name_long",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyFloat_Type",
    1, 0, 0, 0, "pcc_capi_type_name_float",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
# bool derives from int: tp_base (offset 264) is PyLong_Type, so
# PyObject_TypeCheck(True, &PyLong_Type) and PyType_IsSubtype hold.
define_global_struct_words(
    "PyBool_Type",
    1, 0, 0, 0, "pcc_capi_type_name_bool",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyLong_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyBytes_Type",
    1, 0, 0, 0, "pcc_capi_type_name_bytes",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x8001000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyByteArray_Type",
    1, 0, 0, 0, "pcc_capi_type_name_bytearray",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PySet_Type",
    1, 0, 0, 0, "pcc_capi_type_name_set",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyFrozenSet_Type",
    1, 0, 0, 0, "pcc_capi_type_name_frozenset",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PySlice_Type",
    1, 0, 0, 0, "pcc_capi_type_name_slice",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyRange_Type",
    1, 0, 0, 0, "pcc_capi_type_name_range",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyComplex_Type",
    1, 0, 0, 0, "pcc_capi_type_name_complex",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyModule_Type",
    1, 0, 0, 0, "pcc_capi_type_name_module",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyFunction_Type",
    1, 0, 0, 0, "pcc_capi_type_name_function",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyCFunction_Type",
    1, 0, 0, 0, "pcc_capi_type_name_cfunction",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyMemberDescr_Type",
    1, 0, 0, 0, "pcc_capi_type_name_member_descr",
    56, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyGetSetDescr_Type",
    1, 0, 0, 0, "pcc_capi_type_name_getset_descr",
    56, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyMethodDescr_Type",
    1, 0, 0, 0, "pcc_capi_type_name_method_descr",
    56, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyWrapperDescr_Type",
    1, 0, 0, 0, "pcc_capi_type_name_wrapper_descr",
    56, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyDictProxy_Type",
    1, 0, 0, 0, "pcc_capi_type_name_dictproxy",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyMemoryView_Type",
    1, 0, 0, 0, "pcc_capi_type_name_memoryview",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
# The singletons' types, under CPython's exported names: Py_TYPE(Py_None)
# is &_PyNone_Type, Py_TYPE(Py_NotImplemented) &_PyNotImplemented_Type and
# Py_TYPE(Py_Ellipsis) &PyEllipsis_Type.
define_global_struct_words(
    "_PyNone_Type",
    1, 0, 0, 0, "pcc_capi_type_name_none",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "_PyNotImplemented_Type",
    1, 0, 0, 0, "pcc_capi_type_name_notimplemented",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x1000,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_struct_words(
    "PyEllipsis_Type",
    1, 0, 0, 0, "pcc_capi_type_name_ellipsis",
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
    return -1


def _is_type_object(o) -> int:
    if ptr_is_null(o) or is_tagged_int(o):
        return 0
    if _static_type_index(o) >= 0:
        return 1
    if _class_type_tag(o) >= 0:
        return 1
    # A registered type keeps its dynamic tag in tp_version_tag; static
    # types and None carry tag 0 at offset 8 like a type does.
    count: int = load_i32(global_addr("pcc_capi_cext_type_count"), 0)
    i: int = 0
    while i < count:
        if ptr_eq(o, pcc_capi_cext_type_at(i)):
            return 1
        i += 1
    return 0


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
    if ptr_eq(value, global_load_ptr("pcc_runtime_module_class_cache")):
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
    """The class tag whose type object o is, or -1. It compares addresses
    and reads slab memory only, never o itself, as _is_type_object must."""
    if ptr_is_null(o) or is_tagged_int(o):
        return -1
    address: int = ptr_to_int(o)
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
    if tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE:
        return global_addr("PyBaseObject_Type")
    slab = _class_type_slab(tag >> 10, 1)
    if ptr_is_null(slab):
        return null()
    made = ptr_add(slab, (tag & 1023) * 928)
    if atomic_load_i64(made, 912, "acquire") != 0:
        return made
    return _class_type_make(cls, made)


def _class_type_make(cls, made) -> c_ptr:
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
    # A dict subclass carries a class flag instead of dict among its bases.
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
    store_ptr(made, 920, cls)
    # Two threads may fill the block at once. They write the same words, and
    # the one that publishes it takes the reference to the class.
    if atomic_cas_i64(made, 912, 0, ptr_to_int(made), "acq_rel", "acquire") == 0:
        py_incref(cls)
    return made


@c_abi_typed_export("pcc_capi_class_to_type", "ptr", ("ptr",))
def pcc_capi_class_to_type(value) -> c_ptr:
    """The value C code receives for value: a class becomes its type
    object, as a class passed to C is in CPython; anything else is itself."""
    if ptr_is_null(value) or is_tagged_int(value):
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
        cls = global_load_ptr("pcc_runtime_module_class_cache")
    elif builtin_tag == _RANGE_CLASS_TAG:
        return py_iter_adapter_type(_RANGE_CLASS_KIND)
    else:
        return py_builtin_type_for_tag(builtin_tag)
    if not ptr_is_null(cls):
        py_incref(cls)
    return cls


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
        if ptr_is_null(global_load_ptr("pcc_runtime_module_class_cache")):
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
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_NOTIMPLEMENTED:
        return global_addr("_PyNotImplemented_Type")
    if tag == PY_TYPE_ELLIPSIS:
        return global_addr("PyEllipsis_Type")
    count: int = load_i32(global_addr("pcc_capi_cext_type_count"), 0)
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
    tag: int = load_i32(o, 8)
    count: int = load_i32(global_addr("pcc_capi_cext_type_count"), 0)
    if tag >= (PY_TYPE_CEXT_TAG_BASE) and tag < (PY_TYPE_CEXT_TAG_BASE) + count:
        # A PyDescrObject keeps its declaring type at +16. Its own type is
        # a builtin token and has a stable Py_TYPE slot below.
        cls = pcc_capi_cext_type_at(tag - PY_TYPE_CEXT_TAG_BASE)
        if (not ptr_eq(cls, global_addr("PyMemberDescr_Type"))
                and not ptr_eq(cls, global_addr("PyGetSetDescr_Type"))
                and not ptr_eq(cls, global_addr("PyMethodDescr_Type"))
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
    if tag == PY_TYPE_STR:  # PY_TYPE_STR
        return py_str_len(o)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:  # BYTES / BYTEARRAY / MEMORYVIEW
        return py_bytes_len(o)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        # cext var objects store ob_size at header + ob_type (offset 24).
        return load_i64(o, 24)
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
    object a is, which holds every base, along tp_base for any other type."""
    if _class_type_tag(a) < 0:
        return _tp_base_is(a, b)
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
        if not ptr_is_null(entry) and _class_type_tag(entry) < 0 and _tp_base_is(entry, b) != 0:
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


@c_abi_typed_export("PyComplex_RealAsDouble", "f64", ("ptr",))
def PyComplex_RealAsDouble(obj) -> float:
    if _is_complex(obj) != 0:
        return load_f64(obj, 16)
    return PyFloat_AsDouble(obj)


@c_abi_typed_export("PyComplex_ImagAsDouble", "f64", ("ptr",))
def PyComplex_ImagAsDouble(obj) -> float:
    if _is_complex(obj) != 0:
        return load_f64(obj, 24)
    if not ptr_is_null(obj) and (
        is_tagged_int(obj)
        or load_i32(obj, 8) == PY_TYPE_INT  # PY_TYPE_INT
        or load_i32(obj, 8) == PY_TYPE_BOOL  # PY_TYPE_BOOL
        or load_i32(obj, 8) == PY_TYPE_FLOAT  # PY_TYPE_FLOAT
    ):
        return 0.0
    _type_error(cstr("expected complex-compatible object"))
    return -1.0


@c_abi_typed_export("PyComplex_Check", "i32", ("ptr",))
def PyComplex_Check(obj) -> int:
    return _is_complex(obj)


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
    if _is_complex(obj) != 0:
        return f64_pair_make(load_f64(obj, 16), load_f64(obj, 24))
    if not ptr_is_null(obj) and (
        is_tagged_int(obj)
        or load_i32(obj, 8) == PY_TYPE_INT  # PY_TYPE_INT
        or load_i32(obj, 8) == PY_TYPE_BOOL  # PY_TYPE_BOOL
        or load_i32(obj, 8) == PY_TYPE_FLOAT  # PY_TYPE_FLOAT
    ):
        return f64_pair_make(PyFloat_AsDouble(obj), 0.0)
    _type_error(cstr("expected complex-compatible object"))
    return f64_pair_make(-1.0, 0.0)


# --- PyMutex_* / PyGILState_* / PyOS_* -------------------------------
# There is no GIL. The GIL calls tell a stop of the world which threads may
# touch objects.  The integer and floating scanners are owned by the
# pcc-Python freestanding libc layer, so Linux acquires no host scanner.

pcc_strtod = extern("strtod", (c_ptr, c_ptr), c_double)
strtol_c = extern("strtol", (c_ptr, c_ptr, c_int32), c_int64)
strtoul_c = extern("strtoul", (c_ptr, c_ptr, c_int32), c_int64)


pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)


@c_abi_typed_export("PyMutex_Lock", "void", ("ptr",))
def PyMutex_Lock(m) -> None:
    # Python.h permits adjacent, zero-initialized one-byte locks. Never
    # widen the exchange to the containing word. On contention publish a
    # stable frame while sleeping and rejoin before touching the byte.
    while atomic_test_and_set(m, 0, "acquire") != 0:
        entered: int = pcc_thread_blocking_enter(frame_address())
        pcc_platform_sleep_ns(50000)
        pcc_thread_blocking_leave(entered)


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
        detached = 1
    store_i32(global_addr("pcc_tls_gilstate_depth"), 0, depth)
    return detached


@c_abi_typed_export("PyGILState_Release", "void", ("i64",))
def PyGILState_Release(state: int) -> None:
    """Put the thread back as the matching Ensure found it.

    The outermost release of a thread Ensure attached leaves the live set,
    as CPython deletes the thread state that Ensure created."""
    depth: int = load_i32(global_addr("pcc_tls_gilstate_depth"), 0)
    if depth <= 0:
        return
    store_i32(global_addr("pcc_tls_gilstate_depth"), 0, depth - 1)
    entry = global_load_ptr("pcc_tls_gilstate_interrupted")
    if not ptr_is_null(entry) and load_i64(entry, _INTERRUPTED_DEPTH) == depth:
        frame = load_ptr(entry, _INTERRUPTED_FRAME)
        global_store_ptr("pcc_tls_gilstate_interrupted", load_ptr(entry, 0))
        free_c(entry)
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


@c_abi_typed_export("PyOS_strtol", "i64", ("ptr", "ptr", "i32"))
def PyOS_strtol(text, endptr, base: int) -> int:
    return strtol_c(text, endptr, base)


@c_abi_typed_export("PyOS_strtoul", "i64", ("ptr", "ptr", "i32"))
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
    size: int = basic + nitems * itemsize
    obj = pcc_gc_alloc(size, tag, 0)
    if not ptr_is_null(obj):
        store_ptr(obj, 16, type_obj)  # ob_type slot
    return obj


@c_abi_typed_export("PyType_GenericNew", "ptr", ("ptr", "ptr", "ptr"))
def PyType_GenericNew(type_obj, args, kwds) -> c_ptr:
    if not ptr_is_null(type_obj):
        alloc = load_ptr(type_obj, 312)
        if not ptr_is_null(alloc):
            return call_ptr_ptr_i64(alloc, type_obj, 0)
    return PyType_GenericAlloc(type_obj, 0)


@c_abi_typed_export("PyType_Ready", "i32", ("ptr",))
def PyType_Ready(type_obj) -> int:
    if ptr_is_null(type_obj):
        return -1
    flags: int = load_i64(type_obj, 176)  # tp_flags
    if (flags & (0x1000)) != 0:  # Py_TPFLAGS_READY
        return 0
    size_base = load_ptr(type_obj, 264)  # tp_base
    if not ptr_is_null(size_base):
        # CPython's inherit_special: a zero size means the base's layout.
        if load_i64(type_obj, 40) == 0:  # tp_basicsize
            store_i64(type_obj, 40, load_i64(size_base, 40))
        if load_i64(type_obj, 48) == 0:  # tp_itemsize
            store_i64(type_obj, 48, load_i64(size_base, 48))
    _inherit_metatype_slots(type_obj)
    _inherit_lifecycle_slot(type_obj, 384)  # tp_del
    _inherit_lifecycle_slot(type_obj, 400)  # tp_finalize
    # Static types also call Py_TYPE(self)->tp_free from tp_dealloc.
    # Preserve an explicit callback and inherit one before publishing READY.
    _inherit_lifecycle_slot(type_obj, 328)  # tp_free
    if ptr_is_null(load_ptr(type_obj, 328)):
        store_ptr(type_obj, 328, function_addr("pcc_capi_type_default_free"))
    tp_alloc: c_ptr = load_ptr(type_obj, 312)
    if ptr_is_null(tp_alloc):
        base = load_ptr(type_obj, 264)  # tp_base
        if not ptr_is_null(base):
            base_alloc = load_ptr(base, 312)
            if not ptr_is_null(base_alloc):
                store_ptr(type_obj, 312, base_alloc)
            else:
                store_ptr(type_obj, 312, function_addr("PyType_GenericAlloc"))
        else:
            store_ptr(type_obj, 312, function_addr("PyType_GenericAlloc"))
    _cext_tag_for_type(type_obj)
    store_i64(type_obj, 176, flags | (0x1000))  # Py_TPFLAGS_READY
    return 0


@c_abi_typed_export("PyType_Modified", "void", ("ptr",))
def PyType_Modified(type_obj) -> None:
    return


@c_abi_typed_export("PyType_GetFlags", "i64", ("ptr",))
def PyType_GetFlags(type_obj) -> int:
    if ptr_is_null(type_obj):
        return 0
    return load_i64(type_obj, 176)  # tp_flags


@c_abi_typed_export("PyType_GetSlot", "ptr", ("ptr", "i32"))
def PyType_GetSlot(type_obj, slot: int) -> c_ptr:
    if ptr_is_null(type_obj):
        return null()
    if slot == 47:  # Py_tp_alloc
        return load_ptr(type_obj, 312)
    if slot == 48:  # Py_tp_base
        return load_ptr(type_obj, 264)
    if slot == 50:  # Py_tp_call
        return load_ptr(type_obj, 136)
    if slot == 51:  # Py_tp_clear
        return load_ptr(type_obj, 200)
    if slot == 52:  # Py_tp_dealloc
        return load_ptr(type_obj, 56)
    if slot == 53:  # Py_tp_del
        return load_ptr(type_obj, 384)
    if slot == 54:  # Py_tp_descr_get
        return load_ptr(type_obj, 280)
    if slot == 55:  # Py_tp_descr_set
        return load_ptr(type_obj, 288)
    if slot == 56:  # Py_tp_doc
        return load_ptr(type_obj, 184)
    if slot == 59:  # Py_tp_hash
        return load_ptr(type_obj, 128)
    if slot == 60:  # Py_tp_init
        return load_ptr(type_obj, 304)
    if slot == 62:  # Py_tp_iter
        return load_ptr(type_obj, 224)
    if slot == 63:  # Py_tp_iternext
        return load_ptr(type_obj, 232)
    if slot == 64:  # Py_tp_methods
        return load_ptr(type_obj, 240)
    if slot == 65:  # Py_tp_new
        return load_ptr(type_obj, 320)
    if slot == 66:  # Py_tp_repr
        return load_ptr(type_obj, 96)
    if slot == 67:  # Py_tp_richcompare
        return load_ptr(type_obj, 208)
    if slot == 70:  # Py_tp_str
        return load_ptr(type_obj, 144)
    if slot == 71:  # Py_tp_traverse
        return load_ptr(type_obj, 192)
    if slot == 72:  # Py_tp_members
        return load_ptr(type_obj, 248)
    if slot == 73:  # Py_tp_getset
        return load_ptr(type_obj, 256)
    if slot == 58:  # Py_tp_getattro
        return load_ptr(type_obj, 152)
    if slot == 69:  # Py_tp_setattro
        return load_ptr(type_obj, 160)
    if slot == 74:  # Py_tp_free
        return load_ptr(type_obj, 328)
    if slot == 80:  # Py_tp_finalize
        return load_ptr(type_obj, 400)
    if (77 <= slot and slot <= 79) or slot == 81:
        methods = load_ptr(type_obj, 88)  # tp_as_async
        if ptr_is_null(methods):
            return null()
        if slot == 81:  # Py_am_send
            return load_ptr(methods, 24)
        return load_ptr(methods, (slot - 77) * 8)
    if slot == 1 or slot == 2:
        buffer = load_ptr(type_obj, 168)  # tp_as_buffer
        if ptr_is_null(buffer):
            return null()
        return load_ptr(buffer, (slot - 1) * 8)
    if slot == 3 or slot == 4 or slot == 5:
        # Like CPython, a slot in a missing sub-table reads as NULL.
        mapping = load_ptr(type_obj, 120)  # tp_as_mapping
        if ptr_is_null(mapping):
            return null()
        if slot == 3:  # Py_mp_ass_subscript
            return load_ptr(mapping, 16)
        if slot == 4:  # Py_mp_length
            return load_ptr(mapping, 0)
        return load_ptr(mapping, 8)  # Py_mp_subscript
    if slot == 39 or slot == 41 or slot == 44 or slot == 45:
        sequence = load_ptr(type_obj, 112)  # tp_as_sequence
        if ptr_is_null(sequence):
            return null()
        if slot == 39:  # Py_sq_ass_item
            return load_ptr(sequence, 40)
        if slot == 41:  # Py_sq_contains
            return load_ptr(sequence, 56)
        if slot == 44:  # Py_sq_item
            return load_ptr(sequence, 24)
        return load_ptr(sequence, 0)  # Py_sq_length
    return null()


# PyHeapTypeObject (fake-libc layout, 912 bytes): ht_type@0 is the 416-byte
# PyTypeObject, as_async@416, as_mapping@736, as_sequence@760, as_buffer@840. A spec
# type carries its own method tables once the spec gives a slot from them.


def _spec_type_async(type_obj) -> c_ptr:
    table = ptr_add(type_obj, 416)
    store_ptr(type_obj, 88, table)  # tp_as_async
    return table


def _spec_type_buffer(type_obj) -> c_ptr:
    table = ptr_add(type_obj, 840)
    store_ptr(type_obj, 168, table)  # tp_as_buffer
    return table
def _spec_type_mapping(type_obj) -> c_ptr:
    table = ptr_add(type_obj, 736)
    store_ptr(type_obj, 120, table)  # tp_as_mapping
    return table


def _spec_type_sequence(type_obj) -> c_ptr:
    table = ptr_add(type_obj, 760)
    store_ptr(type_obj, 112, table)  # tp_as_sequence
    return table


@c_abi_typed_export("pcc_capi_type_default_free", "void", ("ptr",))
def pcc_capi_type_default_free(op) -> None:
    # During tp_dealloc the runtime still owns the body. PyObject_Free
    # leaves that object for the outer deallocator to retire once.
    PyObject_Free(op)


PyTuple_Size = extern("PyTuple_Size", (c_ptr,), c_int64)
PyTuple_GetItem = extern("PyTuple_GetItem", (c_ptr, c_int64), c_ptr)


def _spec_bases_base(type_obj, bases) -> int:
    """Set tp_base from a bases tuple or a single type, as CPython does.

    pcc types carry one tp_base and no MRO, so more than one base is
    refused rather than silently dropped.  type itself, or a metatype, is a
    base like any other: _type_from_spec then gives the new metatype type's
    slots.  Returns 0, or -1 with an exception set.
    """
    base = bases
    if not is_tagged_int(bases) and load_i32(bases, 8) == PY_TYPE_TUPLE:
        count: int = PyTuple_Size(bases)
        if count == 0:
            return 0
        if count > 1:
            _type_error(cstr("pcc: a C extension type cannot have more than one base"))
            return -1
        base = PyTuple_GetItem(bases, 0)
    if _is_type_object(base) == 0:
        _type_error(cstr("bases must be types"))
        return -1
    store_ptr(type_obj, 264, base)  # tp_base
    return 0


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
    store_ptr(token, 320, function_addr("pcc_capi_type_new"))


pcc_capi_type_getattro = extern("pcc_capi_type_getattro", (c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("pcc_capi_type_tp_getattro", "ptr", ("ptr", "ptr"))
def pcc_capi_type_tp_getattro(type_obj, name) -> c_ptr:
    """type's tp_getattro slot.  The lookup lives with the other type
    attribute code (py_capi_type_descriptor_runtime); function_addr only
    names a function of this module."""
    return pcc_capi_type_getattro(type_obj, name)


def _inherit_slot(type_obj, base, offset: int) -> None:
    if ptr_is_null(load_ptr(type_obj, offset)):
        store_ptr(type_obj, offset, load_ptr(base, offset))


def _inherit_metatype_slots(type_obj) -> None:
    base = load_ptr(type_obj, 264)  # tp_base
    if ptr_is_null(base) or _is_metatype(base) == 0:
        return
    pcc_capi_type_type_ready()
    _inherit_slot(type_obj, base, 56)  # tp_dealloc
    _inherit_slot(type_obj, base, 136)  # tp_call
    _inherit_slot(type_obj, base, 152)  # tp_getattro
    _inherit_slot(type_obj, base, 160)  # tp_setattro
    _inherit_slot(type_obj, base, 192)  # tp_traverse
    _inherit_slot(type_obj, base, 200)  # tp_clear
    _inherit_slot(type_obj, base, 304)  # tp_init
    _inherit_slot(type_obj, base, 320)  # tp_new


def _inherit_lifecycle_slot(type_obj, offset: int) -> None:
    """Find the first inherited callback even if the base is not ready."""
    if not ptr_is_null(load_ptr(type_obj, offset)):
        return
    base = load_ptr(type_obj, 264)  # tp_base
    guard: int = 0
    while not ptr_is_null(base) and guard < 64:
        finalize = load_ptr(base, offset)
        if not ptr_is_null(finalize):
            store_ptr(type_obj, offset, finalize)
            return
        base = load_ptr(base, 264)  # tp_base
        guard += 1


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

PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)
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
    if strcmp(name_text, cstr("__flags__")) == 0:
        flags: int = PyType_GetFlags(type_obj)
        if (flags & 0x200) == 0 or (flags & 0x100) != 0:
            _type_error(cstr("cannot set '__flags__' attribute of immutable type"))
        else:
            py_raise_owned(py_exc_new(6, cstr("readonly attribute")))
        return -1
    type_dict = _type_dict(type_obj)
    if ptr_is_null(type_dict):
        return -1
    if ptr_is_null(value):
        if PyDict_DelItem(type_dict, name) != 0:
            py_raise_owned(py_exc_new(6, PyUnicode_AsUTF8(name)))  # AttributeError
            return -1
        return 0
    return PyDict_SetItem(type_dict, name, value)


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
    status: int = _signed_i32(call_i64_ptr3(setattro, type_obj, name_obj, value))
    py_decref(name_obj)
    return status


def _cstr_length(text) -> int:
    i: int = 0
    while load_i8(text, i) != 0:
        i += 1
    return i


@c_abi_typed_export("pcc_capi_type_native_base_issubclass", "i64", ("ptr", "ptr"))
def pcc_capi_type_native_base_issubclass(type_obj, cls) -> int:
    """issubclass(C type, pcc class): a class type_new made with a pcc class
    among its bases is a subclass of that class and of its bases."""
    current = type_obj
    guard: int = 0
    while not ptr_is_null(current) and guard < 64:
        type_bases = load_ptr(current, 344)  # tp_bases
        if not ptr_is_null(type_bases):
            count: int = PyTuple_Size(type_bases)
            index: int = 0
            while index < count:
                base = PyTuple_GetItem(type_bases, index)
                if (
                    not ptr_is_null(base)
                    and not is_tagged_int(base)
                    and load_i32(base, 8) == PY_TYPE_CLASS
                ):
                    matched: int = py_obj_issubclass(base, cls)
                    if matched != 0:
                        return matched
                index += 1
        current = load_ptr(current, 264)  # tp_base
        guard += 1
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


def _type_new_solid_base(bases) -> c_ptr:
    """The one C type among bases whose layout instances take, or
    object's token when there is none.  NULL with TypeError when two C
    bases neither of which derives from the other, or a base that is not a
    class."""
    solid = null()
    count: int = PyTuple_Size(bases)
    index: int = 0
    while index < count:
        base = PyTuple_GetItem(bases, index)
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
    # inherit_special and inherit_slots for the slots pcc's dispatch reads
    # from an object's own type rather than walking tp_base.
    offset: int = 40  # tp_basicsize .. tp_as_buffer
    while offset < 176:
        store_i64(type_obj, offset, load_i64(solid, offset))
        offset += 8
    flags: int = load_i64(solid, 176) & ~(0x1000)  # not READY until Ready
    store_i64(type_obj, 176, flags | 0x200)  # Py_TPFLAGS_HEAPTYPE
    offset = 192  # tp_traverse .. tp_iternext
    while offset < 240:
        store_i64(type_obj, offset, load_i64(solid, offset))
        offset += 8
    store_ptr(type_obj, 264, solid)  # tp_base
    store_ptr(type_obj, 272, type_dict)  # tp_dict
    store_i64(type_obj, 296, load_i64(solid, 296))  # tp_dictoffset
    offset = 304  # tp_init, tp_alloc, tp_new, tp_free, tp_is_gc
    while offset < 344:
        store_i64(type_obj, offset, load_i64(solid, offset))
        offset += 8
    if ptr_is_null(load_ptr(type_obj, 320)):
        store_ptr(type_obj, 320, function_addr("PyType_GenericNew"))
    py_incref(bases)
    store_ptr(type_obj, 344, bases)  # tp_bases
    store_i64(type_obj, 400, load_i64(solid, 400))  # tp_finalize
    if PyType_Ready(type_obj) < 0:
        return null()
    return type_obj


PyTuple_New = extern("PyTuple_New", (c_int64,), c_ptr)
PyTuple_SetItem = extern("PyTuple_SetItem", (c_ptr, c_int64, c_ptr), c_int32)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)
PyObject_Call = extern("PyObject_Call", (c_ptr, c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("pcc_capi_type_from_namespace", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_type_from_namespace(name, bases, namespace) -> c_ptr:
    """CPython's ``type(name, bases, namespace)`` for a class statement that
    names a C extension type among its bases (py_class_finish_native_bases).

    The metaclass is the most derived ``type(base)`` of the C bases
    (_PyType_CalculateMetaclass). ``type`` itself builds the heap type here;
    another metaclass is called, and like upb's MessageMeta may return a
    class that is not an instance of it.
    """
    winner = global_addr("PyType_Type")
    count: int = PyTuple_Size(bases)
    index: int = 0
    while index < count:
        base = PyTuple_GetItem(bases, index)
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
    name_obj = PyUnicode_FromString(name)
    if ptr_is_null(name_obj):
        py_decref(args)
        return null()
    PyTuple_SetItem(args, 0, name_obj)
    py_incref(bases)
    PyTuple_SetItem(args, 1, bases)
    py_incref(namespace)
    PyTuple_SetItem(args, 2, namespace)
    if ptr_eq(winner, global_addr("PyType_Type")):
        result = pcc_capi_type_new(winner, args, null())
    else:
        result = PyObject_Call(winner, args, null())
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


def _spec_metaclass(requested, base):
    # The owned extension layout has at most one base. Select the most
    # derived compatible metaclass before publishing any type registry entry.
    default = global_addr("PyType_Type")
    winner = requested
    if ptr_is_null(winner):
        winner = default
    if not _is_type_object(winner) or not _is_metatype(winner):
        _type_error(cstr("metaclass must derive from type"))
        return null()
    if not ptr_is_null(base):
        inherited = load_ptr(base, 16)
        if not ptr_is_null(inherited) and not PyType_IsSubtype(winner, inherited):
            if not PyType_IsSubtype(inherited, winner):
                _type_error(cstr("metaclass conflict: the metaclass of a derived class must be a (non-strict) subclass of the metaclasses of all its bases"))
                return null()
            winner = inherited
    if not ptr_eq(winner, default):
        pcc_capi_type_type_ready()
        if not ptr_eq(load_ptr(winner, 320), load_ptr(default, 320)):
            _type_error(cstr("Metaclasses with custom tp_new are not supported."))
            return null()
        if load_i64(winner, 40) > 912:
            _type_error(cstr("pcc: metaclass instance exceeds the heap type layout"))
            return null()
    return winner


def _type_from_spec(spec, bases, metaclass) -> c_ptr:
    if ptr_is_null(spec) or ptr_is_null(load_ptr(spec, 0)):
        _type_error(cstr("invalid PyType_Spec"))
        return null()
    type_obj = calloc_c(1, 912)  # sizeof(PyHeapTypeObject)
    if ptr_is_null(type_obj):
        PyErr_NoMemory()
        return null()
    store_i64(type_obj, 0, 1)  # refcount
    store_i32(type_obj, 8, PY_TYPE_NONE)
    store_ptr(type_obj, 32, load_ptr(spec, 0))  # tp_name
    store_i64(type_obj, 40, load_i32(spec, 8))  # tp_basicsize
    store_i64(type_obj, 48, load_i32(spec, 12))  # tp_itemsize
    # PyType_Spec.flags is unsigned. The constructor owns the HEAPTYPE bit.
    store_i64(type_obj, 176, (load_i32(spec, 16) & 0xFFFFFFFF) | 0x200)
    slot_bases = null()
    slots = load_ptr(spec, 24)  # slots
    while not ptr_is_null(slots) and load_i32(slots, 0) != 0:
        slot_id: int = load_i32(slots, 0)
        pfunc = load_ptr(slots, 8)
        if slot_id == 47:
            store_ptr(type_obj, 312, pfunc)  # tp_alloc
        elif slot_id == 48:
            store_ptr(type_obj, 264, pfunc)  # tp_base
        elif slot_id == 49:
            slot_bases = pfunc  # Py_tp_bases, which outranks Py_tp_base
        elif slot_id == 50:
            store_ptr(type_obj, 136, pfunc)  # tp_call
        elif slot_id == 51:
            store_ptr(type_obj, 200, pfunc)  # tp_clear
        elif slot_id == 52:
            store_ptr(type_obj, 56, pfunc)  # tp_dealloc
        elif slot_id == 53:
            store_ptr(type_obj, 384, pfunc)  # tp_del
        elif slot_id == 54:
            store_ptr(type_obj, 280, pfunc)  # tp_descr_get
        elif slot_id == 55:
            store_ptr(type_obj, 288, pfunc)  # tp_descr_set
        elif slot_id == 56:
            store_ptr(type_obj, 184, pfunc)  # tp_doc
        elif slot_id == 59:
            store_ptr(type_obj, 128, pfunc)  # tp_hash
        elif slot_id == 60:
            store_ptr(type_obj, 304, pfunc)  # tp_init
        elif slot_id == 62:
            store_ptr(type_obj, 224, pfunc)  # tp_iter
        elif slot_id == 63:
            store_ptr(type_obj, 232, pfunc)  # tp_iternext
        elif slot_id == 64:
            store_ptr(type_obj, 240, pfunc)  # tp_methods
        elif slot_id == 65:
            store_ptr(type_obj, 320, pfunc)  # tp_new
        elif slot_id == 66:
            store_ptr(type_obj, 96, pfunc)  # tp_repr
        elif slot_id == 67:
            store_ptr(type_obj, 208, pfunc)  # tp_richcompare
        elif slot_id == 70:
            store_ptr(type_obj, 144, pfunc)  # tp_str
        elif slot_id == 71:
            store_ptr(type_obj, 192, pfunc)  # tp_traverse
        elif slot_id == 72:
            store_ptr(type_obj, 248, pfunc)  # tp_members
        elif slot_id == 73:
            store_ptr(type_obj, 256, pfunc)  # tp_getset
        elif slot_id == 58:
            store_ptr(type_obj, 152, pfunc)  # tp_getattro
        elif slot_id == 69:
            store_ptr(type_obj, 160, pfunc)  # tp_setattro
        elif slot_id == 74:
            store_ptr(type_obj, 328, pfunc)  # tp_free
        elif slot_id == 80:
            store_ptr(type_obj, 400, pfunc)  # tp_finalize
        elif 77 <= slot_id and slot_id <= 79:
            store_ptr(_spec_type_async(type_obj), (slot_id - 77) * 8, pfunc)
        elif slot_id == 81:
            store_ptr(_spec_type_async(type_obj), 24, pfunc)  # am_send
        elif slot_id == 1 or slot_id == 2:
            store_ptr(_spec_type_buffer(type_obj), (slot_id - 1) * 8, pfunc)
        elif slot_id == 3:
            store_ptr(_spec_type_mapping(type_obj), 16, pfunc)  # mp_ass_subscript
        elif slot_id == 4:
            store_ptr(_spec_type_mapping(type_obj), 0, pfunc)  # mp_length
        elif slot_id == 5:
            store_ptr(_spec_type_mapping(type_obj), 8, pfunc)  # mp_subscript
        elif slot_id == 39:
            store_ptr(_spec_type_sequence(type_obj), 40, pfunc)  # sq_ass_item
        elif slot_id == 41:
            store_ptr(_spec_type_sequence(type_obj), 56, pfunc)  # sq_contains
        elif slot_id == 44:
            store_ptr(_spec_type_sequence(type_obj), 24, pfunc)  # sq_item
        elif slot_id == 45:
            store_ptr(_spec_type_sequence(type_obj), 0, pfunc)  # sq_length
        slots = ptr_add(slots, 16)
    # As in CPython, a bases argument outranks Py_tp_bases and Py_tp_base.
    if ptr_is_null(bases) and not ptr_is_null(slot_bases):
        if is_tagged_int(slot_bases) or load_i32(slot_bases, 8) != PY_TYPE_TUPLE:
            py_raise_owned(py_exc_new(64, cstr("Py_tp_bases is not a tuple")))  # SystemError
            free_c(type_obj)
            return null()
        bases = slot_bases
    if not ptr_is_null(bases) and _spec_bases_base(type_obj, bases) != 0:
        free_c(type_obj)
        return null()
    parent = load_ptr(type_obj, 264)
    winner = _spec_metaclass(metaclass, parent)
    if ptr_is_null(winner):
        free_c(type_obj)
        return null()
    store_ptr(type_obj, 16, winner)  # ob_type
    if not ptr_is_null(parent):
        _inherit_slot(type_obj, parent, 280)  # tp_descr_get
        _inherit_slot(type_obj, parent, 288)  # tp_descr_set
        _inherit_slot(type_obj, parent, 312)  # tp_alloc
        parent_async = load_ptr(parent, 88)
        if not ptr_is_null(parent_async):
            methods = _spec_type_async(type_obj)
            _inherit_slot(methods, parent_async, 0)
            _inherit_slot(methods, parent_async, 8)
            _inherit_slot(methods, parent_async, 16)
            _inherit_slot(methods, parent_async, 24)
        parent_buffer = load_ptr(parent, 168)
        if not ptr_is_null(parent_buffer):
            table = _spec_type_buffer(type_obj)
            _inherit_slot(table, parent_buffer, 0)
            _inherit_slot(table, parent_buffer, 8)
    _inherit_metatype_slots(type_obj)
    if ptr_is_null(load_ptr(type_obj, 320)):  # tp_new
        store_ptr(type_obj, 320, function_addr("PyType_GenericNew"))
    if ptr_is_null(load_ptr(type_obj, 312)):  # tp_alloc
        store_ptr(type_obj, 312, function_addr("PyType_GenericAlloc"))
    if PyType_Ready(type_obj) < 0:
        free_c(type_obj)
        return null()
    return type_obj
