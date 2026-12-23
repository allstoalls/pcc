"""pcc-Python owners for the type-descriptor surface.

Replaces the pcc_capi_type_object_getattr + the method/getset/member/richcompare
descriptor constructors + their call entries + caches block of
the removed py_capi_shim.c.  Type-level attribute lookup returns descriptor objects
with a PyDescrObject prefix so extension documentation installers such as
numpy.add_docstring work.

Cache layout (fixed arrays): method descriptors store {method ptr, descriptor};
data descriptors (getset/member) store {definition ptr, descriptor};
richcompare stores {slot ptr, op, descriptor}.  All are pcc-Python globals.

Owned surface (stable C ABI names):

  pcc_capi_type_object_getattr, pcc_capi_descriptor_getattro,
  pcc_capi_descriptor_call, pcc_capi_descriptor_dealloc,
  pcc_capi_unbound_method_call_entry,
  pcc_capi_data_descriptor_call_entry, pcc_capi_richcompare_descriptor_call_entry

Public object type tags come from the generated ``py_abi_constants`` module.
Method flags and private exception codes remain owned by this descriptor bridge.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_CLASS, PY_TYPE_STR, PY_TYPE_TUPLE

from pcc.extern import c_abi_typed_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_ptr1,
    call_ptr2,
    call_ptr3,
    call_ptr_ptr_ptr_i32,
    cstr,
    define_global_i64_array,
    define_global_null_ptr_array,
    function_addr,
    global_addr,
    global_load_ptr,
    int_to_ptr,
    is_tagged_int,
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

py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
PyType_GenericAlloc = extern("PyType_GenericAlloc", (c_ptr, c_int64), c_ptr)
PyObject_GenericGetAttr = extern("PyObject_GenericGetAttr", (c_ptr, c_ptr), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_capi_is_type_object = extern("pcc_capi_is_type_object", (c_ptr,), c_int64)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
pcc_capi_type_type_ready = extern("pcc_capi_type_type_ready", (), c_void)
pcc_capi_method_func_new = extern("pcc_capi_method_func_new", (c_ptr, c_ptr), c_ptr)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)
PyLong_FromUnsignedLong = extern("PyLong_FromUnsignedLong", (c_int64,), c_ptr)
PyType_GetFlags = extern("PyType_GetFlags", (c_ptr,), c_int64)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
pcc_capi_type_to_class = extern("pcc_capi_type_to_class", (c_ptr,), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
malloc_c = extern("malloc", (c_int64,), c_ptr)
free_c = extern("free", (c_ptr,), c_void)

# caches: method {method, descriptor} x512, data {definition, descriptor} x512,
# richcompare {slot, op, descriptor} x256 — stored as flat word arrays + counts
define_global_null_ptr_array("pcc_capi_method_descriptors", 1024)
define_global_null_ptr_array("pcc_capi_getset_descriptors", 1024)
define_global_null_ptr_array("pcc_capi_member_descriptors", 1024)
define_global_null_ptr_array("pcc_capi_richcompare_descriptors", 768)

def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _runtime_error(message) -> None:
    py_raise_owned(py_exc_new(7, message))  # PY_EXC_RUNTIMEERROR (6 is AttributeError)


def _descriptor_require_result(result):
    if ptr_is_null(result):
        py_runtime_error_if_unset(
            cstr("pcc_capi_unbound_method_call_entry"),
            cstr("C extension method returned NULL without setting an exception"),
        )
    return result


def _cstr_eq(a, b) -> int:
    i: int = 0
    while True:
        ca: int = load_i8(a, i)
        cb: int = load_i8(b, i)
        if ca != cb:
            return 0
        if ca == 0:
            return 1
        i += 1


def _strrchr_dot(s) -> int:
    last: int = -1
    i: int = 0
    while True:
        c: int = load_i8(s, i)
        if c == 0:
            break
        if c == 46:  # '.'
            last = i
        i += 1
    return last


# --- call entries ----------------------------------------------------

@c_abi_typed_export("pcc_capi_descriptor_dealloc", "void", ("ptr",))
def pcc_capi_descriptor_dealloc(obj) -> None:
    # The native definition (+40) belongs to the extension, not Python.
    py_decref(load_ptr(obj, 16))
    py_decref(pcc_gc_load_ptr(obj, ptr_add(obj, 24)))
    py_decref(pcc_gc_load_ptr(obj, ptr_add(obj, 32)))
    py_decref(pcc_gc_load_ptr(obj, ptr_add(obj, 48)))


@c_abi_typed_export("pcc_capi_descriptor_getattro", "ptr", ("ptr", "ptr"))
def pcc_capi_descriptor_getattro(obj, key) -> c_ptr:
    name = PyUnicode_AsUTF8(key)
    if ptr_is_null(name):
        return null()
    if _cstr_eq(name, cstr("__name__")) != 0:
        result = pcc_gc_load_ptr(obj, ptr_add(obj, 24))
        py_incref(result)
        return result
    if _cstr_eq(name, cstr("__objclass__")) != 0:
        owner = load_ptr(obj, 16)
        py_incref(owner)
        return owner
    if _cstr_eq(name, cstr("__doc__")) != 0:
        # Read on demand. An extension may install the docstring after
        # retrieving this descriptor, through its public Py*Def pointer.
        definition = load_ptr(obj, 40)
        if not ptr_is_null(definition):
            doc_offset: int = 24  # PyMethodDef.ml_doc or PyGetSetDef.doc
            if ptr_eq(pcc_capi_cext_type_for_object(obj), global_addr("PyMemberDescr_Type")):
                doc_offset = 32  # PyMemberDef.doc follows offset and flags
            doc = load_ptr(definition, doc_offset)
            if not ptr_is_null(doc):
                return py_str_new(doc, _cstr_len(doc))
        none = global_load_ptr("py_None")
        py_incref(none)
        return none
    return PyObject_GenericGetAttr(obj, key)


@c_abi_typed_export("pcc_capi_descriptor_call", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_descriptor_call(obj, args, kwargs) -> c_ptr:
    captures = pcc_gc_load_ptr(obj, ptr_add(obj, 48))
    if ptr_eq(pcc_capi_cext_type_for_object(obj), global_addr("PyMethodDescr_Type")):
        return _call_method_descriptor(captures, args, kwargs)
    if not ptr_is_null(kwargs) and py_dict_len(kwargs) != 0:
        _type_error(cstr("wrapper descriptor takes no keyword arguments"))
        return null()
    return pcc_capi_richcompare_descriptor_call_entry(captures, args)


def _new_descriptor(kind, owner, name, definition, captures) -> c_ptr:
    """Allocate a PyDescrObject with a private capture slot after the C prefix.

    The existing descriptor cache retains the initial reference. The only
    managed fields are the name and the call metadata. C type tokens and
    definition tables have stable addresses for the life of the extension.
    """
    label = py_str_new(name, _cstr_len(name))
    if ptr_is_null(label):
        return null()
    if ptr_is_null(load_ptr(kind, 152)):
        store_ptr(kind, 56, function_addr("pcc_capi_descriptor_dealloc"))
        if ptr_eq(kind, global_addr("PyMethodDescr_Type")) or ptr_eq(kind, global_addr("PyWrapperDescr_Type")):
            store_ptr(kind, 136, function_addr("pcc_capi_descriptor_call"))
        store_ptr(kind, 152, function_addr("pcc_capi_descriptor_getattro"))
    obj = PyType_GenericAlloc(kind, 0)
    if ptr_is_null(obj):
        py_decref(label)
        return null()
    py_incref(owner)
    store_ptr(obj, 16, owner)  # d_type, not the descriptor's own type
    pcc_gc_store_ptr(obj, ptr_add(obj, 24), label)  # d_name
    py_decref(label)
    store_ptr(obj, 40, definition)  # d_method / d_member / d_getset
    if not ptr_is_null(captures):
        pcc_gc_store_ptr(obj, ptr_add(obj, 48), captures)
    return obj


@c_abi_typed_export("pcc_capi_unbound_method_call_entry", "ptr", ("ptr", "ptr"))
def pcc_capi_unbound_method_call_entry(captures, args) -> c_ptr:
    return _call_method_descriptor(captures, args, null())


def _call_method_descriptor(captures, args, kwargs) -> c_ptr:
    if ptr_is_null(captures) or is_tagged_int(captures) or load_i32(captures, 8) != PY_TYPE_TUPLE:
        _type_error(cstr("invalid C method descriptor call"))
        return null()
    if py_tuple_len(captures) != 2:
        _type_error(cstr("invalid C method descriptor call"))
        return null()
    if ptr_is_null(args) or is_tagged_int(args) or load_i32(args, 8) != PY_TYPE_TUPLE:
        _type_error(cstr("invalid C method descriptor call"))
        return null()
    nargs = py_tuple_len(args)
    if nargs < 1:
        _type_error(cstr("unbound C method requires an instance"))
        return null()
    method_ptr_obj = py_tuple_get(captures, 0)
    flags_obj = py_tuple_get(captures, 1)
    self = py_tuple_get(args, 0)
    if ptr_is_null(method_ptr_obj) or ptr_is_null(flags_obj) or ptr_is_null(self):
        _type_error(cstr("invalid C method descriptor"))
        return null()
    method_int = py_int_value_i64(method_ptr_obj)
    flags: int = py_int_value_i64(flags_obj)
    result = null()
    method = int_to_ptr(method_int)
    if ptr_is_null(method) or ptr_is_null(load_ptr(method, 8)):  # ml_meth
        _type_error(cstr("invalid C method descriptor"))
    elif (flags & 0x0002) == 0 and not ptr_is_null(kwargs) and py_dict_len(kwargs) != 0:
        _type_error(cstr("method takes no keyword arguments"))
    elif (flags & 0x0004) != 0:  # METH_NOARGS
        if nargs != 1:
            _type_error(cstr("method takes no arguments"))
        else:
            result = _descriptor_require_result(
                call_ptr2(load_ptr(method, 8), self, null())
            )
    elif (flags & (0x0008)) != 0:
        if nargs != 2:
            _type_error(cstr("method takes exactly one argument"))
        else:
            arg = py_tuple_get(args, 1)
            result = _descriptor_require_result(
                call_ptr2(load_ptr(method, 8), self, arg)
            )
            py_decref(arg)
    elif (flags & 0x0001) != 0:  # METH_VARARGS
        call_args = py_tuple_new(nargs - 1)
        if not ptr_is_null(call_args):
            i: int = 1
            while i < nargs:
                arg = py_tuple_get(args, i)
                if ptr_is_null(arg):
                    py_decref(call_args)
                    call_args = null()
                    break
                py_tuple_set_item(call_args, i - 1, arg)
                py_decref(arg)  # py_tuple_get's; the tuple took its own
                i += 1
        if not ptr_is_null(call_args):
            if (flags & (0x0002)) != 0:
                result = _descriptor_require_result(
                    call_ptr3(load_ptr(method, 8), self, call_args, kwargs)
                )
            else:
                result = _descriptor_require_result(
                    call_ptr2(load_ptr(method, 8), self, call_args)
                )
            py_decref(call_args)
    else:
        _type_error(cstr("unsupported C method flags"))
    # py_tuple_get returns owned references; release the ones we took.
    py_decref(method_ptr_obj)
    py_decref(flags_obj)
    py_decref(self)
    return result


@c_abi_typed_export("pcc_capi_data_descriptor_call_entry", "ptr", ("ptr", "ptr"))
def pcc_capi_data_descriptor_call_entry(captures, args) -> c_ptr:
    _type_error(cstr("attribute descriptor is not callable"))
    return null()


@c_abi_typed_export("pcc_capi_richcompare_descriptor_call_entry", "ptr", ("ptr", "ptr"))
def pcc_capi_richcompare_descriptor_call_entry(captures, args) -> c_ptr:
    if ptr_is_null(captures) or is_tagged_int(captures) or load_i32(captures, 8) != PY_TYPE_TUPLE:
        _type_error(cstr("invalid rich comparison descriptor call"))
        return null()
    if py_tuple_len(captures) != 2:
        _type_error(cstr("invalid rich comparison descriptor call"))
        return null()
    if ptr_is_null(args) or is_tagged_int(args) or load_i32(args, 8) != PY_TYPE_TUPLE:
        _type_error(cstr("invalid rich comparison descriptor call"))
        return null()
    if py_tuple_len(args) != 2:
        _type_error(cstr("invalid rich comparison descriptor call"))
        return null()
    fn_ptr_obj = py_tuple_get(captures, 0)
    op_obj = py_tuple_get(captures, 1)
    lhs = py_tuple_get(args, 0)
    rhs = py_tuple_get(args, 1)
    if ptr_is_null(fn_ptr_obj) or ptr_is_null(op_obj) or ptr_is_null(lhs) or ptr_is_null(rhs):
        _type_error(cstr("invalid rich comparison descriptor"))
        return null()
    richcompare_int = py_int_value_i64(fn_ptr_obj)
    op: int = py_int_value_i64(op_obj)
    if richcompare_int == 0:
        _type_error(cstr("invalid rich comparison function"))
        return null()
    result = call_ptr_ptr_ptr_i32(int_to_ptr(richcompare_int), lhs, rhs, op)
    py_decref(fn_ptr_obj)
    py_decref(op_obj)
    py_decref(lhs)
    py_decref(rhs)
    return result


# --- descriptor constructors -----------------------------------------

def _method_descriptor(owner, method) -> c_ptr:
    if ptr_is_null(method) or ptr_is_null(load_ptr(method, 8)):
        return null()
    cache = global_addr("pcc_capi_method_descriptors")
    i: int = 0
    while i < (512):
        entry_method = load_ptr(cache, i * 16)
        if ptr_eq(entry_method, method):
            descriptor = load_ptr(cache, i * 16 + 8)
            if ptr_eq(load_ptr(descriptor, 16), owner):
                py_incref(descriptor)
                return descriptor
        if ptr_is_null(entry_method):
            break
        i += 1
    if i >= (512):
        _runtime_error(cstr("C method descriptor cache exhausted"))
        return null()
    captures = py_tuple_new(2)
    method_ptr = py_int_from_i64(ptr_to_int(method))
    flags = py_int_from_i64(load_i64(method, 16))  # ml_flags
    if ptr_is_null(captures) or ptr_is_null(method_ptr) or ptr_is_null(flags):
        py_decref(captures)
        py_decref(method_ptr)
        py_decref(flags)
        return null()
    py_tuple_set_item(captures, 0, method_ptr)
    py_tuple_set_item(captures, 1, flags)
    py_decref(method_ptr)
    py_decref(flags)
    descriptor = _new_descriptor(
        global_addr("PyMethodDescr_Type"), owner, load_ptr(method, 0), method, captures
    )
    py_decref(captures)
    if ptr_is_null(descriptor):
        return null()
    store_ptr(cache, i * 16, method)
    store_ptr(cache, i * 16 + 8, descriptor)
    py_incref(descriptor)
    return descriptor


def _data_descriptor(owner, definition, name, is_getset: int) -> c_ptr:
    if ptr_is_null(definition) or ptr_is_null(name):
        return null()
    if is_getset != 0:
        cache = global_addr("pcc_capi_getset_descriptors")
    else:
        cache = global_addr("pcc_capi_member_descriptors")
    i: int = 0
    while i < (512):
        entry_def = load_ptr(cache, i * 16)
        if ptr_eq(entry_def, definition):
            descriptor = load_ptr(cache, i * 16 + 8)
            if ptr_eq(load_ptr(descriptor, 16), owner):
                py_incref(descriptor)
                return descriptor
        if ptr_is_null(entry_def):
            break
        i += 1
    if i >= (512):
        _runtime_error(cstr("C data descriptor cache exhausted"))
        return null()
    kind = global_addr("PyGetSetDescr_Type") if is_getset != 0 else global_addr("PyMemberDescr_Type")
    descriptor = _new_descriptor(kind, owner, name, definition, null())
    if ptr_is_null(descriptor):
        return null()
    store_ptr(cache, i * 16, definition)
    store_ptr(cache, i * 16 + 8, descriptor)
    py_incref(descriptor)
    return descriptor


def _richcompare_op(name) -> int:
    if _cstr_eq(name, cstr("__lt__")) != 0:
        return 0
    if _cstr_eq(name, cstr("__le__")) != 0:
        return 1
    if _cstr_eq(name, cstr("__eq__")) != 0:
        return 2
    if _cstr_eq(name, cstr("__ne__")) != 0:
        return 3
    if _cstr_eq(name, cstr("__gt__")) != 0:
        return 4
    if _cstr_eq(name, cstr("__ge__")) != 0:
        return 5
    return -1


def _richcompare_descriptor(type_obj, name) -> c_ptr:
    op = _richcompare_op(name)
    if ptr_is_null(type_obj) or op < 0:
        return null()
    slot = load_ptr(type_obj, (208))
    if ptr_is_null(slot):
        return null()
    cache = global_addr("pcc_capi_richcompare_descriptors")
    i: int = 0
    while i < 256:
        entry_slot = load_ptr(cache, i * 24)
        if ptr_eq(entry_slot, slot) and load_i64(cache, i * 24 + 8) == op:
            descriptor = load_ptr(cache, i * 24 + 16)
            if ptr_eq(load_ptr(descriptor, 16), type_obj):
                py_incref(descriptor)
                return descriptor
        if ptr_is_null(entry_slot):
            break
        i += 1
    if i >= 256:
        _runtime_error(cstr("rich comparison descriptor cache exhausted"))
        return null()
    captures = py_tuple_new(2)
    fn_ptr = py_int_from_i64(ptr_to_int(slot))
    op_obj = py_int_from_i64(op)
    if ptr_is_null(captures) or ptr_is_null(fn_ptr) or ptr_is_null(op_obj):
        py_decref(captures)
        py_decref(fn_ptr)
        py_decref(op_obj)
        return null()
    py_tuple_set_item(captures, 0, fn_ptr)
    py_tuple_set_item(captures, 1, op_obj)
    py_decref(fn_ptr)
    py_decref(op_obj)
    descriptor = _new_descriptor(
        global_addr("PyWrapperDescr_Type"), type_obj, name, null(), captures
    )
    py_decref(captures)
    if ptr_is_null(descriptor):
        return null()
    store_ptr(cache, i * 24, slot)
    store_i64(cache, i * 24 + 8, op)
    store_ptr(cache, i * 24 + 16, descriptor)
    py_incref(descriptor)
    return descriptor


# --- the attribute walk ----------------------------------------------

@c_abi_typed_export("pcc_capi_type_object_getattr", "ptr", ("ptr", "ptr"))
def pcc_capi_type_object_getattr(type_object, name) -> c_ptr:
    """``cls.name`` for a C type object, or NULL without an exception when
    cls is not one (the caller tries its other owners).  A metatype that
    defines its own tp_getattro answers for its classes, as type(cls)'s
    tp_getattro does in CPython; it may raise AttributeError."""
    if pcc_capi_is_type_object(type_object) == 0 or ptr_is_null(name):
        return null()
    cls = pcc_capi_type_to_class(type_object)
    if not ptr_is_null(cls):
        # A builtin token or a pcc class's type object answers as its class,
        # and what type gives every class from its struct (upb reads
        # type.__basicsize__) when the class has no such attribute.
        value = py_obj_getattr(cls, name)
        py_decref(cls)
        if not ptr_is_null(value) or _attribute_error_pending() == 0:
            return value
        struct_value = _type_struct_getattr(type_object, name)
        if not ptr_is_null(struct_value):
            py_clear_exception()
        return struct_value
    pcc_capi_type_type_ready()
    meta = load_ptr(type_object, 16)  # ob_type
    if not ptr_is_null(meta):
        getattro = load_ptr(meta, 152)  # tp_getattro
        generic = load_ptr(global_addr("PyType_Type"), 152)
        if not ptr_is_null(getattro) and not ptr_eq(getattro, generic):
            name_obj = py_str_new(name, _cstr_len(name))
            if ptr_is_null(name_obj):
                return null()
            result = call_ptr2(getattro, type_object, name_obj)
            py_decref(name_obj)
            if ptr_is_null(result) and py_err_occurred() == 0:
                py_runtime_error_if_unset(
                    cstr("C extension metatype tp_getattro"),
                    cstr("tp_getattro returned NULL without setting an exception"),
                )
            return result
    return _type_generic_getattr(type_object, name)


@c_abi_typed_export("pcc_capi_type_getattro", "ptr", ("ptr", "ptr"))
def pcc_capi_type_getattro(type_object, name_obj) -> c_ptr:
    """type's tp_getattro: the lookup a metatype's own tp_getattro defers to
    (upb's MessageMeta calls it first).  AttributeError when nothing has the
    name."""
    name = PyUnicode_AsUTF8(name_obj)
    if ptr_is_null(name):
        return null()
    result = _type_generic_getattr(type_object, name)
    if ptr_is_null(result) and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(6, name))  # AttributeError
    return result


def _type_dict_lookup(type_obj, name_obj) -> c_ptr:
    type_dict = load_ptr(type_obj, 272)  # tp_dict
    if ptr_is_null(type_dict) or ptr_is_null(name_obj):
        return null()
    return py_dict_get(type_dict, name_obj)  # a new reference


def _type_native_bases_getattr(type_object, name) -> c_ptr:
    """``name`` from a pcc class among the tp_bases of a class type_new
    made, or NULL without an exception."""
    current = type_object
    guard: int = 0
    while not ptr_is_null(current) and guard < 64:
        type_bases = load_ptr(current, 344)  # tp_bases
        if not ptr_is_null(type_bases):
            count: int = py_tuple_len(type_bases)
            index: int = 0
            while index < count:
                base = py_tuple_get(type_bases, index)
                if (
                    not ptr_is_null(base)
                    and not is_tagged_int(base)
                    and load_i32(base, 8) == PY_TYPE_CLASS
                ):
                    value = py_obj_getattr(base, name)
                    py_decref(base)
                    if not ptr_is_null(value):
                        return value
                    if py_err_occurred() != 0:
                        if _attribute_error_pending() == 0:
                            return null()
                        py_clear_exception()
                else:
                    py_decref(base)
                index += 1
        current = load_ptr(current, 264)  # tp_base
        guard += 1
    return null()


def _copy_text(buffer, at: int, text, length: int) -> int:
    i: int = 0
    while i < length:
        store_i8(buffer, at + i, load_i8(text, i))
        i += 1
    return at + length


@c_abi_typed_export("pcc_capi_type_object_repr", "ptr", ("ptr",))
def pcc_capi_type_object_repr(type_object) -> c_ptr:
    """repr(cls) for a C type: its metatype's own tp_repr, else type's
    ``<class 'module.qualname'>``, the module left out when it is builtins.
    NULL without an exception when type_object is not a C type."""
    if pcc_capi_is_type_object(type_object) == 0:
        return null()
    cls = pcc_capi_type_to_class(type_object)
    if not ptr_is_null(cls):
        # A builtin token or a pcc class's type object reads as its class.
        text = py_obj_repr(cls)
        py_decref(cls)
        return text
    meta = load_ptr(type_object, 16)  # ob_type
    if not ptr_is_null(meta) and not ptr_eq(meta, global_addr("PyType_Type")):
        tp_repr = load_ptr(meta, 96)  # tp_repr
        if not ptr_is_null(tp_repr):
            return call_ptr1(tp_repr, type_object)
    return _type_display_text(type_object, cstr("<class '"), 8, cstr("'>"), 2, 0)


@c_abi_typed_export("pcc_capi_cext_object_type_name", "ptr", ("ptr",))
def pcc_capi_cext_object_type_name(o) -> c_ptr:
    """NEW str ``module.qualname`` of a C-extension object's type, as
    object.__repr__ names it, the module left out when it is builtins. NULL
    when o is not a C-extension object."""
    type_object = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_object):
        return null()
    return _type_display_text(type_object, cstr(""), 0, cstr(""), 0, 0)


@c_abi_typed_export("PyType_GetFullyQualifiedName", "ptr", ("ptr",))
def PyType_GetFullyQualifiedName(type_object) -> c_ptr:
    return _type_display_text(type_object, cstr(""), 0, cstr(""), 0, 1)


def _type_display_text(type_object, prefix, prefix_length: int, suffix, suffix_length: int,
                       qualified_api: int) -> c_ptr:
    """NEW str prefix + ``module.qualname`` + suffix for a C type; the module
    is left out when it is builtins."""
    if qualified_api:
        qualname = pcc_capi_type_object_getattr(type_object, cstr("__qualname__"))
    else:
        qualname = _type_generic_getattr(type_object, cstr("__qualname__"))
    if ptr_is_null(qualname):
        return null()
    qualname_text = PyUnicode_AsUTF8(qualname)
    if qualified_api:
        module = pcc_capi_type_object_getattr(type_object, cstr("__module__"))
    else:
        module = _type_generic_getattr(type_object, cstr("__module__"))
    if ptr_is_null(module):
        py_clear_exception()
    module_text = null()
    if not ptr_is_null(module) and not is_tagged_int(module) and load_i32(module, 8) == PY_TYPE_STR:
        module_text = PyUnicode_AsUTF8(module)
        if not ptr_is_null(module_text):
            if _cstr_eq(module_text, cstr("builtins")) or (qualified_api and _cstr_eq(module_text, cstr("__main__"))):
                module_text = null()
    if ptr_is_null(qualname_text):
        py_decref(qualname)
        if not ptr_is_null(module):
            py_decref(module)
        return null()
    qualname_length: int = _cstr_len(qualname_text)
    module_length: int = 0
    if not ptr_is_null(module_text):
        module_length = _cstr_len(module_text) + 1
    buffer = malloc_c(prefix_length + module_length + qualname_length + suffix_length)
    result = null()
    if not ptr_is_null(buffer):
        at: int = _copy_text(buffer, 0, prefix, prefix_length)
        if not ptr_is_null(module_text):
            at = _copy_text(buffer, at, module_text, module_length - 1)
            store_i8(buffer, at, 46)  # '.'
            at += 1
        at = _copy_text(buffer, at, qualname_text, qualname_length)
        at = _copy_text(buffer, at, suffix, suffix_length)
        result = py_str_new(buffer, at)
        free_c(buffer)
    py_decref(qualname)
    if not ptr_is_null(module):
        py_decref(module)
    return result


def _attribute_error_pending() -> int:
    current = py_current_exception()
    if ptr_is_null(current):
        return 0
    attribute_error = py_exc_builtin_class(6)  # AttributeError
    if ptr_is_null(attribute_error):
        return 0
    if py_exc_matches(current, attribute_error) != 0:
        return 1
    return 0


def _type_struct_getattr(type_object, name) -> c_ptr:
    """The attributes a type answers from its struct alone, or NULL."""
    if _cstr_eq(name, cstr("__flags__")) != 0:
        return PyLong_FromUnsignedLong(PyType_GetFlags(type_object))
    if _cstr_eq(name, cstr("__basicsize__")) != 0:
        return py_int_from_i64(load_i64(type_object, 40))
    if _cstr_eq(name, cstr("__itemsize__")) != 0:
        return py_int_from_i64(load_i64(type_object, 48))
    return null()


def _type_generic_getattr(type_object, name) -> c_ptr:
    # The metaclass's data descriptors precede the class dictionary.
    struct_value = _type_struct_getattr(type_object, name)
    if not ptr_is_null(struct_value):
        return struct_value
    # type_new keeps the namespace's __module__ and __qualname__ here.
    own_name = py_str_new(name, _cstr_len(name))
    if ptr_is_null(own_name):
        return null()
    own_value = _type_dict_lookup(type_object, own_name)
    py_decref(own_name)
    if not ptr_is_null(own_value):
        return own_value
    if _cstr_eq(name, cstr("__name__")) != 0 or _cstr_eq(name, cstr("__qualname__")) != 0:
        # A C type's qualified name is its name: tp_name after the last dot.
        qualified = load_ptr(type_object, (32))
        if ptr_is_null(qualified):
            qualified = cstr("")
        short_at = _strrchr_dot(qualified)
        if short_at >= 0:
            short_name = ptr_add(qualified, short_at + 1)
        else:
            short_name = qualified
        return py_str_new(short_name, _cstr_len(short_name))
    if _cstr_eq(name, cstr("__module__")) != 0:
        qualified = load_ptr(type_object, (32))
        if ptr_is_null(qualified):
            qualified = cstr("")
        sep = _strrchr_dot(qualified)
        if sep < 0:
            return py_str_new(cstr("builtins"), 8)
        return py_str_new(qualified, sep)
    name_obj = py_str_new(name, _cstr_len(name))
    if ptr_is_null(name_obj):
        return null()
    current = type_object
    while not ptr_is_null(current):
        value = _type_dict_lookup(current, name_obj)
        if not ptr_is_null(value):
            py_decref(name_obj)
            return value
        getset = load_ptr(current, (256))
        while not ptr_is_null(getset) and not ptr_is_null(load_ptr(getset, 0)):
            gs_name = load_ptr(getset, 0)
            if _cstr_eq(name, gs_name) != 0:
                py_decref(name_obj)
                return _data_descriptor(current, getset, gs_name, 1)
            getset = ptr_add(getset, 40)
        member = load_ptr(current, (248))
        while not ptr_is_null(member) and not ptr_is_null(load_ptr(member, 0)):
            m_name = load_ptr(member, 0)
            if _cstr_eq(name, m_name) != 0:
                py_decref(name_obj)
                return _data_descriptor(current, member, m_name, 0)
            member = ptr_add(member, 40)
        methods = load_ptr(current, (240))
        method = methods
        while not ptr_is_null(method) and not ptr_is_null(load_ptr(method, 0)):
            m_name = load_ptr(method, 0)
            if _cstr_eq(name, m_name) != 0:
                py_decref(name_obj)
                if (load_i32(method, 16) & 32) != 0:  # METH_STATIC
                    # staticmethod_get: the function itself, with no self
                    # (upb's Message._ListFieldsItemKey).
                    return pcc_capi_method_func_new(null(), method)
                if (load_i32(method, 16) & 16) != 0:  # METH_CLASS
                    # classmethod_get: bound to the class looked up
                    # (upb's Message.FromString is METH_O | METH_CLASS).
                    return pcc_capi_method_func_new(type_object, method)
                return _method_descriptor(current, method)
            method = ptr_add(method, 32)
        if not ptr_is_null(load_ptr(current, (208))):
            descriptor = _richcompare_descriptor(current, name)
            if not ptr_is_null(descriptor) or py_err_occurred() != 0:
                py_decref(name_obj)
                return descriptor
        current = load_ptr(current, (264))
    py_decref(name_obj)
    return _type_native_bases_getattr(type_object, name)


def _cstr_len(s) -> int:
    i: int = 0
    while load_i8(s, i) != 0:
        i += 1
    return i
