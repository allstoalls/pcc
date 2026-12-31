"""member_descriptor and getset_descriptor objects.

A class namespace holds a member_descriptor for each of its __slots__.
Instances reach a slot by its field index, so the runtime makes a class's
descriptors only when something reads the class itself: ``C.name``,
``C.__dict__``, ``dir(C)`` or a deletion. The instance attribute lookup passes
them by (pcc_class_attr_lookup_in_mro) and keeps using the field. The same is true
of the getset_descriptors named ``__dict__`` and ``__weakref__`` of a class
whose statement gives its instances one: ``C.__dict__`` or ``C.__weakref__``
makes them.

A builtin class has descriptors of both kinds for the attributes that the
runtime answers for its instances (_attribute_names). They are made when
something reads the class, kept in its namespace under one private name, and
read and store the attribute of the object given to them.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_FLAG_IMMORTAL, PY_TYPE_CEXT_TAG_BASE, PY_TYPE_INSTANCE,
    PY_TYPE_USER_CLASS_START,
    PYCLASSOBJECT_FIELD_NAMES_OFFSET, PYCLASSOBJECT_MRO_OFFSET, PYCLASSOBJECT_N_FIELDS_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET, PYCLASSOBJECT_NAME_OFFSET, PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_CLASS,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64, atomic_load_i64, atomic_rmw_i32, cstr, define_global_null_ptr_array,
    global_addr, global_load_ptr, int_to_ptr, is_tagged_int, load_i32, load_i8, load_ptr, null, ptr_add,
    ptr_eq, ptr_is_null, ptr_to_int, stack_alloc, store_ptr, strlen,
)

pcc_builtin_doc = extern("pcc_builtin_doc", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_class_instances_have_dict = extern("pcc_class_instances_have_dict", (c_ptr,), c_int64)
# The index, or -1, is a tagged int.
pcc_class_lookup_field_index = extern("pcc_class_lookup_field_index", (c_ptr, c_ptr), c_ptr)
pcc_class_object_receiver_class = extern("pcc_class_object_receiver_class", (c_ptr,), c_ptr)
pcc_class_own_member = extern("pcc_class_own_member", (c_ptr, c_ptr), c_int64)
pcc_class_slot_exchange = extern("pcc_class_slot_exchange", (c_ptr, c_int64, c_ptr, c_int64), c_ptr)
pcc_class_slots_declare = extern("pcc_class_slots_declare", (c_ptr, c_ptr), c_int64)
pcc_descriptor_behind_owned = extern("pcc_descriptor_behind_owned", (c_ptr, c_ptr), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int32), c_ptr)
py_class_lookup = extern("py_class_lookup", (c_ptr, c_ptr), c_ptr)
py_class_mark_slots_only = extern("py_class_mark_slots_only", (c_ptr,), c_void)
py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_class_takes_weakrefs = extern("py_class_takes_weakrefs", (c_ptr,), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_instance_get_field = extern("py_instance_get_field", (c_ptr, c_int32), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_set_field = extern("py_instance_set_field", (c_ptr, c_int32, c_ptr), c_void)
py_obj_isinstance_real = extern("py_obj_isinstance_real", (c_ptr, c_ptr), c_int64)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
py_obj_delattr = extern("py_obj_delattr", (c_ptr, c_ptr), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_property_new = extern("py_property_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
strncmp = extern("strncmp", (c_ptr, c_ptr, c_int64), c_int32)

# The class of each kind of descriptor.
define_global_null_ptr_array("pcc_member_descriptor_class", 2)
_SLOT_MEMBER = 0
_GETSET = 1
# A builtin class's descriptors, a dict in its namespace.
_TABLE_NAME_LENGTH = 18

# py_class_create's flag of a class with a __dict__ whose fields are its slots.
_SLOT_FIELDS_CLASS_FLAG = 134217728
# The class's namespace has its descriptors.
_SLOT_MEMBERS_CLASS_FLAG = 1073741824

# The fields of a descriptor.
_OWNER = 0
_NAME = 1
_DOC = 2
_FIELDS = 3

_GET = 0
_SET = 1
_DELETE = 2
_REPR = 3
_QUALNAME = 4
_MEMBERS = 5


@c_abi_export("pcc_slot_descriptor_kind")
def _descriptor_kind(value) -> int:
    """_SLOT_MEMBER, _GETSET or, for no descriptor of this file, -1."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return -1
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return -1
    cls: int = ptr_to_int(pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET)))
    classes = global_addr("pcc_member_descriptor_class")
    if cls == atomic_load_i64(classes, 0, "acquire"):
        return _SLOT_MEMBER
    return _GETSET if cls == atomic_load_i64(classes, C_POINTER_SIZE, "acquire") else -1


@c_abi_export("pcc_is_slot_member")
def pcc_is_slot_member(value) -> int:
    """Whether ``value`` describes what an instance reaches without it: a
    slot, or its ``__dict__`` or ``__weakref__``."""
    kind: int = _descriptor_kind(value)
    if kind != _GETSET:
        return 1 if kind == _SLOT_MEMBER else 0
    owner = py_instance_get_field(value, _OWNER)
    layout: int = ptr_eq(owner, global_load_ptr("py_object_root_cache"))
    if ptr_is_null(owner) == 0:
        py_decref(owner)
    if layout != 0:
        name = py_instance_get_field(value, _NAME)
        if ptr_is_null(name) != 0:
            return 0
        layout = 0 if strcmp(py_str_utf8(name), cstr("__class__")) == 0 else 1
        py_decref(name)
    return layout


def _kind_name(kind: int):
    return cstr("getset_descriptor") if kind == _GETSET else cstr("member_descriptor")


def _member_name(member: int):
    if member == _GET:
        return cstr("__get__")
    if member == _SET:
        return cstr("__set__")
    if member == _DELETE:
        return cstr("__delete__")
    if member == _REPR:
        return cstr("__repr__")
    return cstr("__qualname__")


def _joined(head, tail):
    """``head + tail``, taking over both; NULL if either is."""
    result = null()
    if ptr_is_null(head) == 0 and ptr_is_null(tail) == 0:
        result = py_str_concat(head, tail)
    if ptr_is_null(head) == 0:
        py_decref(head)
    if ptr_is_null(tail) == 0:
        py_decref(tail)
    return result


def _text(value):
    return py_str_new(value, strlen(value))


def _attribute_access(owner, instance, name, value, operation: int):
    """The same for an attribute of a builtin class."""
    if operation == _GET:
        if load_i32(name, 0) == 0x6C635F5F and strlen(name) == 9:  # __class__, whatever a class claims
            return py_type_builtin(instance)
        return py_obj_getattr(instance, name)
    status: int = 0
    if operation == _SET:
        status = py_obj_setattr(instance, name, value)
    else:
        status = py_obj_delattr(instance, name)
    if status != 0 or py_err_occurred() != 0:
        return null()
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


def _slot_access(descriptor, instance, name, value, operation: int):
    """Read, set or delete the slot of ``instance``: the value or None, NEW."""
    owner = py_instance_get_field(descriptor, _OWNER)
    if ptr_is_null(owner) != 0:
        return null()
    result = null()
    builtin: int = load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL
    fits: int = 0
    if builtin != 0:
        fits = py_obj_isinstance_real(instance, owner)
    elif is_tagged_int(instance) == 0:
        fits = py_isinstance(instance, owner)
    if fits <= 0:
        if py_err_occurred() == 0:
            owner_name = py_obj_getattr(owner, cstr("__name__"))
            if ptr_is_null(owner_name) == 0:
                py_builtin_member_receiver_error(1, py_str_utf8(owner_name), name, instance)
                py_decref(owner_name)
    elif builtin != 0:
        # An instance of a class derived from property keeps a property.
        source = pcc_descriptor_behind_owned(owner, instance)
        if ptr_is_null(source) == 0:
            result = _attribute_access(owner, source, name, value, operation)
            py_decref(source)
    else:
        index: int = pcc_class_lookup_field_index(pcc_class_object_receiver_class(instance), name)
        if index < 0:
            py_raise_owned(py_exc_new(4, cstr("a class layout lacks a slot of its base")))
        else:
            result = pcc_class_slot_exchange(instance, index, value, operation)
    py_decref(owner)
    return result


@c_abi_export("pcc_slot_descriptor_access")
def pcc_slot_descriptor_access(descriptor, instance, value, operation: int):
    """``__get__`` (0), ``__set__`` (1) or ``__delete__`` (2) of a descriptor
    of this file on ``instance``: NEW. NULL without an exception for any other
    value."""
    if _descriptor_kind(descriptor) < 0:
        return null()
    if operation == _GET and ptr_eq(instance, global_load_ptr("py_None")) != 0:
        py_incref(descriptor)
        return descriptor
    name = py_instance_get_field(descriptor, _NAME)
    if ptr_is_null(name) != 0:
        return null()
    result = _slot_access(descriptor, instance, py_str_utf8(name), value, operation)
    py_decref(name)
    return result


def _member_answer(descriptor, slots, member: int):
    name = py_instance_get_field(descriptor, _NAME)
    if ptr_is_null(name) != 0:
        return null()
    arguments = load_ptr(slots, C_POINTER_SIZE)
    result = null()
    if member == _REPR or member == _QUALNAME:
        owner = py_instance_get_field(descriptor, _OWNER)
        if ptr_is_null(owner) == 0:
            py_incref(name)
            if member == _REPR:
                head = cstr("<attribute '") if _descriptor_kind(descriptor) == _GETSET else cstr("<member '")
                result = _joined(_text(head), name)
                if ptr_eq(owner, global_load_ptr("py_object_root_cache")) != 0:
                    # descr_repr leaves object out.
                    result = _joined(result, _text(cstr("'>")))
                else:
                    result = _joined(result, _text(cstr("' of '")))
                    result = _joined(result, py_obj_getattr(owner, cstr("__name__")))
                    result = _joined(result, _text(cstr("' objects>")))
            else:
                result = _joined(py_obj_getattr(owner, cstr("__qualname__")), _text(cstr(".")))
                result = _joined(result, name)
            py_decref(owner)
    else:
        instance = py_tuple_get(arguments, 0)
        value = null()
        if member == _SET:
            value = py_tuple_get(arguments, 1)
        if member == _GET and ptr_eq(instance, global_load_ptr("py_None")) != 0:
            if py_tuple_len(arguments) < 2:
                py_raise_owned(py_exc_new(3, cstr("__get__(None, None) is invalid")))
            else:
                py_incref(descriptor)
                result = descriptor
        else:
            result = _slot_access(descriptor, instance, py_str_utf8(name), value, member)
        if ptr_is_null(value) == 0:
            py_decref(value)
        py_decref(instance)
    py_decref(name)
    return result


def _member_call(args, member: int):
    """One call of a member of the descriptor class."""
    name = _member_name(member)
    slots = stack_alloc(3 * C_POINTER_SIZE)
    expected: int = 0
    if member == _GET:
        expected = -1
    elif member == _SET:
        expected = 2
    elif member == _DELETE:
        expected = 1
    result = null()
    if py_builtin_member_begin(args, slots, cstr("member_descriptor"), name, 0, expected) == 0:
        descriptor = load_ptr(slots, 0)
        if _descriptor_kind(descriptor) < 0:
            py_builtin_member_receiver_error(0, cstr("member_descriptor"), name, descriptor)
        else:
            given: int = 0
            if ptr_is_null(load_ptr(slots, C_POINTER_SIZE)) == 0:
                given = py_tuple_len(load_ptr(slots, C_POINTER_SIZE))
            if member == _GET and given < 1:
                py_raise_owned(py_exc_new(3, cstr("__get__ expected at least 1 argument, got 0")))
            elif member == _GET and given > 2:
                py_raise_owned(py_exc_new(3, cstr("__get__ expected at most 2 arguments")))
            else:
                result = _member_answer(descriptor, slots, member)
    py_builtin_member_end(slots)
    return result


def _get_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _GET)


def _set_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _SET)


def _delete_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _DELETE)


def _repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _REPR)


def _qualname_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _QUALNAME)


def _member_function(captures, member: int):
    # Each entry must appear in its own call: the compiler emits a function
    # address only there.
    name = _member_name(member)
    if member == _GET:
        return py_func_new_bound(_get_entry, captures, name, null())
    if member == _SET:
        return py_func_new_bound(_set_entry, captures, name, null())
    if member == _DELETE:
        return py_func_new_bound(_delete_entry, captures, name, null())
    if member == _REPR:
        return py_func_new_bound(_repr_entry, captures, name, null())
    return py_func_new_bound(_qualname_entry, captures, name, null())


def _class_new(kind: int):
    fields = stack_alloc(_FIELDS * C_POINTER_SIZE)
    store_ptr(fields, _OWNER * C_POINTER_SIZE, cstr("__objclass__"))
    store_ptr(fields, _NAME * C_POINTER_SIZE, cstr("__name__"))
    store_ptr(fields, _DOC * C_POINTER_SIZE, cstr("__doc__"))
    cls = py_class_new_builtin(_kind_name(kind), null(), 0, fields, _FIELDS)
    if ptr_is_null(cls) != 0:
        return null()
    member: int = 0
    while member < _MEMBERS:
        captures = py_builtin_member_captures()
        if ptr_is_null(captures) != 0:
            return null()
        function = _member_function(captures, member)
        py_decref(captures)
        if member == _QUALNAME and ptr_is_null(function) == 0:
            getter = function
            function = py_property_new(getter, null(), null())
            py_decref(getter)
        if ptr_is_null(function) != 0:
            return null()
        status: int = py_class_setattr_raw(cls, _member_name(member), function)
        py_decref(function)
        if status != 0:
            return null()
        member = member + 1
    py_class_mark_slots_only(cls)
    return cls


def _descriptor_class(kind: int):
    """The class, borrowed: immortal and made once."""
    slot = ptr_add(global_addr("pcc_member_descriptor_class"), kind * C_POINTER_SIZE)
    address: int = atomic_load_i64(slot, 0, "acquire")
    if address == 0:
        made = _class_new(kind)
        if ptr_is_null(made) != 0:
            return null()
        # A builtin class is immortal, so one that loses the race needs no
        # release.
        address = atomic_cas_i64(slot, 0, 0, ptr_to_int(made), "acq_rel", "acquire")
        if address == 0:
            return made
    return int_to_ptr(address)


def _descriptor_new(kind: int, owner, key, doc):
    """NEW descriptor. It takes over the str ``doc``, which may be NULL."""
    descriptor = null()
    descriptor_class = _descriptor_class(kind)
    if ptr_is_null(descriptor_class) == 0:
        descriptor = py_instance_new(descriptor_class)
    if ptr_is_null(descriptor) == 0:
        py_instance_set_field(descriptor, _OWNER, owner)
        py_instance_set_field(descriptor, _NAME, key)
        if ptr_is_null(doc) != 0:
            py_instance_set_field(descriptor, _DOC, global_load_ptr("py_None"))
        else:
            py_instance_set_field(descriptor, _DOC, doc)
    if ptr_is_null(doc) == 0:
        py_decref(doc)
    return descriptor


def _own_members_fill(cls) -> int:
    """Put the missing descriptors in ``cls``'s own namespace; -1 with an
    exception."""
    attrs = py_class_attrs_dict(cls, 1)
    if ptr_is_null(attrs) != 0:
        return -1
    names = load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    count: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    index: int = 0
    while index < count:
        field = load_ptr(names, index * C_POINTER_SIZE)
        if ptr_is_null(field) == 0 and pcc_class_slots_declare(cls, field) != 0 and pcc_class_own_member(cls, field) == 0:
            key = _text(field)
            descriptor = null()
            if ptr_is_null(key) == 0:
                # A __slots__ dictionary's texts are for inspect.getdoc.
                descriptor = _descriptor_new(_SLOT_MEMBER, cls, key, null())
            if ptr_is_null(descriptor) == 0:
                # Not a class store: the slot stays a plain field for the
                # instances, whose cached outcomes hold.
                py_dict_set(attrs, key, descriptor)
                py_decref(descriptor)
            if ptr_is_null(key) == 0:
                py_decref(key)
        if py_err_occurred() != 0:
            return -1
        index = index + 1
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _SLOT_MEMBERS_CLASS_FLAG, "relaxed")
    return 0


def _type_attribute_names(kind: int):
    if kind == _GETSET:
        return cstr("__name__ __qualname__ __bases__ __mro__ __module__ __abstractmethods__ __dict__ __doc__ __text_signature__ __annotations__ __annotate__ __type_params__ ")
    return cstr("__base__ __flags__ ")


def _names_hold(names, name) -> int:
    """Whether ``names``, NULL or names with a space after each, has ``name``."""
    if ptr_is_null(names) != 0:
        return 0
    length: int = strlen(name)
    start: int = 0
    end: int = 0
    while load_i8(names, end) != 0:
        if load_i8(names, end) == 32:
            if end - start == length and strncmp(ptr_add(names, start), name, length) == 0:
                return 1
            start = end + 1
        end = end + 1
    return 0


def _answered_by_metaclass(name) -> int:
    """1 for an attribute that a class has as an instance of type or object,
    whose data descriptors come before the class's own namespace."""
    if strcmp(name, cstr("__class__")) == 0 or _names_hold(_type_attribute_names(_GETSET), name) != 0:
        return 1
    return _names_hold(_type_attribute_names(_SLOT_MEMBER), name)


def _attribute_names(cls, kind: int):
    """The attributes of a builtin class that are descriptors of ``kind`` in
    CPython and that the runtime answers, each with a space after it."""
    name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    getset: int = 1 if kind == _GETSET else 0
    if strcmp(name, cstr("type")) == 0:
        return _type_attribute_names(kind)
    if strcmp(name, cstr("function")) == 0:
        return cstr("__code__ __defaults__ __kwdefaults__ __annotations__ __annotate__ __dict__ __doc__ __module__ __name__ __qualname__ __type_params__ ") if getset != 0 else cstr("__closure__ __globals__ ")
    if strcmp(name, cstr("object")) == 0:
        return cstr("__class__ ") if getset != 0 else null()
    if strcmp(name, cstr("BaseException")) == 0:
        return cstr("__cause__ __context__ __dict__ __traceback__ args ") if getset != 0 else cstr("__suppress_context__ ")
    if strcmp(name, cstr("generator")) == 0:
        return cstr("__name__ __qualname__ gi_code gi_frame gi_running gi_state gi_suspended gi_yieldfrom ") if getset != 0 else null()
    if strcmp(name, cstr("coroutine")) == 0:
        return cstr("__name__ __qualname__ cr_await cr_code cr_frame cr_running cr_state cr_suspended ") if getset != 0 else cstr("cr_origin ")
    if strcmp(name, cstr("method")) == 0:
        return cstr("__doc__ ") if getset != 0 else cstr("__func__ __self__ ")
    if strcmp(name, cstr("code")) == 0:
        return cstr("co_cellvars co_freevars co_varnames ") if getset != 0 else cstr("co_argcount co_filename co_firstlineno co_flags co_kwonlyargcount co_name co_nlocals co_posonlyargcount co_qualname ")
    if strcmp(name, cstr("frame")) == 0:
        return cstr("f_back f_code f_generator f_globals f_lasti f_lineno f_locals ") if getset != 0 else null()
    if strcmp(name, cstr("traceback")) == 0:
        return cstr("tb_next tb_lineno ") if getset != 0 else cstr("tb_frame tb_lasti ")
    if strcmp(name, cstr("module")) == 0:
        return cstr("__annotations__ __annotate__ ") if getset != 0 else cstr("__dict__ ")
    if strcmp(name, cstr("builtin_function_or_method")) == 0:
        return cstr("__doc__ __name__ __qualname__ __self__ __text_signature__ ") if getset != 0 else cstr("__module__ ")
    if strcmp(name, cstr("property")) == 0:
        return cstr("__isabstractmethod__ __name__ ") if getset != 0 else cstr("__doc__ fdel fget fset ")
    if strcmp(name, cstr("staticmethod")) == 0 or strcmp(name, cstr("classmethod")) == 0:
        return cstr("__annotate__ __annotations__ __dict__ __isabstractmethod__ ") if getset != 0 else cstr("__func__ __wrapped__ ")
    if strcmp(name, cstr("int")) == 0:
        return cstr("denominator imag numerator real ") if getset != 0 else null()
    if strcmp(name, cstr("float")) == 0:
        return cstr("imag real ") if getset != 0 else null()
    if strcmp(name, cstr("memoryview")) == 0:
        return cstr("c_contiguous contiguous f_contiguous format itemsize nbytes ndim obj readonly shape strides suboffsets ") if getset != 0 else null()
    if getset != 0:
        return null()
    if strcmp(name, cstr("complex")) == 0:
        return cstr("imag real ")
    if strcmp(name, cstr("range")) == 0 or strcmp(name, cstr("slice")) == 0:
        return cstr("start step stop ")
    if strcmp(name, cstr("OSError")) == 0:
        return cstr("errno filename filename2 strerror ")
    if strcmp(name, cstr("SyntaxError")) == 0:
        return cstr("end_lineno end_offset filename lineno msg offset print_file_and_line text ")
    if strcmp(name, cstr("ImportError")) == 0:
        return cstr("msg name name_from path ")
    if strcmp(name, cstr("StopIteration")) == 0:
        return cstr("value ")
    if strcmp(name, cstr("SystemExit")) == 0:
        return cstr("code ")
    if strcmp(name, cstr("AttributeError")) == 0:
        return cstr("name obj ")
    if strcmp(name, cstr("NameError")) == 0:
        return cstr("name ")
    if (strcmp(name, cstr("UnicodeDecodeError")) == 0 or strcmp(name, cstr("UnicodeEncodeError")) == 0
            or strcmp(name, cstr("UnicodeTranslateError")) == 0):
        return cstr("encoding end object reason start ")
    return null()


@c_abi_export("pcc_builtin_attributes")
def pcc_builtin_attributes(cls):
    """The descriptors of a builtin class by name: a dict that the class
    keeps, borrowed; NULL for a class without any."""
    if (ptr_is_null(_attribute_names(cls, _GETSET)) != 0
            and ptr_is_null(_attribute_names(cls, _SLOT_MEMBER)) != 0):
        return null()
    attrs = py_class_attrs_dict(cls, 1)
    table_key = py_str_new(cstr("__pcc_attributes__"), _TABLE_NAME_LENGTH)
    if ptr_is_null(attrs) != 0 or ptr_is_null(table_key) != 0:
        return null()
    table = py_dict_get(attrs, table_key)
    if ptr_is_null(table) == 0:
        py_decref(table)
        py_decref(table_key)
        return table
    table = py_dict_new()
    kind: int = 0
    while kind < 2 and ptr_is_null(table) == 0:
        names = _attribute_names(cls, kind)
        start: int = 0
        end: int = 0
        while ptr_is_null(names) == 0 and load_i8(names, end) != 0:
            if load_i8(names, end) == 32:
                key = py_str_new(ptr_add(names, start), end - start)
                descriptor = null()
                if ptr_is_null(key) == 0:
                    text = pcc_builtin_doc(load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET), py_str_utf8(key), 2)
                    descriptor = _descriptor_new(kind, cls, key, text)
                if ptr_is_null(descriptor) != 0:
                    py_decref(table_key)
                    return null()
                py_dict_set(table, key, descriptor)
                py_decref(descriptor)
                py_decref(key)
                start = end + 1
            end = end + 1
        kind = kind + 1
    if ptr_is_null(table) == 0:
        py_dict_set(attrs, table_key, table)
        # The namespace keeps it.
        py_decref(table)
    py_decref(table_key)
    return table if py_err_occurred() == 0 else null()


@c_abi_export("pcc_class_slot_members_fill")
def pcc_class_slot_members_fill(cls) -> int:
    """Make the descriptors of ``cls``'s own ``__slots__`` if it has any and
    nothing made them yet; -1 with an exception."""
    flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if ((flags & (PY_FLAG_IMMORTAL | _SLOT_MEMBERS_CLASS_FLAG)) != 0
            or load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET) == 0
            or pcc_class_own_member(cls, cstr("__slots__")) == 0):
        return 0
    return _own_members_fill(cls)


def _instances_keep_dict(cls) -> int:
    """Whether the instances of ``cls`` have a ``__dict__``."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        if _names_hold(_attribute_names(cls, _GETSET), cstr("__dict__")) != 0:
            return 1
    return pcc_class_instances_have_dict(cls)


def _layout_member_add(cls, name, doc) -> None:
    if pcc_class_own_member(cls, name) != 0:
        return
    attrs = py_class_attrs_dict(cls, 1)
    key = _text(name)
    if ptr_is_null(attrs) == 0 and ptr_is_null(key) == 0:
        descriptor = _descriptor_new(_GETSET, global_load_ptr("py_object_root_cache"), key, _text(doc))
        if ptr_is_null(descriptor) == 0:
            # Not a class store, as in _own_members_fill.
            py_dict_set(attrs, key, descriptor)
            py_decref(descriptor)
    if ptr_is_null(key) == 0:
        py_decref(key)


@c_abi_export("pcc_class_layout_members_fill")
def pcc_class_layout_members_fill(cls) -> int:
    """Make the descriptors of ``__dict__`` and ``__weakref__`` that the
    statement of ``cls`` adds because its ``__base__`` has none; -1 with an
    exception."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        return 0
    base = py_class_lookup(cls, cstr("__base__"))
    if ptr_is_null(base) != 0 or load_i32(base, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_CLASS:
        return -1 if py_err_occurred() != 0 else 0
    if _instances_keep_dict(cls) != 0 and _instances_keep_dict(base) == 0:
        _layout_member_add(cls, cstr("__dict__"), cstr("dictionary for instance variables"))
    if py_class_takes_weakrefs(cls) != 0 and py_class_takes_weakrefs(base) == 0:
        _layout_member_add(cls, cstr("__weakref__"), cstr("list of weak references to the object"))
    return -1 if py_err_occurred() != 0 else 0


@c_abi_export("pcc_class_slot_kept")
def pcc_class_slot_kept(cls, name) -> int:
    """1, with NotImplementedError set, when a store or deletion of
    ``cls.name`` would take a slot's descriptor away: instances would still
    reach the field. Also 1 when the descriptors could not be made."""
    if pcc_class_slot_members_fill(cls) != 0:
        return 1
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _SLOT_MEMBERS_CLASS_FLAG) == 0:
        return 0
    key = _text(name)
    if ptr_is_null(key) != 0:
        return 1
    found = py_dict_get(py_class_attrs_dict(cls, 1), key)
    py_decref(key)
    kept: int = 1 if _descriptor_kind(found) == _SLOT_MEMBER else 0
    if ptr_is_null(found) == 0:
        py_decref(found)
    if kept != 0:
        py_raise_owned(py_exc_new(11, cstr("PCC-PY-SLOT-REPLACEMENT-UNIMPLEMENTED: replacing or deleting the descriptor of a __slots__ name")))
    return kept


@c_abi_export("pcc_class_slot_member")
def pcc_class_slot_member(cls, name):
    """The NEW descriptor that ``cls`` or a base has for its slot or, if it is
    a builtin class, its attribute ``name``, or NULL. A class of the program
    that has something else under the name comes first."""
    from_metaclass: int = _answered_by_metaclass(name)
    weakrefs: int = 1 if strcmp(name, cstr("__weakref__")) == 0 else 0
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0:
            if pcc_class_slot_members_fill(owner) != 0:
                return null()
            if weakrefs != 0 and pcc_class_layout_members_fill(owner) != 0:
                return null()
            flags: int = load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET)
            namespace = null()
            if (flags & PY_FLAG_IMMORTAL) != 0:
                if from_metaclass == 0:
                    namespace = pcc_builtin_attributes(owner)
                if py_err_occurred() != 0:
                    return null()
            elif pcc_class_own_member(owner, name) != 0:
                namespace = py_class_attrs_dict(owner, 1)
            if ptr_is_null(namespace) == 0:
                key = _text(name)
                if ptr_is_null(key) != 0:
                    return null()
                found = py_dict_get(namespace, key)
                py_decref(key)
                if ptr_is_null(found) == 0:
                    if _descriptor_kind(found) >= 0:
                        return found
                    py_decref(found)
                if (flags & PY_FLAG_IMMORTAL) == 0:
                    return null()
        index = index + 1
    return null()
