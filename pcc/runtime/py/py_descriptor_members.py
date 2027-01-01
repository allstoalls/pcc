"""The members of property, staticmethod and classmethod for the classes
derived from them.

An instance of such a class keeps a builtin descriptor in its payload slot, as
an int subclass keeps its int. ``__init__`` makes that descriptor and the other
members act on it, so a class that overrides one member reaches the builtin's
with super(). They are native namespaces 14 to 16 of py_class_members. A member
takes an exact property, staticmethod or classmethod as well.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_FLAG_PROPERTY_GETTER_DOC, PY_TYPE_CEXT_TAG_BASE, PY_TYPE_CLASS,
    PY_TYPE_CLASSMETHOD, PY_TYPE_INSTANCE, PY_TYPE_PROPERTY, PY_TYPE_STATICMETHOD,
    PY_TYPE_USER_CLASS_START,
    PYCLASSMETHODOBJECT_FUNC_OFFSET, PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET, PYPROPERTYOBJECT_FDEL_OFFSET, PYPROPERTYOBJECT_FGET_OFFSET,
    PYPROPERTYOBJECT_FSET_OFFSET, PYPROPERTYOBJECT_SIZE,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_rmw_i32, cstr, global_load_ptr, is_tagged_int, load_i32, load_i8, load_ptr, null, ptr_add, ptr_eq,
    ptr_is_null, ptr_diff, stack_alloc, store_ptr, strlen,
)

pcc_class_has_container_base = extern("pcc_class_has_container_base", (c_ptr, c_int64), c_int64)
pcc_capi_property_payload_slot = extern("pcc_capi_property_payload_slot", (c_ptr,), c_ptr)
pcc_class_instance_builtin_payload_slot = extern(
    "pcc_class_instance_builtin_payload_slot", (c_ptr, c_ptr), c_ptr)
pcc_class_member_decimal = extern("pcc_class_member_decimal", (c_ptr, c_int64), c_ptr)
pcc_class_names_contain = extern("pcc_class_names_contain", (c_ptr, c_ptr), c_int64)
pcc_class_new_receiver_error = extern(
    "pcc_class_new_receiver_error", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_class_property_raise_missing = extern(
    "pcc_class_property_raise_missing", (c_ptr, c_ptr, c_ptr), c_void)
pcc_class_super_raise_message = extern(
    "pcc_class_super_raise_message", (c_int64, c_ptr, c_int64), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_field_ptr_if_empty = extern(
    "pcc_gc_store_field_ptr_if_empty", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_class_instance_field_load = extern(
    "pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int64)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_descriptor_get = extern("py_descriptor_get", (c_ptr, c_ptr, c_ptr), c_ptr)
py_descriptor_set = extern("py_descriptor_set", (c_ptr, c_ptr, c_ptr), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_property_doc = extern("py_property_doc", (c_ptr,), c_ptr)
py_property_new = extern("py_property_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_property_set_doc = extern("py_property_set_doc", (c_ptr, c_ptr), c_void)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)

_TYPE_ERROR = 3
_ATTRIBUTE_ERROR = 6
_RUNTIME_ERROR = 7


@c_abi_export("pcc_descriptor_namespace_names")
def pcc_descriptor_namespace_names(tag: int):
    """The names that the builtin class answers for its subclasses: members
    and the attributes that py_slot_members describes."""
    if tag == PY_TYPE_PROPERTY:
        return cstr(" __init__ __get__ __set__ __delete__ __set_name__ getter setter deleter fget fset fdel __name__ __isabstractmethod__ ")
    if tag == PY_TYPE_STATICMETHOD:
        return cstr(" __init__ __get__ __call__ __repr__ __func__ __wrapped__ __isabstractmethod__ __annotations__ __annotate__ ")
    return cstr(" __init__ __get__ __repr__ __func__ __wrapped__ __isabstractmethod__ __annotations__ __annotate__ ")


@c_abi_export("pcc_descriptor_is_attribute")
def pcc_descriptor_is_attribute(name) -> int:
    """Whether ``name`` is one of the attributes, which are no functions."""
    return pcc_class_names_contain(
        cstr(" fget fset fdel __name__ __func__ __wrapped__ __isabstractmethod__ __annotations__ __annotate__ "), name)


def _owner_name(tag: int):
    if tag == PY_TYPE_PROPERTY:
        return cstr("property")
    if tag == PY_TYPE_STATICMETHOD:
        return cstr("staticmethod")
    return cstr("classmethod")


def _payload_slot(value, tag: int):
    """Where an instance of a subclass keeps its descriptor, or NULL."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return null()
    own: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if own >= PY_TYPE_CEXT_TAG_BASE and tag == PY_TYPE_PROPERTY:
        return pcc_capi_property_payload_slot(value)
    if own != PY_TYPE_INSTANCE and (own < PY_TYPE_USER_CLASS_START or own >= PY_TYPE_CEXT_TAG_BASE):
        return null()
    out = stack_alloc(C_POINTER_SIZE)
    if pcc_class_instance_field_load(value, PYINSTANCEOBJECT_CLS_OFFSET, out) != 0:
        return null()
    cls = load_ptr(out, 0)
    slot = null()
    if ptr_is_null(cls) == 0 and pcc_class_has_container_base(cls, tag) != 0:
        slot = pcc_class_instance_builtin_payload_slot(value, cls)
    py_decref(cls)
    return slot


def _is_exact(value, tag: int) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    return 1 if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == tag else 0


def _load_held(value, slot):
    """A retained snapshot of the descriptor payload, not a borrowed edge."""
    out = stack_alloc(C_POINTER_SIZE)
    if pcc_class_instance_field_load(value, ptr_diff(slot, value), out) != 0:
        return null()
    return load_ptr(out, 0)


@c_abi_export("pcc_descriptor_owned")
def pcc_descriptor_owned(value, tag: int):
    """NEW reference to an exact descriptor or a subclass's current payload.

    Keep the snapshot across calls that can replace the receiver's payload.
    An uninitialized property installs at most one empty descriptor.
    """
    if _is_exact(value, tag) != 0:
        py_incref(value)
        return value
    slot = _payload_slot(value, tag)
    if ptr_is_null(slot) != 0:
        return null()
    held = _load_held(value, slot)
    if ptr_is_null(held) == 0:
        return held
    # Made by __new__ alone. A property then has no accessors.
    if tag == PY_TYPE_PROPERTY:
        empty = py_property_new(null(), null(), null())
        if ptr_is_null(empty) != 0:
            return null()
        # A concurrent __init__ may already have supplied a descriptor.
        # Never replace that descriptor with the lazy empty value.
        if pcc_gc_store_field_ptr_if_empty(value, slot, empty) != 0:
            return empty
        py_decref(empty)
        return _load_held(value, slot)
    message = cstr("uninitialized classmethod object")
    if tag == PY_TYPE_STATICMETHOD:
        message = cstr("uninitialized staticmethod object")
    py_raise_owned(py_exc_new(_RUNTIME_ERROR, message))
    return null()


@c_abi_export("pcc_descriptor_behind_owned")
def pcc_descriptor_behind_owned(owner, value):
    """NEW reference to what a builtin attribute acts on."""
    tag: int = py_builtin_type_class_tag(owner)
    if tag == PY_TYPE_PROPERTY or tag == PY_TYPE_STATICMETHOD or tag == PY_TYPE_CLASSMETHOD:
        return pcc_descriptor_owned(value, tag)
    py_incref(value)
    return value


def _none():
    value = global_load_ptr("py_None")
    py_incref(value)
    return value


def _init_property_doc(receiver, held) -> int:
    """The doc of a property subclass is an attribute of the instance: the
    class's own __doc__ would hide the builtin's. -1 with an exception."""
    doc = py_property_doc(held)
    if ptr_is_null(doc) != 0:
        return -1
    py_property_set_doc(held, null())
    status: int = py_obj_setattr(receiver, cstr("__doc__"), doc)
    py_decref(doc)
    if status == 0 and py_err_occurred() == 0:
        return 0
    from_getter: int = load_i32(held, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_PROPERTY_GETTER_DOC
    if from_getter == 0 and py_exc_matches(py_current_exception(), py_exc_builtin_class(_ATTRIBUTE_ERROR)) != 0:
        py_clear_exception()
        return 0
    return -1


def _copy_function_attribute(receiver, function, name) -> int:
    value = py_obj_getattr_maybe(function, name)
    if ptr_is_null(value) != 0:
        return 0 if py_err_occurred() == 0 else -1
    status: int = py_obj_setattr(receiver, name, value)
    py_decref(value)
    return 0 if status == 0 and py_err_occurred() == 0 else -1


def _name_after(receiver, held) -> int:
    """Give an instance of a classmethod or staticmethod subclass the names
    and the doc of its function; -1 with an exception."""
    function = py_obj_getattr(held, cstr("__func__"))
    if ptr_is_null(function) != 0:
        return -1
    status: int = _copy_function_attribute(receiver, function, cstr("__module__"))
    if status == 0:
        status = _copy_function_attribute(receiver, function, cstr("__name__"))
    if status == 0:
        status = _copy_function_attribute(receiver, function, cstr("__qualname__"))
    if status == 0:
        status = _copy_function_attribute(receiver, function, cstr("__doc__"))
    py_decref(function)
    return status


def _replace(receiver, made, tag: int) -> None:
    """``__init__`` of an existing descriptor: take over what ``made`` has."""
    if tag != PY_TYPE_PROPERTY:
        # Both keep their function at the same place.
        pcc_gc_store_field_ptr(receiver, ptr_add(receiver, PYCLASSMETHODOBJECT_FUNC_OFFSET),
                               pcc_gc_load_ptr(made, ptr_add(made, PYCLASSMETHODOBJECT_FUNC_OFFSET)))
        return
    offset: int = PYPROPERTYOBJECT_FGET_OFFSET
    while offset < PYPROPERTYOBJECT_SIZE:
        pcc_gc_store_field_ptr(receiver, ptr_add(receiver, offset),
                               pcc_gc_load_ptr(made, ptr_add(made, offset)))
        offset = offset + C_POINTER_SIZE
    atomic_rmw_i32("and", receiver, PYOBJECTHEADER_FLAGS_OFFSET, ~PY_FLAG_PROPERTY_GETTER_DOC, "relaxed")
    from_getter: int = load_i32(made, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_PROPERTY_GETTER_DOC
    atomic_rmw_i32("or", receiver, PYOBJECTHEADER_FLAGS_OFFSET, from_getter, "relaxed")


def _init(receiver, tag: int, arguments, keywords) -> int:
    """``__init__(receiver, *arguments, **keywords)``; -1 with an exception."""
    made = py_obj_call(py_builtin_type_for_tag(tag), arguments, keywords)
    if ptr_is_null(made) != 0:
        return -1
    status: int = 0
    if _is_exact(receiver, tag) != 0:
        _replace(receiver, made, tag)
    else:
        slot = _payload_slot(receiver, tag)
        if ptr_is_null(slot) != 0:
            py_decref(made)
            return -1
        pcc_gc_store_field_ptr(receiver, slot, made)
        status = _init_property_doc(receiver, made) if tag == PY_TYPE_PROPERTY else _name_after(receiver, made)
    py_decref(made)
    return status


@c_abi_export("pcc_descriptor_property_init")
def pcc_descriptor_property_init(receiver, arguments, keywords) -> int:
    if ptr_is_null(keywords):
        keywords = global_load_ptr("py_None")
    return _init(receiver, PY_TYPE_PROPERTY, arguments, keywords)


def _new(cls, tag: int, arguments, keywords):
    """``__new__(cls, *arguments, **keywords)``. A property takes its
    accessors in __init__; the other two need their function here."""
    if py_builtin_type_class_tag(cls) == tag:
        if tag == PY_TYPE_PROPERTY:
            return py_property_new(null(), null(), null())
        return py_obj_call(cls, arguments, keywords)
    instance = py_instance_new(cls)
    if ptr_is_null(instance) == 0 and tag != PY_TYPE_PROPERTY and _init(instance, tag, arguments, keywords) != 0:
        py_decref(instance)
        return null()
    return instance


@c_abi_export("pcc_descriptor_new")
def pcc_descriptor_new(tag: int, args: c_ptr):
    """The body of ``property.__new__`` and the two others: ``args`` holds the
    class, the positional arguments and the keywords."""
    cls = py_tuple_get(args, 0)
    positional = py_tuple_get(args, 1)
    keywords = py_tuple_get(args, 2)
    result = null()
    is_class: int = _is_exact(cls, PY_TYPE_CLASS)
    if is_class == 0:
        pcc_class_new_receiver_error(_owner_name(tag), cls, 0)
    elif py_builtin_type_class_tag(cls) != tag and pcc_class_has_container_base(cls, tag) == 0:
        pcc_class_new_receiver_error(_owner_name(tag), cls, 1)
    else:
        result = _new(cls, tag, positional, keywords)
    py_decref(keywords)
    py_decref(positional)
    py_decref(cls)
    return result


@c_abi_export("pcc_descriptor_subclass_new")
def pcc_descriptor_subclass_new(cls, args, kwargs):
    """``cls(*args, **kwargs)`` before ``__init__``, for a class derived from
    staticmethod or classmethod without a ``__new__`` of its own; ``args`` and
    ``kwargs`` may be NULL. NULL without an exception for any other class."""
    tag: int = PY_TYPE_CLASSMETHOD
    if pcc_class_has_container_base(cls, tag) == 0:
        tag = PY_TYPE_STATICMETHOD
        if pcc_class_has_container_base(cls, tag) == 0:
            return null()
    if ptr_is_null(args) == 0:
        return _new(cls, tag, args, kwargs)
    empty = py_tuple_new(0)
    result = _new(cls, tag, empty, kwargs)
    py_decref(empty)
    return result


def _accessor_missing(receiver, held, instance, accessor: int) -> int:
    """1 with CPython's AttributeError when a property has no getter (0),
    setter (1) or deleter (2). The error names the attribute that holds
    ``receiver``, so the property behind it cannot raise it."""
    if _is_exact(held, PY_TYPE_PROPERTY) == 0:
        return 0
    offset: int = PYPROPERTYOBJECT_FGET_OFFSET
    tail = cstr(" object has no getter")
    if accessor == 1:
        offset = PYPROPERTYOBJECT_FSET_OFFSET
        tail = cstr(" object has no setter")
    elif accessor == 2:
        offset = PYPROPERTYOBJECT_FDEL_OFFSET
        tail = cstr(" object has no deleter")
    if ptr_is_null(pcc_gc_load_ptr(held, ptr_add(held, offset))) == 0:
        return 0
    pcc_class_property_raise_missing(receiver, instance, tail)
    return 1


def _get(receiver, held, arguments):
    """``__get__(instance, owner=None)``."""
    given: int = py_tuple_len(arguments)
    none = global_load_ptr("py_None")
    if given < 1:
        py_raise_owned(py_exc_new(_TYPE_ERROR, cstr("__get__ expected at least 1 argument, got 0")))
        return null()
    if given > 2:
        parts = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("__get__ expected at most 2 arguments, got "))
        store_ptr(parts, C_POINTER_SIZE, pcc_class_member_decimal(stack_alloc(24), given))
        return pcc_class_super_raise_message(_TYPE_ERROR, parts, 2)
    instance = py_tuple_get(arguments, 0)
    owner = py_tuple_get(arguments, 1) if given == 2 else _none()
    result = null()
    if ptr_eq(instance, none) != 0 and ptr_eq(owner, none) != 0:
        py_raise_owned(py_exc_new(_TYPE_ERROR, cstr("__get__(None, None) is invalid")))
    elif ptr_eq(instance, none) != 0 and _is_exact(held, PY_TYPE_PROPERTY) != 0:
        py_incref(receiver)
        result = receiver
    else:
        if ptr_eq(owner, none) != 0:
            py_decref(owner)
            owner = py_type_builtin(instance)
        if ptr_is_null(owner) == 0 and _accessor_missing(receiver, held, instance, 0) == 0:
            result = py_descriptor_get(held, instance, owner)
    if ptr_is_null(owner) == 0:
        py_decref(owner)
    py_decref(instance)
    return result


def _store(receiver, held, arguments, count: int):
    """``__set__(instance, value)`` or ``__delete__(instance)``."""
    instance = py_tuple_get(arguments, 0)
    value = null()
    if count == 2:
        value = py_tuple_get(arguments, 1)
    status: int = -1
    if _accessor_missing(receiver, held, instance, 3 - count) == 0:
        status = py_descriptor_set(held, instance, value)
    if ptr_is_null(value) == 0:
        py_decref(value)
    py_decref(instance)
    return null() if status != 0 else _none()


def _copy_argument(arguments, index: int, held, name, replacement, replaced: int) -> int:
    """Put an accessor for a copy at ``index``: 1 if it is not None, -1 with
    an exception."""
    value = null()
    if replaced != 0 and ptr_eq(replacement, global_load_ptr("py_None")) == 0:
        value = replacement
        py_incref(value)
    else:
        value = py_obj_getattr(held, name)
        if ptr_is_null(value) != 0:
            return -1
    present: int = 1 if ptr_eq(value, global_load_ptr("py_None")) == 0 else 0
    py_tuple_set_item(arguments, index, value)
    py_decref(value)
    return present


def _copy(receiver, held, accessor, name):
    """``getter``, ``setter`` or ``deleter``: ``type(self)(fget, fset, fdel, doc)``."""
    parameters = py_tuple_new(4)
    if ptr_is_null(parameters) != 0:
        return null()
    first: int = load_i8(name, 0)
    has_getter: int = _copy_argument(parameters, 0, held, cstr("fget"), accessor, 1 if first == 103 else 0)
    status: int = has_getter
    if status >= 0:
        status = _copy_argument(parameters, 1, held, cstr("fset"), accessor, 1 if first == 115 else 0)
    if status >= 0:
        status = _copy_argument(parameters, 2, held, cstr("fdel"), accessor, 1 if first == 100 else 0)
    result = null()
    if status >= 0:
        doc = null()
        if (load_i32(held, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_PROPERTY_GETTER_DOC) != 0 and has_getter != 0:
            doc = _none()
        else:
            doc = py_property_doc(held)
        if ptr_is_null(doc) == 0:
            py_tuple_set_item(parameters, 3, doc)
            py_decref(doc)
            cls = py_type_builtin(receiver)
            if ptr_is_null(cls) == 0:
                result = py_obj_call(cls, parameters, null())
                py_decref(cls)
    py_decref(parameters)
    return result


def _apply(receiver, held, tag: int, name, slots):
    arguments = load_ptr(slots, C_POINTER_SIZE)
    if strcmp(name, cstr("__get__")) == 0:
        return _get(receiver, held, arguments)
    if strcmp(name, cstr("__repr__")) == 0:
        return py_obj_repr(held)
    if strcmp(name, cstr("__call__")) == 0:
        return py_obj_call(held, arguments, load_ptr(slots, 2 * C_POINTER_SIZE))
    if strcmp(name, cstr("__set__")) == 0:
        return _store(receiver, held, arguments, 2)
    if strcmp(name, cstr("__delete__")) == 0:
        return _store(receiver, held, arguments, 1)
    if strcmp(name, cstr("__set_name__")) == 0:
        # Errors look the name up in the class; __name__ is the getter's.
        return _none()
    accessor = py_tuple_get(arguments, 0)
    result = _copy(receiver, held, accessor, name)
    py_decref(accessor)
    return result


def _expected(name) -> int:
    """The number of arguments a member takes, -1 for any number and -2 when
    it takes keywords too."""
    if strcmp(name, cstr("__repr__")) == 0:
        return 0
    if strcmp(name, cstr("__set__")) == 0 or strcmp(name, cstr("__set_name__")) == 0:
        return 2
    if strcmp(name, cstr("__get__")) == 0:
        return -1
    if strcmp(name, cstr("__init__")) == 0 or strcmp(name, cstr("__call__")) == 0:
        return -2
    return 1


def _entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """One member; ``captures`` holds its name and the tag of its class."""
    name_object = py_tuple_get(captures, 0)
    tag_object = py_tuple_get(captures, 1)
    tag: int = py_int_value_i64(tag_object)
    name = py_str_utf8(name_object)
    kind: int = 0 if load_i8(name, 0) == 95 and strcmp(name, cstr("__set_name__")) != 0 else 1
    slots = stack_alloc(3 * C_POINTER_SIZE)
    result = null()
    if py_builtin_member_begin(args, slots, _owner_name(tag), name, kind, _expected(name)) == 0:
        receiver = load_ptr(slots, 0)
        keywords = load_ptr(slots, 2 * C_POINTER_SIZE)
        if _is_exact(receiver, tag) == 0 and ptr_is_null(_payload_slot(receiver, tag)) != 0:
            py_builtin_member_receiver_error(kind, _owner_name(tag), name, receiver)
        elif strcmp(name, cstr("__init__")) == 0:
            if _init(receiver, tag, load_ptr(slots, C_POINTER_SIZE), keywords) == 0:
                result = _none()
        else:
            held = pcc_descriptor_owned(receiver, tag)
            if ptr_is_null(held) == 0:
                result = _apply(receiver, held, tag, name, slots)
                py_decref(held)
    py_builtin_member_end(slots)
    py_decref(tag_object)
    py_decref(name_object)
    return result


def _publish(namespace, signature_captures, tag: int, name) -> int:
    """Add the member ``name``, a static text that the function points to."""
    inner = py_tuple_new(2)
    wrapper = py_tuple_new(2)
    key = py_str_new(name, strlen(name))
    if ptr_is_null(inner) != 0 or ptr_is_null(wrapper) != 0 or ptr_is_null(key) != 0:
        return -1
    tag_object = py_int_from_i64(tag)
    signature = py_tuple_get(signature_captures, 1)
    py_tuple_set_item(inner, 0, key)
    py_tuple_set_item(inner, 1, tag_object)
    py_tuple_set_item(wrapper, 0, inner)
    py_tuple_set_item(wrapper, 1, signature)
    py_decref(signature)
    py_decref(tag_object)
    py_decref(inner)
    function = py_func_new_bound(_entry, wrapper, name, null())
    py_decref(wrapper)
    if ptr_is_null(function) == 0:
        py_dict_set(namespace, key, function)
        py_decref(function)
    py_decref(key)
    return 0 if py_err_occurred() == 0 else -1


@c_abi_export("pcc_descriptor_namespace_fill")
def pcc_descriptor_namespace_fill(namespace, tag: int, captures) -> int:
    """Add the callable members of the builtin class with ``tag``."""
    status: int = _publish(namespace, captures, tag, cstr("__init__"))
    status = status | _publish(namespace, captures, tag, cstr("__get__"))
    if tag == PY_TYPE_PROPERTY:
        status = status | _publish(namespace, captures, tag, cstr("__set__"))
        status = status | _publish(namespace, captures, tag, cstr("__delete__"))
        status = status | _publish(namespace, captures, tag, cstr("__set_name__"))
        status = status | _publish(namespace, captures, tag, cstr("getter"))
        status = status | _publish(namespace, captures, tag, cstr("setter"))
        status = status | _publish(namespace, captures, tag, cstr("deleter"))
    else:
        status = status | _publish(namespace, captures, tag, cstr("__repr__"))
    if tag == PY_TYPE_STATICMETHOD:
        status = status | _publish(namespace, captures, tag, cstr("__call__"))
    return status
