"""Attributes of C types and their instances: the lookup and its descriptors.

A C type's ``tp_dict`` holds everything the type itself defines, as in CPython:
``PyType_Ready`` calls ``pcc_capi_type_fill_dict`` to put a descriptor there for
every ``tp_methods``, ``tp_members`` and ``tp_getset`` entry (and
``py_capi_slot_wrapper_runtime`` one for every slot).  ``pcc_capi_type_lookup``
then finds a name in the classes of the MRO, in order; pcc and builtin classes
in it answer from their own namespaces (``py_class_own_attribute``).

Descriptors have a PyDescrObject prefix, so extension documentation installers
such as numpy.add_docstring work: d_type@16, d_name@24, d_qualname@32 and the
definition (d_method, d_member, d_getset, or a slot wrapper's row) @40.  A slot
wrapper keeps the slot function it wraps @48.

Owned surface (stable C ABI names):

  pcc_capi_type_object_getattr, pcc_capi_type_getattro, pcc_capi_type_lookup,
  pcc_capi_type_own_lookup, pcc_capi_type_fill_dict, pcc_capi_type_descriptor_new,
  pcc_capi_value_descr_get, pcc_capi_value_descr_set,
  pcc_capi_value_is_data_descriptor, pcc_capi_value_type_getattr,
  pcc_capi_metatype_setattr, pcc_capi_special_bound, pcc_capi_special_state,
  pcc_capi_super_start, pcc_capi_super_getattr,
  pcc_capi_type_object_repr, pcc_capi_cext_object_type_name,
  PyType_GetName, PyType_GetQualName, PyType_GetModuleName,
  PyType_GetFullyQualifiedName, PyType_GetDict, _PyType_Lookup, pcc_capi_descriptor_getattro,
  pcc_capi_descriptor_call, pcc_capi_descriptor_dealloc
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_CLASSMETHOD, PY_TYPE_COMPLEX, PY_TYPE_FLOAT, PY_TYPE_PROPERTY, PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
)

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    define_global_cstr,
    define_global_struct_words,
    function_addr,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i64,
    store_i8,
    store_ptr,
    strlen,
)

pcc_extension_call_i64_ptr3 = extern("pcc_extension_call_i64_ptr3", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_extension_call_ptr1 = extern("pcc_extension_call_ptr1", (c_ptr, c_ptr), c_ptr)
pcc_extension_call_ptr2 = extern("pcc_extension_call_ptr2", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_extension_call_ptr3 = extern("pcc_extension_call_ptr3", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)

pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
pcc_capi_type_to_value_new = extern("pcc_capi_type_to_value_new", (c_ptr,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_staticmethod_new = extern("py_staticmethod_new", (c_ptr,), c_ptr)
PyErr_GetRaisedException = extern("PyErr_GetRaisedException", (), c_ptr)
PyErr_SetRaisedException = extern("PyErr_SetRaisedException", (c_ptr,), c_void)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)
py_class_own_attribute = extern("py_class_own_attribute", (c_ptr, c_ptr), c_ptr)
py_descriptor_get = extern("py_descriptor_get", (c_ptr, c_ptr, c_ptr), c_ptr)
py_descriptor_set = extern("py_descriptor_set", (c_ptr, c_ptr, c_ptr), c_int64)
py_descriptor_is_data = extern("py_descriptor_is_data", (c_ptr,), c_int64)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
strncmp = extern("strncmp", (c_ptr, c_ptr, c_int64), c_int32)
malloc_c = extern("malloc", (c_int64,), c_ptr)
free_c = extern("free", (c_ptr,), c_void)
PyType_GenericAlloc = extern("PyType_GenericAlloc", (c_ptr, c_int64), c_ptr)
PyType_GetFlags = extern("PyType_GetFlags", (c_ptr,), c_int64)
PyType_IsSubtype = extern("PyType_IsSubtype", (c_ptr, c_ptr), c_int32)
PyTuple_GetItem = extern("PyTuple_GetItem", (c_ptr, c_int64), c_ptr)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)
PyLong_FromUnsignedLong = extern("PyLong_FromUnsignedLong", (c_int64,), c_ptr)
PyDictProxy_New = extern("PyDictProxy_New", (c_ptr,), c_ptr)
PyDict_Update = extern("PyDict_Update", (c_ptr, c_ptr), c_int32)
PyObject_GenericGetAttr = extern("PyObject_GenericGetAttr", (c_ptr, c_ptr), c_ptr)
pcc_capi_raise_joined = extern(
    "pcc_capi_raise_joined", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_void
)
pcc_capi_is_type_object = extern("pcc_capi_is_type_object", (c_ptr,), c_int64)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
pcc_capi_type_type_ready = extern("pcc_capi_type_type_ready", (), c_void)
pcc_capi_type_has_class = extern("pcc_capi_type_has_class", (c_ptr,), c_int64)
pcc_capi_type_to_class = extern("pcc_capi_type_to_class", (c_ptr,), c_ptr)
pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_capi_type_mro_at = extern("pcc_capi_type_mro_at", (c_ptr, c_int64), c_ptr)
pcc_capi_type_derives = extern("pcc_capi_type_derives", (c_ptr, c_ptr), c_int64)
pcc_capi_type_mro_classes = extern("pcc_capi_type_mro_classes", (c_ptr,), c_ptr)
pcc_capi_type_bases_classes = extern("pcc_capi_type_bases_classes", (c_ptr,), c_ptr)
pcc_capi_type_base_class = extern("pcc_capi_type_base_class", (c_ptr,), c_ptr)
pcc_capi_method_func_new = extern("pcc_capi_method_func_new", (c_ptr, c_ptr), c_ptr)
pcc_capi_bind_method = extern("pcc_capi_bind_method", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_member_get = extern("pcc_capi_member_get", (c_ptr, c_ptr), c_ptr)
pcc_capi_member_set = extern("pcc_capi_member_set", (c_ptr, c_ptr, c_ptr), c_int32)
pcc_capi_builtin_value = extern("pcc_capi_builtin_value", (c_ptr,), c_ptr)
py_builtin_method_for_call = extern("py_builtin_method_for_call", (c_ptr, c_ptr), c_ptr)
py_instance_bind_method = extern("py_instance_bind_method", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type_add_operators = extern("pcc_capi_type_add_operators", (c_ptr, c_ptr), c_int32)
pcc_capi_wrapper_call = extern(
    "pcc_capi_wrapper_call", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
pcc_capi_method_wrapper_new = extern("pcc_capi_method_wrapper_new", (c_ptr, c_ptr), c_ptr)
pcc_capi_wrapper_doc = extern("pcc_capi_wrapper_doc", (c_ptr,), c_ptr)
pcc_capi_wrapper_signature = extern("pcc_capi_wrapper_signature", (c_ptr,), c_ptr)
pcc_capi_type_member = extern("pcc_capi_type_member", (c_ptr, c_ptr), c_ptr)


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _none() -> c_ptr:
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


def _text(value) -> c_ptr:
    return py_str_new(value, strlen(value))


def _signed_i32(value: int) -> int:
    low: int = value & 4294967295
    if low >= 2147483648:
        return low - 4294967296
    return low


def _find_text(text, part) -> c_ptr:
    """The first place ``part`` has in ``text``, or NULL."""
    length: int = strlen(part)
    at: int = 0
    while load_i8(text, at) != 0:
        if strncmp(ptr_add(text, at), part, length) == 0:
            return ptr_add(text, at)
        at += 1
    return null()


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


def _type_name(type_obj) -> c_ptr:
    name = load_ptr(type_obj, 32)  # tp_name
    if ptr_is_null(name):
        return cstr("")
    return name


def _short_name(type_obj) -> c_ptr:
    name = _type_name(type_obj)
    return ptr_add(name, _strrchr_dot(name) + 1)


# --- descriptor objects ------------------------------------------------


@c_abi_typed_export("pcc_capi_descriptor_dealloc", "void", ("ptr",))
def pcc_capi_descriptor_dealloc(obj) -> None:
    # The native definition (+40) belongs to the extension, not Python.
    py_decref(load_ptr(obj, 16))
    py_decref(pcc_gc_load_ptr(obj, ptr_add(obj, 24)))
    held = pcc_gc_load_ptr(obj, ptr_add(obj, 32))
    if not ptr_is_null(held):
        py_decref(held)


def _own_kind(obj) -> int:
    """1 method, 2 getset, 3 member, 4 slot wrapper; 0 for no descriptor."""
    kind = pcc_capi_cext_type_for_object(obj)
    if ptr_is_null(kind):
        return 0
    if ptr_eq(kind, global_addr("PyMethodDescr_Type")) or ptr_eq(kind, global_addr("PyClassMethodDescr_Type")):
        return 1
    if ptr_eq(kind, global_addr("PyGetSetDescr_Type")):
        return 2
    if ptr_eq(kind, global_addr("PyMemberDescr_Type")):
        return 3
    if ptr_eq(kind, global_addr("PyWrapperDescr_Type")):
        return 4
    return 0


def _descriptor_name(obj) -> c_ptr:
    """BORROW the C text of a descriptor's name."""
    return py_str_utf8(pcc_gc_load_ptr(obj, ptr_add(obj, 24)))


def _signature_end(name, doc) -> c_ptr:
    """The ``)`` that ends the ``name(...)\\n--\\n\\n`` line CPython
    docstrings keep for ``__text_signature__``, or NULL without that line."""
    if ptr_is_null(doc):
        return null()
    length: int = strlen(name)
    if strncmp(doc, name, length) != 0 or load_i8(doc, length) != 40:  # '('
        return null()
    end = _find_text(doc, cstr(")\n--\n\n"))
    if ptr_is_null(end) or not ptr_eq(ptr_add(end, 4), _find_text(doc, cstr("\n\n"))):
        return null()
    return end


def _public_doc(name, doc) -> c_ptr:
    """NEW str or None: a docstring without its signature line."""
    if ptr_is_null(doc) or load_i8(doc, 0) == 0:
        return _none()
    end = _signature_end(name, doc)
    if not ptr_is_null(end):
        return _text(ptr_add(end, 6))
    return _text(doc)


def _text_signature(name, doc, flags: int) -> c_ptr:
    """NEW str or None: ``__text_signature__`` from a docstring, else the one
    METH_NOARGS and METH_O fix by themselves."""
    end = _signature_end(name, doc)
    if not ptr_is_null(end):
        start = ptr_add(doc, strlen(name))
        length: int = 1
        while not ptr_eq(ptr_add(start, length - 1), end):
            length += 1
        return py_str_new(start, length)
    call: int = flags & 0xBF  # without METH_COEXIST
    if (flags & 0xFF00) != 0:
        return _none()
    if call == 4:  # METH_NOARGS
        return _text(cstr("($self, /)"))
    if call == 20:  # METH_NOARGS | METH_CLASS
        return _text(cstr("($type, /)"))
    if call == 36:  # METH_NOARGS | METH_STATIC
        return _text(cstr("()"))
    if call == 8:  # METH_O
        return _text(cstr("($self, object, /)"))
    if call == 24:  # METH_O | METH_CLASS
        return _text(cstr("($type, object, /)"))
    if call == 40:  # METH_O | METH_STATIC
        return _text(cstr("(object, /)"))
    return _none()


@c_abi_typed_export("pcc_capi_function_text", "ptr", ("ptr", "i64"))
def pcc_capi_function_text(func, wanted: int) -> c_ptr:
    """NEW ``__doc__`` (0) or ``__text_signature__`` (1) of a function made
    from a PyMethodDef. Read on demand: an extension may install the
    docstring later, through the definition."""
    definition = load_ptr(func, 16)
    name = load_ptr(definition, 0)
    if wanted == 0:
        return _public_doc(name, load_ptr(definition, 24))
    return _text_signature(name, load_ptr(definition, 24), load_i32(definition, 16))


def _descriptor_signature(obj, kind: int) -> c_ptr:
    definition = load_ptr(obj, 40)
    if kind == 4:
        return _text(pcc_capi_wrapper_signature(_descriptor_name(obj)))
    if kind == 1:
        return _text_signature(_descriptor_name(obj), load_ptr(definition, 24), load_i32(definition, 16))
    return null()


def _descriptor_doc(obj, kind: int) -> c_ptr:
    # Read on demand. An extension may install the docstring after
    # retrieving this descriptor, through its public Py*Def pointer.
    definition = load_ptr(obj, 40)
    if kind == 4:
        return _text(pcc_capi_wrapper_doc(definition))
    offset: int = 24  # PyMethodDef.ml_doc or PyGetSetDef.doc
    if kind == 3:
        offset = 32  # PyMemberDef.doc follows offset and flags
    return _public_doc(_descriptor_name(obj), load_ptr(definition, offset))


def _joined_name(first, second) -> c_ptr:
    """NEW str ``first.second``."""
    head: int = strlen(first)
    tail: int = strlen(second)
    buffer = malloc_c(head + tail + 1)
    if ptr_is_null(buffer):
        return null()
    at: int = _copy_text(buffer, 0, first, head)
    store_i8(buffer, at, 46)  # '.'
    at = _copy_text(buffer, at + 1, second, tail)
    result = py_str_new(buffer, at)
    free_c(buffer)
    return result


@c_abi_typed_export("pcc_capi_descriptor_getattro", "ptr", ("ptr", "ptr"))
def pcc_capi_descriptor_getattro(obj, key) -> c_ptr:
    name = PyUnicode_AsUTF8(key)
    if ptr_is_null(name):
        return null()
    kind: int = _own_kind(obj)
    if strcmp(name, cstr("__name__")) == 0:
        result = pcc_gc_load_ptr(obj, ptr_add(obj, 24))
        py_incref(result)
        return result
    if strcmp(name, cstr("__objclass__")) == 0:
        owner = load_ptr(obj, 16)
        py_incref(owner)
        return owner
    if strcmp(name, cstr("__qualname__")) == 0:
        return _joined_name(_short_name(load_ptr(obj, 16)), _descriptor_name(obj))
    if strcmp(name, cstr("__doc__")) == 0:
        return _descriptor_doc(obj, kind)
    if strcmp(name, cstr("__text_signature__")) == 0 and (kind == 1 or kind == 4):
        return _descriptor_signature(obj, kind)
    return PyObject_GenericGetAttr(obj, key)


@c_abi_typed_export("pcc_capi_descriptor_repr", "ptr", ("ptr",))
def pcc_capi_descriptor_repr(obj) -> c_ptr:
    kind: int = _own_kind(obj)
    head = cstr("<attribute '")
    if kind == 1:
        head = cstr("<method '")
    elif kind == 3:
        head = cstr("<member '")
    elif kind == 4:
        head = cstr("<slot wrapper '")
    name = _descriptor_name(obj)
    owner = _type_name(load_ptr(obj, 16))
    buffer = malloc_c(strlen(head) + strlen(name) + strlen(owner) + 24)
    if ptr_is_null(buffer):
        return null()
    at: int = _copy_text(buffer, 0, head, strlen(head))
    at = _copy_text(buffer, at, name, strlen(name))
    at = _copy_text(buffer, at, cstr("' of '"), 6)
    at = _copy_text(buffer, at, owner, strlen(owner))
    at = _copy_text(buffer, at, cstr("' objects>"), 10)
    result = py_str_new(buffer, at)
    free_c(buffer)
    return result


def _receiver_is(receiver, type_obj) -> int:
    actual = pcc_capi_type(receiver)
    if ptr_is_null(actual):
        return 0
    return PyType_IsSubtype(actual, type_obj)


def _check_receiver(obj, receiver) -> int:
    """0 when ``receiver`` is an instance of the descriptor's class; else -1
    with CPython's descr_check error."""
    owner = load_ptr(obj, 16)
    if _receiver_is(receiver, owner) != 0:
        return 0
    _raise_receiver(
        cstr("' for '"), _descriptor_name(obj), owner,
        cstr("' objects doesn't apply to a '"), receiver, cstr("' object"),
    )
    return -1


pcc_capi_raise_parts = extern("pcc_capi_raise_parts", (c_int64, c_ptr, c_int64), c_void)


def _raise_receiver(before, name, owner, after, receiver, tail) -> None:
    """TypeError ``descriptor 'name'<before>owner<after>type(receiver)<tail>``."""
    shown = py_obj_type_name(receiver)
    parts = stack_alloc(56)
    store_ptr(parts, 0, cstr("descriptor '"))
    store_ptr(parts, 8, name)
    store_ptr(parts, 16, before)
    store_ptr(parts, 24, _type_name(owner))
    store_ptr(parts, 32, after)
    store_ptr(parts, 40, py_str_utf8(shown))
    store_ptr(parts, 48, tail)
    pcc_capi_raise_parts(3, parts, 7)
    py_decref(shown)


@c_abi_typed_export("pcc_capi_descriptor_call", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_descriptor_call(obj, args, kwargs) -> c_ptr:
    """``Class.method(self, ...)`` and ``Class.__add__(self, ...)``."""
    kind: int = _own_kind(obj)
    owner = load_ptr(obj, 16)
    name = _descriptor_name(obj)
    count: int = py_tuple_len(args)
    if count < 1:
        if kind == 4:
            pcc_capi_raise_joined(
                3, cstr("descriptor '"), name, cstr("' of '"), _type_name(owner),
                cstr("' object needs an argument"),
            )
        else:
            pcc_capi_raise_joined(
                3, cstr("unbound method "), _short_name(owner), cstr("."), name,
                cstr("() needs an argument"),
            )
        return null()
    receiver = PyTuple_GetItem(args, 0)
    if kind == 4 and _receiver_is(receiver, owner) == 0:
        _raise_receiver(
            cstr("' requires a '"), name, owner,
            cstr("' object but received a '"), receiver, cstr("'"),
        )
        return null()
    if kind != 4 and _check_receiver(obj, receiver) != 0:
        return null()
    rest = py_tuple_new(count - 1)
    if ptr_is_null(rest):
        return null()
    index: int = 1
    while index < count:
        item = py_tuple_get(args, index)
        py_tuple_set_item(rest, index - 1, item)
        if not is_tagged_int(item):
            py_decref(item)
        index += 1
    if kind == 4:
        result = pcc_capi_wrapper_call(obj, receiver, rest, kwargs)
    else:
        result = null()
        bound = pcc_capi_bind_method(receiver, load_ptr(obj, 40), obj)
        if not ptr_is_null(bound):
            given = kwargs
            if ptr_is_null(kwargs):
                given = global_load_ptr("py_None")
            result = pcc_capi_class_to_type_new(py_obj_call(bound, rest, given))
            py_decref(bound)
    py_decref(rest)
    return result


@c_abi_typed_export("pcc_capi_method_defining_type", "ptr", ("ptr", "ptr"))
def pcc_capi_method_defining_type(obj, definition) -> c_ptr:
    if _own_kind(obj) != 1 or not ptr_eq(load_ptr(obj, 40), definition):
        return null()
    return load_ptr(obj, 16)


@c_abi_typed_export("pcc_capi_descriptor_descr_get", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_descriptor_descr_get(obj, receiver, owner) -> c_ptr:
    """tp_descr_get of the four descriptor types; ``receiver`` NULL reads the
    attribute from the class."""
    kind: int = _own_kind(obj)
    definition = load_ptr(obj, 40)
    if kind == 1 and (load_i32(definition, 16) & 0x0010) != 0:  # METH_CLASS
        bound_type = owner
        if ptr_is_null(owner):
            bound_type = pcc_capi_type(receiver)
        return pcc_capi_method_func_new(bound_type, definition)
    if ptr_is_null(receiver):
        py_incref(obj)
        return obj
    if _check_receiver(obj, receiver) != 0:
        return null()
    if kind == 1:
        return pcc_capi_bind_method(receiver, definition, obj)
    if kind == 4:
        return pcc_capi_method_wrapper_new(obj, receiver)
    if kind == 3:
        return pcc_capi_member_get(receiver, definition)
    getter = load_ptr(definition, 8)
    if ptr_is_null(getter):
        pcc_capi_raise_joined(
            6, cstr("attribute '"), _descriptor_name(obj), cstr("' of '"),
            _type_name(load_ptr(obj, 16)), cstr("' objects is not readable"),
        )
        return null()
    result = pcc_extension_call_ptr2(getter, receiver, load_ptr(definition, 32))
    if ptr_is_null(result):
        py_runtime_error_if_unset(
            cstr("C extension getset getter"),
            cstr("getset getter returned NULL without setting an exception"),
        )
    return result


@c_abi_typed_export("pcc_capi_descriptor_descr_set", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_descriptor_descr_set(obj, receiver, value) -> int:
    """tp_descr_set of getset and member descriptors; ``value`` NULL deletes."""
    if _check_receiver(obj, receiver) != 0:
        return -1
    definition = load_ptr(obj, 40)
    if _own_kind(obj) == 3:
        return pcc_capi_member_set(receiver, definition, value)
    setter = load_ptr(definition, 16)
    if ptr_is_null(setter):
        pcc_capi_raise_joined(
            6, cstr("attribute '"), _descriptor_name(obj), cstr("' of '"),
            _type_name(load_ptr(obj, 16)), cstr("' objects is not writable"),
        )
        return -1
    status: int = _signed_i32(pcc_extension_call_i64_ptr3(setter, receiver, value, load_ptr(definition, 32)))
    if status != 0:
        py_runtime_error_if_unset(
            cstr("C extension getset setter"),
            cstr("getset setter returned failure without setting an exception"),
        )
    return status


def _prepare_kind(kind) -> None:
    """Give a descriptor type its slots, once: a struct word cannot name a
    function."""
    if not ptr_is_null(load_ptr(kind, 152)):
        return
    store_ptr(kind, 56, function_addr("pcc_capi_descriptor_dealloc"))
    store_ptr(kind, 96, function_addr("pcc_capi_descriptor_repr"))
    if ptr_eq(kind, global_addr("PyGetSetDescr_Type")) or ptr_eq(kind, global_addr("PyMemberDescr_Type")):
        store_ptr(kind, 288, function_addr("pcc_capi_descriptor_descr_set"))
    else:
        store_ptr(kind, 136, function_addr("pcc_capi_descriptor_call"))
    store_ptr(kind, 280, function_addr("pcc_capi_descriptor_descr_get"))
    store_ptr(kind, 152, function_addr("pcc_capi_descriptor_getattro"))
    # The token is ready as it stands; ``__get__`` and its like live in its
    # dictionary, whose values are descriptors themselves.
    type_dict = py_dict_new()
    if not ptr_is_null(type_dict):
        store_ptr(kind, 272, type_dict)
        if pcc_capi_type_add_operators(kind, type_dict) != 0:
            py_clear_exception()


@c_abi_typed_export("pcc_capi_type_descriptor_new", "ptr", ("ptr", "ptr", "ptr", "ptr", "ptr"))
def pcc_capi_type_descriptor_new(kind, owner, name, definition, slot) -> c_ptr:
    """NEW PyDescrObject of type ``kind`` for ``name`` of ``owner``.

    The only managed field is the name. C type tokens and definition tables
    have stable addresses for the life of the extension.
    """
    label = _text(name)
    if ptr_is_null(label):
        return null()
    _prepare_kind(kind)
    obj = PyType_GenericAlloc(kind, 0)
    if ptr_is_null(obj):
        py_decref(label)
        return null()
    py_incref(owner)
    store_ptr(obj, 16, owner)  # d_type, not the descriptor's own type
    pcc_gc_store_ptr(obj, ptr_add(obj, 24), label)  # d_name
    py_decref(label)
    store_ptr(obj, 40, definition)
    store_ptr(obj, 48, slot)
    return obj


# Classes and extensions must see the same descriptor type and wrapped callable.
py_classmethod_new = extern("py_classmethod_new", (c_ptr,), c_ptr)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)


@c_abi_typed_export("PyStaticMethod_New", "ptr", ("ptr",))
def PyStaticMethod_New(func) -> c_ptr:
    return py_staticmethod_new(pcc_capi_type_to_value(func))


@c_abi_typed_export("PyClassMethod_New", "ptr", ("ptr",))
def PyClassMethod_New(func) -> c_ptr:
    return py_classmethod_new(pcc_capi_type_to_value(func))


def _descriptor_token(tag: int) -> c_ptr:
    cls = py_builtin_type_for_tag(tag)
    if ptr_is_null(cls):
        return null()
    token = pcc_capi_class_to_type(cls)
    py_decref(cls)
    return token


@c_abi_typed_export("_PyStaticMethod_TypeToken", "ptr", ())
def _static_method_type() -> c_ptr:
    return _descriptor_token(PY_TYPE_STATICMETHOD)


@c_abi_typed_export("_PyClassMethod_TypeToken", "ptr", ())
def _class_method_type() -> c_ptr:
    return _descriptor_token(PY_TYPE_CLASSMETHOD)


@c_abi_typed_export("_PyProperty_TypeToken", "ptr", ())
def _property_type() -> c_ptr:
    return _descriptor_token(PY_TYPE_PROPERTY)


# A method exposes the original callable and receiver as borrowed objects.
# The internal accessors return new references, also for a method of a
# callable that has no function object of its own.
py_bound_method_self = extern("py_bound_method_self", (c_ptr,), c_ptr)
py_bound_method_function = extern("py_bound_method_function", (c_ptr,), c_ptr)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)


@c_abi_typed_export("PyMethod_Check", "i32", ("ptr",))
def PyMethod_Check(obj) -> int:
    receiver = py_bound_method_self(obj)
    if ptr_is_null(receiver):
        return 0
    py_decref(receiver)
    return 1


def _borrow_method_part(value) -> c_ptr:
    if ptr_is_null(value):
        PyErr_BadInternalCall()
        return null()
    result = pcc_capi_class_to_type(value)
    py_decref(value)
    return result


@c_abi_typed_export("PyMethod_Function", "ptr", ("ptr",))
def PyMethod_Function(method) -> c_ptr:
    return _borrow_method_part(py_bound_method_function(method))


@c_abi_typed_export("PyMethod_Self", "ptr", ("ptr",))
def PyMethod_Self(method) -> c_ptr:
    return _borrow_method_part(py_bound_method_self(method))


# An instancemethod is a non-data descriptor. The wrapper owns one edge
# to its callable. Class access returns that callable, instance access
# creates an ordinary bound method, and direct calls retain their keywords.
define_global_cstr("pcc_capi_instance_method_name", "instancemethod")
define_global_struct_words(
    "PyInstanceMethod_Type",
    1, 0x100000000, 0, 0, "pcc_capi_instance_method_name",
    32, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x4000,  # Py_TPFLAGS_HAVE_GC
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "PyBaseObject_Type", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
_INSTANCE_CALLABLE = 24
PyCallable_Check = extern("PyCallable_Check", (c_ptr,), c_int32)
PyType_Ready = extern("PyType_Ready", (c_ptr,), c_int32)
PyMethod_New = extern("PyMethod_New", (c_ptr, c_ptr), c_ptr)
PyObject_Call = extern("PyObject_Call", (c_ptr, c_ptr, c_ptr), c_ptr)
PyObject_GetAttr = extern("PyObject_GetAttr", (c_ptr, c_ptr), c_ptr)
pcc_capi_visit_slot = extern("pcc_capi_visit_slot", (c_ptr, c_ptr, c_ptr), c_int32)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)


@c_abi_typed_export("PyInstanceMethod_Check", "i32", ("ptr",))
def PyInstanceMethod_Check(obj) -> int:
    return ptr_eq(pcc_capi_cext_type_for_object(obj), global_addr("PyInstanceMethod_Type"))


@c_abi_typed_export("PyInstanceMethod_Function", "ptr", ("ptr",))
def PyInstanceMethod_Function(obj) -> c_ptr:
    if PyInstanceMethod_Check(obj) != 0:
        target = pcc_gc_load_ptr(obj, ptr_add(obj, _INSTANCE_CALLABLE))
        if not ptr_is_null(target):
            return pcc_capi_class_to_type(target)
    PyErr_BadInternalCall()
    return null()


@c_abi_typed_export("pcc_capi_im_traverse", "i32", ("ptr", "ptr", "ptr"))
def _im_traverse(obj, visit, arg) -> int:
    return pcc_capi_visit_slot(ptr_add(obj, _INSTANCE_CALLABLE), visit, arg)


@c_abi_typed_export("pcc_capi_im_clear", "i32", ("ptr",))
def _im_clear(obj) -> int:
    pcc_gc_store_ptr(obj, ptr_add(obj, _INSTANCE_CALLABLE), null())
    return 0


@c_abi_typed_export("pcc_capi_im_dealloc", "void", ("ptr",))
def _im_dealloc(obj) -> None:
    py_gc_untrack(obj)
    _im_clear(obj)


@c_abi_typed_export("pcc_capi_im_call", "ptr", ("ptr", "ptr", "ptr"))
def _im_call(obj, args, kwargs) -> c_ptr:
    target = PyInstanceMethod_Function(obj)
    if ptr_is_null(target):
        return null()
    return PyObject_Call(target, args, kwargs)


@c_abi_typed_export("pcc_capi_im_get", "ptr", ("ptr", "ptr", "ptr"))
def _im_get(obj, receiver, owner) -> c_ptr:
    target = PyInstanceMethod_Function(obj)
    if ptr_is_null(target):
        return null()
    if ptr_is_null(receiver):
        py_incref(target)
        return target
    return PyMethod_New(target, receiver)


@c_abi_typed_export("pcc_capi_im_getattro", "ptr", ("ptr", "ptr"))
def _im_getattro(obj, key) -> c_ptr:
    name = PyUnicode_AsUTF8(key)
    if ptr_is_null(name):
        return null()
    target = PyInstanceMethod_Function(obj)
    if ptr_is_null(target):
        return null()
    if strcmp(name, cstr("__func__")) == 0:
        py_incref(target)
        return target
    if strcmp(name, cstr("__class__")) == 0 or strcmp(name, cstr("__get__")) == 0:
        return PyObject_GenericGetAttr(obj, key)
    return PyObject_GetAttr(target, key)


@c_abi_typed_export("PyInstanceMethod_New", "ptr", ("ptr",))
def PyInstanceMethod_New(func) -> c_ptr:
    if ptr_is_null(func) or PyCallable_Check(func) == 0:
        _type_error(cstr("instancemethod requires a callable"))
        return null()
    kind = global_addr("PyInstanceMethod_Type")
    if (load_i64(kind, 176) & 0x1000) == 0:  # Py_TPFLAGS_READY
        store_ptr(kind, 56, function_addr("pcc_capi_im_dealloc"))
        store_ptr(kind, 136, function_addr("pcc_capi_im_call"))
        store_ptr(kind, 152, function_addr("pcc_capi_im_getattro"))
        store_ptr(kind, 192, function_addr("pcc_capi_im_traverse"))
        store_ptr(kind, 200, function_addr("pcc_capi_im_clear"))
        store_ptr(kind, 280, function_addr("pcc_capi_im_get"))
        if PyType_Ready(kind) != 0:
            return null()
    obj = PyType_GenericAlloc(kind, 0)
    if not ptr_is_null(obj):
        pcc_gc_store_ptr(obj, ptr_add(obj, _INSTANCE_CALLABLE), pcc_capi_type_to_value(func))
    return obj


# --- the dictionary of a type ------------------------------------------


def _add(type_dict, name, value) -> int:
    """Put a NEW ``value`` under ``name`` unless the type already has one."""
    if ptr_is_null(value):
        return -1
    key = _text(name)
    if ptr_is_null(key):
        py_decref(value)
        return -1
    if py_dict_contains(type_dict, key) == 0:
        py_dict_set(type_dict, key, value)
    py_decref(key)
    py_decref(value)
    return 0


def _method_value(type_obj, method) -> c_ptr:
    if (load_i32(method, 16) & 0x0020) != 0:  # METH_STATIC
        function = pcc_capi_method_func_new(null(), method)
        if ptr_is_null(function):
            return null()
        wrapped = py_staticmethod_new(function)
        py_decref(function)
        return wrapped
    kind = global_addr("PyMethodDescr_Type")
    if (load_i32(method, 16) & 0x0010) != 0:  # METH_CLASS
        kind = global_addr("PyClassMethodDescr_Type")
    return pcc_capi_type_descriptor_new(kind, type_obj, load_ptr(method, 0), method, null())


@c_abi_typed_export("pcc_capi_type_fill_dict", "i32", ("ptr",))
def pcc_capi_type_fill_dict(type_obj) -> int:
    """CPython's type_ready_fill_dict: an entry for everything the type itself
    defines, before it inherits any slot. An entry already there wins."""
    type_dict = load_ptr(type_obj, 272)  # tp_dict
    if ptr_is_null(type_dict):
        type_dict = py_dict_new()
        if ptr_is_null(type_dict):
            return -1
        # The type object holds the only reference. It is not GC-tracked
        # memory, so the collector sees that reference as external.
        store_ptr(type_obj, 272, type_dict)
    if pcc_capi_type_add_operators(type_obj, type_dict) != 0:
        return -1
    entry = load_ptr(type_obj, 240)  # tp_methods
    while not ptr_is_null(entry) and not ptr_is_null(load_ptr(entry, 0)):
        if _add(type_dict, load_ptr(entry, 0), _method_value(type_obj, entry)) != 0:
            return -1
        entry = ptr_add(entry, 32)
    kind = global_addr("PyMemberDescr_Type")
    entry = load_ptr(type_obj, 248)  # tp_members
    while not ptr_is_null(entry) and not ptr_is_null(load_ptr(entry, 0)):
        value = pcc_capi_type_descriptor_new(kind, type_obj, load_ptr(entry, 0), entry, null())
        if _add(type_dict, load_ptr(entry, 0), value) != 0:
            return -1
        entry = ptr_add(entry, 40)
    kind = global_addr("PyGetSetDescr_Type")
    entry = load_ptr(type_obj, 256)  # tp_getset
    while not ptr_is_null(entry) and not ptr_is_null(load_ptr(entry, 0)):
        value = pcc_capi_type_descriptor_new(kind, type_obj, load_ptr(entry, 0), entry, null())
        if _add(type_dict, load_ptr(entry, 0), value) != 0:
            return -1
        entry = ptr_add(entry, 40)
    return _add(type_dict, cstr("__doc__"), _public_doc(_short_name(type_obj), load_ptr(type_obj, 184)))


# --- finding a name ----------------------------------------------------


def _names_contain(table, name) -> int:
    """Whether the space-delimited ``table`` lists ``name``."""
    length: int = strlen(name)
    at = _find_text(table, name)
    while not ptr_is_null(at):
        if load_i8(at, length) == 32 and load_i8(at, -1) == 32:
            return 1
        at = _find_text(ptr_add(at, 1), name)
    return 0


def _value_type_defines(entry, name) -> int:
    """Whether ``vars(T)`` of a builtin value type in an MRO has ``name``
    beside its slot wrappers."""
    if ptr_eq(entry, global_addr("PyUnicode_Type")):
        return _names_contain(cstr(" __format__ __getnewargs__ __sizeof__ capitalize casefold center count encode endswith expandtabs find format format_map index isalnum isalpha isascii isdecimal isdigit isidentifier islower isnumeric isprintable isspace istitle isupper join ljust lower lstrip maketrans partition removeprefix removesuffix replace rfind rindex rjust rpartition rsplit rstrip split splitlines startswith strip swapcase title translate upper zfill "), name)
    if ptr_eq(entry, global_addr("PyBytes_Type")):
        return _names_contain(cstr(" __bytes__ __getnewargs__ capitalize center count decode endswith expandtabs find fromhex hex index isalnum isalpha isascii isdigit islower isspace istitle isupper join ljust lower lstrip maketrans partition removeprefix removesuffix replace rfind rindex rjust rpartition rsplit rstrip split splitlines startswith strip swapcase title translate upper zfill "), name)
    if ptr_eq(entry, global_addr("PyFloat_Type")):
        return _names_contain(cstr(" __ceil__ __floor__ __format__ __getformat__ __getnewargs__ __round__ __trunc__ as_integer_ratio conjugate from_number fromhex hex imag is_integer real "), name)
    if ptr_eq(entry, global_addr("PyComplex_Type")):
        return _names_contain(cstr(" __complex__ __format__ __getnewargs__ conjugate from_number imag real "), name)
    return 0


def _is_value_type(entry) -> int:
    if ptr_eq(entry, global_addr("PyUnicode_Type")) or ptr_eq(entry, global_addr("PyBytes_Type")):
        return 1
    if ptr_eq(entry, global_addr("PyFloat_Type")) or ptr_eq(entry, global_addr("PyComplex_Type")):
        return 1
    return 0


@c_abi_typed_export("pcc_capi_type_own_lookup", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_type_own_lookup(entry, name, name_obj) -> c_ptr:
    """NEW value ``name`` has in one class of an MRO, or NULL.

    A builtin value type answers with the wrappers of its slots; its other
    members are read from the exact value (_value_type_defines)."""
    if pcc_capi_type_has_class(entry) == 0:
        type_dict = load_ptr(entry, 272)  # tp_dict
        if ptr_is_null(type_dict):
            return null()
        return py_dict_get(type_dict, name_obj)
    if _is_value_type(entry) != 0:
        type_dict = load_ptr(entry, 272)
        if ptr_is_null(type_dict):
            type_dict = py_dict_new()
            if ptr_is_null(type_dict) or pcc_capi_type_add_operators(entry, type_dict) != 0:
                return null()
            store_ptr(entry, 272, type_dict)
        return py_dict_get(type_dict, name_obj)
    cls = pcc_capi_type_to_class(entry)
    if ptr_is_null(cls):
        return null()
    value = py_class_own_attribute(cls, name)
    py_decref(cls)
    return value


@c_abi_typed_export("pcc_capi_type_lookup", "ptr", ("ptr", "ptr", "i64", "ptr"))
def pcc_capi_type_lookup(type_obj, name_obj, start: int, value_type) -> c_ptr:
    """NEW value of a name in the MRO of ``type_obj`` from entry ``start`` on
    (_PyType_Lookup); NULL without an exception when no class has it.

    ``value_type`` receives the token of a builtin value type (str for
    ``np.str_``) whose method is the answer: the caller reads it from the
    exact value."""
    store_ptr(value_type, 0, null())
    name = py_str_utf8(name_obj)
    index: int = start
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            return null()
        value = pcc_capi_type_own_lookup(entry, name, name_obj)
        if not ptr_is_null(value) or py_err_occurred() != 0:
            return value
        if _value_type_defines(entry, name) != 0:
            store_ptr(value_type, 0, entry)
            return null()
        index += 1
    return null()


@c_abi_typed_export("_PyType_Lookup", "ptr", ("ptr", "ptr"))
def _PyType_Lookup(type_obj, name_obj) -> c_ptr:
    """Borrow the raw member retained by the defining class, without binding it.

    The MRO walk takes a temporary reference. Only entries held in a
    namespace or method table can be borrowed, never a bound method made
    by reading an attribute from a value. Preserve the caller's error.
    """
    if ptr_is_null(type_obj) or ptr_is_null(name_obj) or is_tagged_int(name_obj):
        return null()
    raised = PyErr_GetRaisedException()
    result = null()
    name = py_str_utf8(name_obj)
    # The class method table uses C strings. Do not alias a shorter name.
    if not ptr_is_null(name) and strlen(name) == py_str_byte_len(name_obj):
        value_type = stack_alloc(8)
        member = pcc_capi_type_lookup(type_obj, name_obj, 0, value_type)
        if not ptr_is_null(member):
            result = pcc_capi_class_to_type(member)
            if not is_tagged_int(member):
                py_decref(member)
    PyErr_SetRaisedException(raised)
    return result


@c_abi_typed_export("pcc_capi_value_is_data_descriptor", "i64", ("ptr",))
def pcc_capi_value_is_data_descriptor(value) -> int:
    if ptr_is_null(value) or is_tagged_int(value):
        return 0
    kind = pcc_capi_cext_type_for_object(value)
    if ptr_is_null(kind):
        return py_descriptor_is_data(value)
    if ptr_is_null(load_ptr(kind, 288)):  # tp_descr_set
        return 0
    return 1


@c_abi_typed_export("pcc_capi_value_descr_get", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_value_descr_get(value, obj, owner) -> c_ptr:
    """NEW result of reading a class attribute through ``obj``, or through
    ``owner`` when ``obj`` is NULL."""
    if ptr_is_null(value) or is_tagged_int(value):
        return value
    kind = pcc_capi_cext_type_for_object(value)
    if ptr_is_null(kind):
        return py_descriptor_get(value, pcc_capi_type_to_value(obj), pcc_capi_type_to_value(owner))
    getter = load_ptr(kind, 280)  # tp_descr_get
    if ptr_is_null(getter):
        py_incref(value)
        return value
    result = pcc_extension_call_ptr3(getter, value, pcc_capi_class_to_type(obj), pcc_capi_class_to_type(owner))
    if ptr_is_null(result):
        py_runtime_error_if_unset(
            cstr("C extension tp_descr_get"),
            cstr("tp_descr_get returned NULL without setting an exception"),
        )
    return pcc_capi_type_to_value_new(result)


@c_abi_typed_export("pcc_capi_value_descr_set", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_value_descr_set(descriptor, obj, value) -> int:
    """Store through a data descriptor; ``value`` NULL deletes."""
    kind = pcc_capi_cext_type_for_object(descriptor)
    if ptr_is_null(kind):
        if py_descriptor_set(descriptor, pcc_capi_type_to_value(obj), pcc_capi_type_to_value(value)) != 0:
            return -1
        return 0
    return _signed_i32(pcc_extension_call_i64_ptr3(
        load_ptr(kind, 288), descriptor, pcc_capi_class_to_type(obj), pcc_capi_class_to_type(value)))


@c_abi_typed_export("pcc_capi_special_bound", "ptr", ("ptr", "ptr"))
def pcc_capi_special_bound(o, name) -> c_ptr:
    """NEW special method ``name`` of the C object's type, bound to ``o``; the
    instance's own attributes do not count. NULL without an exception when
    only object defines it."""
    type_object = pcc_capi_type(o)
    if ptr_is_null(type_object):
        return null()
    name_obj = PyUnicode_FromString(name)
    if ptr_is_null(name_obj):
        return null()
    value_type = stack_alloc(8)
    found = pcc_capi_type_lookup(type_object, name_obj, 0, value_type)
    py_decref(name_obj)
    if not ptr_is_null(found):
        result = pcc_capi_value_descr_get(found, o, type_object)
        if not is_tagged_int(found):
            py_decref(found)
        return result
    if py_err_occurred() != 0 or ptr_is_null(load_ptr(value_type, 0)):
        return null()
    return pcc_capi_value_type_getattr(load_ptr(value_type, 0), o, name)


@c_abi_typed_export("pcc_capi_special_state", "i64", ("ptr", "ptr"))
def pcc_capi_special_state(o, name) -> int:
    """Whether the type of a C object has the special method ``name``: 0
    absent, 1 present, 2 present and None. Nothing is bound, and an
    exception that is set stays set."""
    type_object = pcc_capi_type(o)
    if ptr_is_null(type_object):
        return 0
    raised = PyErr_GetRaisedException()
    state: int = 0
    name_obj = PyUnicode_FromString(name)
    if not ptr_is_null(name_obj):
        value_type = stack_alloc(8)
        found = pcc_capi_type_lookup(type_object, name_obj, 0, value_type)
        py_decref(name_obj)
        if ptr_is_null(found):
            state = 0 if ptr_is_null(load_ptr(value_type, 0)) else 1
        else:
            state = 2 if ptr_eq(found, global_load_ptr("py_None")) else 1
            if not is_tagged_int(found):
                py_decref(found)
    PyErr_SetRaisedException(raised)
    return state


@c_abi_typed_export("pcc_capi_super_start", "ptr", ("ptr", "ptr"))
def pcc_capi_super_start(receiver, from_type) -> c_ptr:
    """BORROW the C type ``super(from_type, receiver)`` searches from; NULL
    when the receiver has nothing to do with one (CPython's supercheck)."""
    if ptr_is_null(receiver) or is_tagged_int(receiver) or ptr_is_null(from_type) or is_tagged_int(from_type):
        return null()
    after = pcc_capi_class_to_type(from_type)
    if pcc_capi_is_type_object(after) == 0:
        return null()
    if pcc_capi_is_type_object(receiver) != 0 and pcc_capi_type_derives(receiver, after) != 0:
        return receiver
    kind = pcc_capi_type(receiver)
    if ptr_is_null(kind) or pcc_capi_type_has_class(kind) != 0:
        return null()
    if pcc_capi_type_derives(kind, after) != 0:
        return kind
    return null()


@c_abi_typed_export("pcc_capi_super_getattr", "ptr", ("ptr", "ptr", "ptr", "ptr"))
def pcc_capi_super_getattr(start_type, from_type, receiver, name) -> c_ptr:
    """``super(from_type, receiver).name`` when ``start_type``, the type the
    search starts from, is a C type. NULL without an exception when nothing
    after ``from_type`` in its MRO has the name."""
    after = pcc_capi_class_to_type(from_type)
    index: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(start_type, index)
        if ptr_is_null(entry) or ptr_eq(entry, after):
            break
        index += 1
    name_obj = _text(name)
    if ptr_is_null(name_obj):
        return null()
    value_type = stack_alloc(8)
    found = pcc_capi_type_lookup(start_type, name_obj, index + 1, value_type)
    py_decref(name_obj)
    obj = receiver
    if ptr_eq(receiver, start_type):
        obj = null()
    if ptr_is_null(found):
        if ptr_is_null(load_ptr(value_type, 0)):
            return null()
        return pcc_capi_value_type_getattr(load_ptr(value_type, 0), obj, name)
    result = pcc_capi_value_descr_get(found, obj, start_type)
    py_decref(found)
    return result


@c_abi_typed_export("pcc_capi_value_type_getattr", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_value_type_getattr(token, obj, name) -> c_ptr:
    """A builtin value type's attribute for a C subtype: read from the exact
    value ``obj`` stands for, or from the class when ``obj`` is NULL. A method
    of float or complex is bound to ``obj``, whose type its errors name."""
    if ptr_is_null(obj):
        source = pcc_capi_type_to_class(token)
    else:
        source = pcc_capi_builtin_value(obj)
    if ptr_is_null(source):
        return null()
    result = py_obj_getattr(source, name)
    if is_tagged_int(source):
        return result
    if not ptr_is_null(result) and not ptr_is_null(obj):
        tag: int = load_i32(source, 8)
        if tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX:
            method = py_builtin_method_for_call(source, name)
            if not ptr_is_null(method):
                py_decref(result)
                result = py_instance_bind_method(method, obj, name)
                py_decref(method)
    py_decref(source)
    return result


# --- attributes of a type ----------------------------------------------


@c_abi_typed_export("pcc_capi_type_object_getattr", "ptr", ("ptr", "ptr"))
def pcc_capi_type_object_getattr(type_object, name) -> c_ptr:
    """``cls.name`` for a C type object, or NULL without an exception when
    cls is not one (the caller tries its other owners).  A metatype that
    defines its own tp_getattro answers for its classes, as type(cls)'s
    tp_getattro does in CPython."""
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
    name_obj = _text(name)
    if ptr_is_null(name_obj):
        return null()
    meta = load_ptr(type_object, 16)  # ob_type
    if not ptr_is_null(meta):
        getattro = load_ptr(meta, 152)  # tp_getattro
        generic = load_ptr(global_addr("PyType_Type"), 152)
        if not ptr_is_null(getattro) and not ptr_eq(getattro, generic):
            result = pcc_extension_call_ptr2(getattro, type_object, name_obj)
            py_decref(name_obj)
            if ptr_is_null(result) and py_err_occurred() == 0:
                py_runtime_error_if_unset(
                    cstr("C extension metatype tp_getattro"),
                    cstr("tp_getattro returned NULL without setting an exception"),
                )
            return pcc_capi_type_to_value_new(result)
    result = pcc_capi_type_getattro(type_object, name_obj)
    py_decref(name_obj)
    return pcc_capi_type_to_value_new(result)


@c_abi_typed_export("pcc_capi_type_getattro", "ptr", ("ptr", "ptr"))
def pcc_capi_type_getattro(type_object, name_obj) -> c_ptr:
    """type's tp_getattro: the lookup a metatype's own tp_getattro defers to
    (upb's MessageMeta calls it first).  AttributeError when nothing has the
    name."""
    name = PyUnicode_AsUTF8(name_obj)
    if ptr_is_null(name):
        return null()
    result = _type_generic_getattr(type_object, name, name_obj)
    if ptr_is_null(result) and py_err_occurred() == 0:
        pcc_capi_raise_joined(
            6, cstr("type object '"), load_ptr(type_object, 32), cstr("' has no attribute '"),
            name, cstr("'"),
        )
    return pcc_capi_class_to_type_new(result)


def _metatype_lookup(meta, name_obj) -> c_ptr:
    """NEW value of a name in the C classes of a metatype's MRO, before type."""
    index: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(meta, index)
        if ptr_is_null(entry) or ptr_eq(entry, global_addr("PyType_Type")):
            return null()
        if pcc_capi_type_has_class(entry) == 0 and not ptr_is_null(load_ptr(entry, 272)):
            value = py_dict_get(load_ptr(entry, 272), name_obj)
            if not ptr_is_null(value):
                return value
        index += 1
    return null()


def _read_only_type_name(name) -> int:
    """Whether ``name`` is an attribute type computes and nobody may set."""
    return _names_contain(cstr(" __base__ __basicsize__ __dict__ __dictoffset__ __flags__ __itemsize__ __mro__ __weakrefoffset__ "), name)


@c_abi_typed_export("pcc_capi_metatype_setattr", "i32", ("ptr", "ptr", "ptr", "ptr"))
def pcc_capi_metatype_setattr(type_object, name_obj, value, handled) -> int:
    """Store through a data descriptor of the metatype. ``*handled`` stays 0
    when the attribute belongs in the type's own dictionary."""
    meta = load_ptr(type_object, 16)  # ob_type
    if not ptr_is_null(meta) and not ptr_eq(meta, global_addr("PyType_Type")):
        found = _metatype_lookup(meta, name_obj)
        if pcc_capi_value_is_data_descriptor(found) != 0:
            store_i64(handled, 0, 1)
            status: int = pcc_capi_value_descr_set(found, type_object, value)
            py_decref(found)
            return status
        if not ptr_is_null(found) and not is_tagged_int(found):
            py_decref(found)
    if _read_only_type_name(PyUnicode_AsUTF8(name_obj)) != 0:
        store_i64(handled, 0, 1)
        py_raise_owned(py_exc_new(6, cstr("readonly attribute")))  # PY_EXC_ATTRIBUTEERROR
        return -1
    return 0


def _type_generic_getattr(type_object, name, name_obj) -> c_ptr:
    """type_getattro: the metatype's data descriptors, the MRO of the type
    itself, then the rest of the metatype."""
    meta = load_ptr(type_object, 16)  # ob_type
    from_meta = null()
    if not ptr_is_null(meta) and not ptr_eq(meta, global_addr("PyType_Type")):
        from_meta = _metatype_lookup(meta, name_obj)
        if pcc_capi_value_is_data_descriptor(from_meta) != 0:
            result = pcc_capi_value_descr_get(from_meta, type_object, meta)
            py_decref(from_meta)
            return result
    result = null()
    if load_i8(name, 0) == 95 and load_i8(name, 1) == 95:
        result = _type_data_getattr(type_object, name)
    if ptr_is_null(result) and py_err_occurred() == 0:
        value_type = stack_alloc(8)
        found = pcc_capi_type_lookup(type_object, name_obj, 0, value_type)
        if not ptr_is_null(found):
            result = pcc_capi_value_descr_get(found, null(), type_object)
            py_decref(found)
        elif not ptr_is_null(load_ptr(value_type, 0)):
            result = pcc_capi_value_type_getattr(load_ptr(value_type, 0), null(), name)
    if ptr_is_null(result) and py_err_occurred() == 0:
        if not ptr_is_null(from_meta):
            result = pcc_capi_value_descr_get(from_meta, type_object, meta)
        else:
            result = pcc_capi_type_member(type_object, name)
    if not ptr_is_null(from_meta):
        py_decref(from_meta)
    return result


def _own_dict_get(type_object, name) -> c_ptr:
    type_dict = load_ptr(type_object, 272)  # tp_dict
    if ptr_is_null(type_dict):
        return null()
    key = _text(name)
    if ptr_is_null(key):
        return null()
    value = py_dict_get(type_dict, key)
    py_decref(key)
    return value


def _type_data_getattr(type_object, name) -> c_ptr:
    """The data descriptors of type itself, or NULL."""
    struct_value = _type_struct_getattr(type_object, name)
    if not ptr_is_null(struct_value):
        return struct_value
    if strcmp(name, cstr("__name__")) == 0:
        return _text(_short_name(type_object))
    if strcmp(name, cstr("__qualname__")) == 0:
        if (load_i64(type_object, 176) & 0x200) != 0:  # Py_TPFLAGS_HEAPTYPE
            own = load_ptr(type_object, 872)  # ht_qualname
            if not ptr_is_null(own):
                py_incref(own)
                return own
        return _text(_short_name(type_object))
    if strcmp(name, cstr("__module__")) == 0:
        own = _own_dict_get(type_object, name)
        if not ptr_is_null(own) or py_err_occurred() != 0:
            return own
        qualified = _type_name(type_object)
        end: int = _strrchr_dot(qualified)
        if end < 0:
            if (load_i64(type_object, 176) & 0x200) != 0:  # Py_TPFLAGS_HEAPTYPE
                py_raise_owned(py_exc_new(6, cstr("__module__")))
                return null()
            return _text(cstr("builtins"))
        return py_str_new(qualified, end)
    if strcmp(name, cstr("__doc__")) == 0:
        doc = load_ptr(type_object, 184)  # tp_doc
        if (load_i64(type_object, 176) & 0x200) == 0 and not ptr_is_null(doc):
            # An extension may install a static type's docstring later.
            return _public_doc(_short_name(type_object), doc)
        own = _own_dict_get(type_object, name)
        if ptr_is_null(own):
            if py_err_occurred() != 0:
                return null()
            return _none()
        shown = pcc_capi_value_descr_get(own, null(), type_object)
        py_decref(own)
        return shown
    if strcmp(name, cstr("__text_signature__")) == 0:
        return _text_signature(_short_name(type_object), load_ptr(type_object, 184), 0)
    if strcmp(name, cstr("__mro__")) == 0:
        return pcc_capi_type_mro_classes(type_object)
    if strcmp(name, cstr("__bases__")) == 0:
        return pcc_capi_type_bases_classes(type_object)
    if strcmp(name, cstr("__base__")) == 0:
        return pcc_capi_type_base_class(type_object)
    if strcmp(name, cstr("__dict__")) == 0:
        return PyDictProxy_New(load_ptr(type_object, 272))
    if strcmp(name, cstr("__class__")) == 0:
        return py_type_builtin(type_object)
    return null()


def _type_struct_getattr(type_object, name) -> c_ptr:
    """The attributes a type answers from its struct alone, or NULL."""
    if strcmp(name, cstr("__flags__")) == 0:
        return PyLong_FromUnsignedLong(PyType_GetFlags(type_object))
    if strcmp(name, cstr("__basicsize__")) == 0:
        return py_int_from_i64(load_i64(type_object, 40))
    if strcmp(name, cstr("__itemsize__")) == 0:
        return py_int_from_i64(load_i64(type_object, 48))
    if strcmp(name, cstr("__weakrefoffset__")) == 0:
        return py_int_from_i64(load_i64(type_object, 216))
    if strcmp(name, cstr("__dictoffset__")) == 0:
        return py_int_from_i64(load_i64(type_object, 296))
    return null()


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


# --- names and repr of a type ------------------------------------------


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
        if not ptr_is_null(tp_repr) and not ptr_eq(tp_repr, load_ptr(global_addr("PyBaseObject_Type"), 96)):
            return pcc_extension_call_ptr1(tp_repr, type_object)
    return _type_display_text(type_object, cstr("<class '"), 8, cstr("'>"), 2, 0, 46)


@c_abi_typed_export("pcc_capi_cext_object_type_name", "ptr", ("ptr",))
def pcc_capi_cext_object_type_name(o) -> c_ptr:
    """NEW str ``module.qualname`` of a C-extension object's type, as
    object.__repr__ names it, the module left out when it is builtins. NULL
    when o is not a C-extension object."""
    type_object = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_object):
        return null()
    return _type_display_text(type_object, cstr(""), 0, cstr(""), 0, 0, 46)


@c_abi_typed_export("PyType_GetName", "ptr", ("ptr",))
def PyType_GetName(type_object) -> c_ptr:
    return pcc_capi_type_object_getattr(type_object, cstr("__name__"))


@c_abi_typed_export("PyType_GetQualName", "ptr", ("ptr",))
def PyType_GetQualName(type_object) -> c_ptr:
    return pcc_capi_type_object_getattr(type_object, cstr("__qualname__"))


@c_abi_typed_export("PyType_GetModuleName", "ptr", ("ptr",))
def PyType_GetModuleName(type_object) -> c_ptr:
    return pcc_capi_type_object_getattr(type_object, cstr("__module__"))


@c_abi_typed_export("PyType_GetFullyQualifiedName", "ptr", ("ptr",))
def PyType_GetFullyQualifiedName(type_object) -> c_ptr:
    return _type_display_text(type_object, cstr(""), 0, cstr(""), 0, 1, 46)


@c_abi_typed_export("PyType_GetDict", "ptr", ("ptr",))
def PyType_GetDict(type_object) -> c_ptr:
    """NEW reference to what the type itself defines, as a dict to read: that
    of a C type, or a copy for a class or a builtin type, which hold theirs in
    other ways."""
    type_dict = load_ptr(type_object, 272)  # tp_dict
    if not ptr_is_null(type_dict) and pcc_capi_type_has_class(type_object) == 0:
        py_incref(type_dict)
        return type_dict
    namespace = py_obj_getattr(pcc_capi_type_to_value(type_object), cstr("__dict__"))
    if ptr_is_null(namespace):
        return null()
    copied = py_dict_new()
    if not ptr_is_null(copied) and PyDict_Update(copied, namespace) != 0:
        py_decref(copied)
        copied = null()
    py_decref(namespace)
    return copied


@c_abi_typed_export("pcc_capi_type_name_with_colon", "ptr", ("ptr",))
def pcc_capi_type_name_with_colon(type_object) -> c_ptr:
    """PyType_GetFullyQualifiedName with ``module:qualname``, for %#N."""
    return _type_display_text(type_object, cstr(""), 0, cstr(""), 0, 1, 58)


def _type_display_text(type_object, prefix, prefix_length: int, suffix, suffix_length: int,
                       qualified_api: int, separator: int) -> c_ptr:
    """NEW str prefix + ``module.qualname`` + suffix for a C type, with the
    byte ``separator`` for the dot; the module is left out when it is
    builtins."""
    if qualified_api:
        qualname = pcc_capi_type_object_getattr(type_object, cstr("__qualname__"))
        module = pcc_capi_type_object_getattr(type_object, cstr("__module__"))
    else:
        qualname = _type_data_getattr(type_object, cstr("__qualname__"))
        module = _type_data_getattr(type_object, cstr("__module__"))
    if ptr_is_null(module):
        py_clear_exception()
    if ptr_is_null(qualname):
        if not ptr_is_null(module):
            py_decref(module)
        return null()
    qualname_text = PyUnicode_AsUTF8(qualname)
    module_text = null()
    if not ptr_is_null(module) and not is_tagged_int(module) and load_i32(module, 8) == PY_TYPE_STR:
        module_text = PyUnicode_AsUTF8(module)
        if not ptr_is_null(module_text):
            if strcmp(module_text, cstr("builtins")) == 0 or (qualified_api and strcmp(module_text, cstr("__main__")) == 0):
                module_text = null()
    if ptr_is_null(qualname_text):
        py_decref(qualname)
        if not ptr_is_null(module):
            py_decref(module)
        return null()
    qualname_length: int = strlen(qualname_text)
    module_length: int = 0
    if not ptr_is_null(module_text):
        module_length = strlen(module_text) + 1
    buffer = malloc_c(prefix_length + module_length + qualname_length + suffix_length)
    result = null()
    if not ptr_is_null(buffer):
        at: int = _copy_text(buffer, 0, prefix, prefix_length)
        if not ptr_is_null(module_text):
            at = _copy_text(buffer, at, module_text, module_length - 1)
            store_i8(buffer, at, separator)
            at += 1
        at = _copy_text(buffer, at, qualname_text, qualname_length)
        at = _copy_text(buffer, at, suffix, suffix_length)
        result = py_str_new(buffer, at)
        free_c(buffer)
    py_decref(qualname)
    if not ptr_is_null(module):
        py_decref(module)
    return result
