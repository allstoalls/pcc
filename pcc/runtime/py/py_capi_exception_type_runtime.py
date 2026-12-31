"""C types that derive from an exception class.

An instance starts with CPython's ``PyBaseExceptionObject``, which ``Python.h``
declares with two private fields: the instance's ``__dict__`` at 24 and one
native exception object at 32.  That object holds the state of the instance,
as it does for an instance of a pcc class (``py_exc_state``), so everything
that reads or records the state of an exception works on both.

The type objects that C code sees for the exception classes carry the size,
the slots and ``Py_TPFLAGS_BASE_EXC_SUBCLASS``.  A C type inherits them through
its MRO, and code generators such as Cython call them from its own slots.

Owned surface (stable C ABI names):

  pcc_capi_exception_type, pcc_capi_exception_state_slot,
  pcc_capi_exception_class_below, pcc_capi_exception_is_class,
  pcc_capi_exception_matches, pcc_capi_exception_allocator,
  pcc_capi_exception_new_did_init,
  pcc_capi_exception_type_ready,
  pcc_capi_exception_slots_ready
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_CLASS

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_i64_ptr2,
    call_ptr_ptr_i64,
    cstr,
    function_addr,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_i64,
    store_ptr,
)

py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
strlen = extern("strlen", (c_ptr,), c_int64)
pcc_class_own_member = extern("pcc_class_own_member", (c_ptr, c_ptr), c_int64)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_exc_init = extern("py_exc_init", (c_ptr, c_int64, c_ptr, c_ptr), c_int64)
py_exc_state = extern("py_exc_state", (c_ptr,), c_ptr)
py_exc_state_setattr = extern("py_exc_state_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_exc_member_family = extern("py_exc_member_family", (c_ptr,), c_int64)
py_exc_family_str = extern("py_exc_family_str", (c_ptr, c_int64), c_ptr)
py_exc_family_repr = extern("py_exc_family_repr", (c_ptr, c_int64), c_ptr)
py_exc_builtin_class_if_made = extern("py_exc_builtin_class_if_made", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_os_error_init = extern("py_os_error_init", (c_ptr, c_ptr), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
pcc_capi_class_type_owner = extern("pcc_capi_class_type_owner", (c_ptr,), c_ptr)
pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_capi_type_mro_at = extern("pcc_capi_type_mro_at", (c_ptr, c_int64), c_ptr)
pcc_capi_type_derives = extern("pcc_capi_type_derives", (c_ptr, c_ptr), c_int64)
pcc_capi_type_native_base_issubclass = extern(
    "pcc_capi_type_native_base_issubclass", (c_ptr, c_ptr), c_int64
)

_DICT = 24
_STATE = 32
_SIZE = 40  # sizeof(PyBaseExceptionObject)
_EXCEPTION_FLAG = 0x40000000  # Py_TPFLAGS_BASE_EXC_SUBCLASS


# --- which objects these are -------------------------------------------


def _is_exception_type(type_obj) -> int:
    if (load_i64(type_obj, 176) & _EXCEPTION_FLAG) == 0:
        return 0
    return 1 if load_i64(type_obj, 40) >= _SIZE else 0


@c_abi_typed_export("pcc_capi_exception_type", "ptr", ("ptr",))
def pcc_capi_exception_type(o) -> c_ptr:
    """BORROW the C type of ``o`` when its instances are exceptions; NULL for
    any other object, a native exception among them. It allocates nothing."""
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj) or _is_exception_type(type_obj) == 0:
        return null()
    return type_obj


@c_abi_typed_export("pcc_capi_exception_state_slot", "ptr", ("ptr",))
def pcc_capi_exception_state_slot(o) -> c_ptr:
    """The slot of the native state object of ``o``, or NULL."""
    if ptr_is_null(pcc_capi_exception_type(o)):
        return null()
    return ptr_add(o, _STATE)


@c_abi_typed_export("pcc_capi_exception_class_below", "ptr", ("ptr",))
def pcc_capi_exception_class_below(type_obj) -> c_ptr:
    """BORROW the first pcc exception class in the MRO of a C type."""
    index: int = 1
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            return null()
        if (load_i64(entry, 176) & _EXCEPTION_FLAG) != 0:
            owner = pcc_capi_class_type_owner(entry)
            if not ptr_is_null(owner):
                return owner
        index += 1
    return null()


def _c_type(value) -> c_ptr:
    """``value`` when it is the type object of a C exception type, its type
    when it is an instance of one, else NULL."""
    if ptr_is_null(value) or is_tagged_int(value):
        return null()
    type_obj = pcc_capi_exception_type(value)
    if not ptr_is_null(type_obj):
        return type_obj
    if load_i32(value, 8) == PY_TYPE_CLASS or pcc_capi_is_type_object_value(value) == 0:
        return null()
    if not ptr_is_null(pcc_capi_class_type_owner(value)):
        return null()
    return value if _is_exception_type(value) != 0 else null()


@c_abi_typed_export("pcc_capi_exception_is_class", "i64", ("ptr",))
def pcc_capi_exception_is_class(value) -> int:
    """Whether ``value`` is a C type whose instances are exceptions."""
    type_obj = _c_type(value)
    if ptr_is_null(type_obj):
        return 0
    return 1 if ptr_eq(type_obj, value) else 0


@c_abi_typed_export("pcc_capi_exception_matches", "i64", ("ptr", "ptr"))
def pcc_capi_exception_matches(given, kind) -> int:
    """py_exc_matches where a C type takes part: ``given`` and ``kind`` are
    exception classes, C types or instances, which stand for their type."""
    mine = _c_type(given)
    if ptr_is_null(mine):
        return 0  # No pcc class derives from a C type.
    theirs = _c_type(kind)
    if not ptr_is_null(theirs):
        return 1 if pcc_capi_type_derives(mine, theirs) != 0 else 0
    if ptr_is_null(kind) or is_tagged_int(kind):
        return 0
    cls = kind
    if load_i32(kind, 8) != PY_TYPE_CLASS:
        if pcc_capi_is_type_object_value(kind) == 0:
            return 0
        cls = pcc_capi_class_type_owner(kind)
        if ptr_is_null(cls):
            return 0
    return 1 if pcc_capi_type_native_base_issubclass(mine, cls) > 0 else 0


# --- the slots ---------------------------------------------------------


def _allocated(type_obj) -> c_ptr:
    alloc = load_ptr(type_obj, 312)  # tp_alloc
    if ptr_is_null(alloc):
        alloc = global_addr("PyType_GenericAlloc")
    return call_ptr_ptr_i64(alloc, type_obj, 0)


def _overrides(type_obj, name) -> int:
    """Whether a type of the MRO ahead of the builtin exception classes
    defines ``name``."""
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key):
        return 0
    found: int = 0
    index: int = 0
    while index < 512 and found == 0:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            index = 512
        else:
            owner = pcc_capi_class_type_owner(entry)
            if ptr_is_null(owner):
                attributes = load_ptr(entry, 272)  # tp_dict
                if not ptr_is_null(attributes):
                    found = py_dict_contains(attributes, key)
            elif (load_i32(owner, 12) & 1) != 0:  # PY_FLAG_IMMORTAL
                index = 512
            else:
                found = pcc_class_own_member(owner, name)
        index += 1
    py_decref(key)
    return found


def _leaves_fields_to_init(type_obj) -> int:
    """OSError.__new__ sets the fields itself unless the type has an __init__
    and no __new__ of its own."""
    if _overrides(type_obj, cstr("__init__")) == 0:
        return 0
    return 1 - _overrides(type_obj, cstr("__new__"))


@c_abi_typed_export("pcc_capi_exception_allocator", "ptr", ("ptr",))
def pcc_capi_exception_allocator(type_obj) -> c_ptr:
    """The type object of the exception class whose ``__new__`` makes the
    instances of ``type_obj``. NULL when it derives from none."""
    below = pcc_capi_exception_class_below(type_obj)
    if ptr_is_null(below):
        return null()
    return pcc_capi_class_to_type(below)


@c_abi_typed_export("pcc_capi_exception_new_did_init", "i64", ("ptr",))
def pcc_capi_exception_new_did_init(o) -> int:
    """Whether OSError.__new__ has set the fields of ``o``, an instance of a C
    type, so that OSError.__init__ does nothing."""
    type_obj = pcc_capi_exception_type(o)
    if ptr_is_null(type_obj):
        return 0
    return 1 - _leaves_fields_to_init(type_obj)


@c_abi_typed_export("pcc_capi_exception_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_exception_new(type_obj, args, kwds) -> c_ptr:
    """BaseException.__new__: an instance whose ``args`` are the arguments."""
    owner = pcc_capi_class_type_owner(type_obj)
    if not ptr_is_null(owner):
        if ptr_is_null(kwds):
            kwds = global_load_ptr("py_None")
        return py_obj_call(owner, args, kwds)
    obj = _allocated(type_obj)
    if ptr_is_null(obj):
        return null()
    os_error: int = 1 if py_exc_member_family(obj) == 14 else 0
    # OSError leaves its fields to __init__, args among them.
    without: int = 1 if os_error != 0 and _leaves_fields_to_init(type_obj) != 0 else 0
    if ptr_is_null(args):
        without = 1
    given = args
    if without != 0:
        given = py_tuple_new(0)
    status: int = -1
    if not ptr_is_null(given):
        status = py_exc_state_setattr(obj, cstr("args"), given)
        if status == 0 and os_error != 0 and _leaves_fields_to_init(type_obj) == 0:
            status = py_os_error_init(py_exc_state(obj), given)
    if without != 0 and not ptr_is_null(given):
        py_decref(given)
    if status != 0:
        py_decref(obj)
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(3, cstr("the C type has no room for an exception")))
        return null()
    return obj


@c_abi_typed_export("pcc_capi_exception_init", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_exception_init(o, args, kwds) -> int:
    family: int = py_exc_member_family(o)
    given = args
    if ptr_is_null(args):
        given = py_tuple_new(0)
        if ptr_is_null(given):
            return -1
    status: int = py_exc_init(o, family, given, kwds)
    if ptr_is_null(args):
        py_decref(given)
    if status == 0:
        return 0
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(3, cstr("BaseException.__init__ requires an exception")))
    return -1


def _is_kind(o, tag: int) -> int:
    cls = py_exc_builtin_class_if_made(tag)
    if ptr_is_null(cls):
        return 0
    return py_exc_matches(o, cls)


@c_abi_typed_export("pcc_capi_exception_str", "ptr", ("ptr",))
def pcc_capi_exception_str(o) -> c_ptr:
    family: int = py_exc_member_family(o)
    if family != 14 and family != 20 and family != 49 and family < 58:
        family = 4 if _is_kind(o, 4) != 0 else 0  # KeyError shows the repr of its key
    return py_exc_family_str(o, family)


@c_abi_typed_export("pcc_capi_exception_repr", "ptr", ("ptr",))
def pcc_capi_exception_repr(o) -> c_ptr:
    return py_exc_family_repr(o, 20 if py_exc_member_family(o) == 20 else 0)


@c_abi_typed_export("pcc_capi_exception_dealloc", "void", ("ptr",))
def pcc_capi_exception_dealloc(o) -> None:
    """tp_dealloc: the runtime frees the body itself."""
    pcc_capi_exception_clear(o)


@c_abi_typed_export("pcc_capi_exception_clear", "i32", ("ptr",))
def pcc_capi_exception_clear(o) -> int:
    if not ptr_is_null(pcc_capi_exception_type(o)):
        pcc_gc_store_ptr(o, ptr_add(o, _DICT), null())
        pcc_gc_store_ptr(o, ptr_add(o, _STATE), null())
    return 0


def _visited(o, offset: int, visit, arg) -> int:
    held = pcc_gc_load_ptr(o, ptr_add(o, offset))
    if ptr_is_null(held):
        return 0
    status: int = call_i64_ptr2(visit, held, arg) & 0xFFFFFFFF
    if status >= 0x80000000:
        status = status - 0x100000000
    return status


@c_abi_typed_export("pcc_capi_exception_traverse", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_exception_traverse(o, visit, arg) -> int:
    if ptr_is_null(visit) or ptr_is_null(pcc_capi_exception_type(o)):
        return 0
    status: int = _visited(o, _DICT, visit, arg)
    if status == 0:
        status = _visited(o, _STATE, visit, arg)
    return status


# --- the type objects of the pcc classes -------------------------------


@c_abi_typed_export("pcc_capi_exception_type_ready", "void", ("ptr",))
def pcc_capi_exception_type_ready(type_obj) -> None:
    """What the type object of a pcc exception class has for good."""
    store_i64(type_obj, 176, load_i64(type_obj, 176) | _EXCEPTION_FLAG)
    store_i64(type_obj, 40, _SIZE)  # tp_basicsize
    store_i64(type_obj, 296, _DICT)  # tp_dictoffset
    store_ptr(type_obj, 56, function_addr("pcc_capi_exception_dealloc"))
    store_ptr(type_obj, 192, function_addr("pcc_capi_exception_traverse"))
    store_ptr(type_obj, 200, function_addr("pcc_capi_exception_clear"))
    store_ptr(type_obj, 320, function_addr("pcc_capi_exception_new"))


def _replaces_object(type_obj, offset: int, value) -> None:
    current = load_ptr(type_obj, offset)
    if ptr_is_null(current) or ptr_eq(current, load_ptr(global_addr("PyBaseObject_Type"), offset)):
        store_ptr(type_obj, offset, value)


@c_abi_typed_export("pcc_capi_exception_slots_ready", "void", ("ptr",))
def pcc_capi_exception_slots_ready(type_obj) -> None:
    """The special methods no class of the program defines."""
    _replaces_object(type_obj, 96, function_addr("pcc_capi_exception_repr"))
    _replaces_object(type_obj, 144, function_addr("pcc_capi_exception_str"))
    _replaces_object(type_obj, 304, function_addr("pcc_capi_exception_init"))
