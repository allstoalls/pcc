"""member_descriptor: what a class namespace holds for each of its __slots__.

Instances reach a slot by its field index, so the runtime makes a class's
descriptors only when something reads the class itself: ``C.name``,
``C.__dict__``, ``dir(C)`` or a deletion. The instance attribute lookup passes
them by (pcc_class_attr_lookup_in_mro) and keeps using the field.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_FLAG_IMMORTAL, PY_TYPE_CEXT_TAG_BASE, PY_TYPE_INSTANCE,
    PY_TYPE_USER_CLASS_START,
    PYCLASSOBJECT_FIELD_NAMES_OFFSET, PYCLASSOBJECT_MRO_OFFSET, PYCLASSOBJECT_N_FIELDS_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET, PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64, atomic_load_i64, atomic_rmw_i32, cstr, define_global_null_ptr_array,
    global_addr, global_load_ptr, int_to_ptr, is_tagged_int, load_i32, load_ptr, null, ptr_add,
    ptr_eq, ptr_is_null, ptr_to_int, stack_alloc, store_ptr, strlen,
)

# The index, or -1, is a tagged int.
pcc_class_lookup_field_index = extern("pcc_class_lookup_field_index", (c_ptr, c_ptr), c_ptr)
pcc_class_object_receiver_class = extern("pcc_class_object_receiver_class", (c_ptr,), c_ptr)
pcc_class_own_member = extern("pcc_class_own_member", (c_ptr, c_ptr), c_int64)
pcc_class_slot_exchange = extern("pcc_class_slot_exchange", (c_ptr, c_int64, c_ptr, c_int64), c_ptr)
pcc_class_slots_declare = extern("pcc_class_slots_declare", (c_ptr, c_ptr), c_int64)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int32), c_ptr)
py_class_mark_slots_only = extern("py_class_mark_slots_only", (c_ptr,), c_void)
py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_instance_get_field = extern("py_instance_get_field", (c_ptr, c_int32), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_set_field = extern("py_instance_set_field", (c_ptr, c_int32, c_ptr), c_void)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_property_new = extern("py_property_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)

define_global_null_ptr_array("pcc_member_descriptor_class", 1)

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


@c_abi_export("pcc_is_slot_member")
def pcc_is_slot_member(value) -> int:
    """Whether ``value`` is a slot's descriptor."""
    address: int = atomic_load_i64(global_addr("pcc_member_descriptor_class"), 0, "acquire")
    if address == 0 or ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return 0
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    return 1 if ptr_to_int(cls) == address else 0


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


def _slot_access(descriptor, instance, name, value, operation: int):
    """Read, set or delete the slot of ``instance``: the value or None, NEW."""
    owner = py_instance_get_field(descriptor, _OWNER)
    if ptr_is_null(owner) != 0:
        return null()
    result = null()
    if is_tagged_int(instance) != 0 or py_isinstance(instance, owner) == 0:
        if py_err_occurred() == 0:
            owner_name = py_obj_getattr(owner, cstr("__name__"))
            if ptr_is_null(owner_name) == 0:
                py_builtin_member_receiver_error(1, py_str_utf8(owner_name), name, instance)
                py_decref(owner_name)
    else:
        index: int = pcc_class_lookup_field_index(pcc_class_object_receiver_class(instance), name)
        if index < 0:
            py_raise_owned(py_exc_new(4, cstr("a class layout lacks a slot of its base")))
        else:
            result = pcc_class_slot_exchange(instance, index, value, operation)
    py_decref(owner)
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
                result = _joined(_joined(_text(cstr("<member '")), name), _text(cstr("' of '")))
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
        if pcc_is_slot_member(descriptor) == 0:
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


def _class_new():
    fields = stack_alloc(_FIELDS * C_POINTER_SIZE)
    store_ptr(fields, _OWNER * C_POINTER_SIZE, cstr("__objclass__"))
    store_ptr(fields, _NAME * C_POINTER_SIZE, cstr("__name__"))
    store_ptr(fields, _DOC * C_POINTER_SIZE, cstr("__doc__"))
    cls = py_class_new_builtin(cstr("member_descriptor"), null(), 0, fields, _FIELDS)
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


def _descriptor_class():
    """The class, borrowed: immortal and made once."""
    slot = global_addr("pcc_member_descriptor_class")
    address: int = atomic_load_i64(slot, 0, "acquire")
    if address == 0:
        made = _class_new()
        if ptr_is_null(made) != 0:
            return null()
        # A builtin class is immortal, so one that loses the race needs no
        # release.
        address = atomic_cas_i64(slot, 0, 0, ptr_to_int(made), "acq_rel", "acquire")
        if address == 0:
            return made
    return int_to_ptr(address)


def _own_members_fill(cls) -> int:
    """Put the missing descriptors in ``cls``'s own namespace; -1 with an
    exception."""
    attrs = py_class_attrs_dict(cls, 1)
    descriptor_class = _descriptor_class()
    if ptr_is_null(attrs) != 0 or ptr_is_null(descriptor_class) != 0:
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
                descriptor = py_instance_new(descriptor_class)
            if ptr_is_null(descriptor) == 0:
                py_instance_set_field(descriptor, _OWNER, cls)
                py_instance_set_field(descriptor, _NAME, key)
                # A __slots__ dictionary's texts are for inspect.getdoc.
                py_instance_set_field(descriptor, _DOC, global_load_ptr("py_None"))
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
    kept: int = pcc_is_slot_member(found)
    if ptr_is_null(found) == 0:
        py_decref(found)
    if kept != 0:
        py_raise_owned(py_exc_new(11, cstr("PCC-PY-SLOT-REPLACEMENT-UNIMPLEMENTED: replacing or deleting the descriptor of a __slots__ name")))
    return kept


@c_abi_export("pcc_class_slot_member")
def pcc_class_slot_member(cls, name):
    """The NEW descriptor that ``cls`` or a base has for its slot ``name``,
    or NULL."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0:
            if pcc_class_slot_members_fill(owner) != 0:
                return null()
            if (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & _SLOT_MEMBERS_CLASS_FLAG) != 0:
                key = _text(name)
                if ptr_is_null(key) != 0:
                    return null()
                found = py_dict_get(py_class_attrs_dict(owner, 1), key)
                py_decref(key)
                if ptr_is_null(found) == 0:
                    if pcc_is_slot_member(found) != 0:
                        return found
                    py_decref(found)
        index = index + 1
    return null()
