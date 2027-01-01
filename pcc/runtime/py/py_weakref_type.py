"""weakref.ReferenceType: the class of weak references, for them, for its
subclasses and for the proxies that Lib ``_weakref`` defines.

``weakref.ref(x)`` makes the runtime's own weakref object (py_weakref). An
instance of a subclass keeps one in its payload slot, as an int subclass keeps
its int, and so does a proxy; the weakref then names the instance as its owner.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_FLAG_IMMORTAL, PY_TYPE_BYTES, PY_TYPE_CEXT_TAG_BASE, PY_TYPE_CLASS,
    PY_TYPE_INSTANCE, PY_TYPE_INT, PY_TYPE_SET, PY_TYPE_STR, PY_TYPE_TUPLE, PY_TYPE_USER_CLASS_START,
    PY_TYPE_WEAKREF,
    PYCLASSOBJECT_MRO_OFFSET, PYCLASSOBJECT_N_MRO_OFFSET, PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_FLAGS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
)

from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64, atomic_load_i32, atomic_load_i64, atomic_rmw_i32, cstr, define_global_null_ptr_array,
    global_addr, global_load_ptr, int_to_ptr, is_tagged_int, load_i32, load_ptr, null, ptr_add,
    ptr_eq, ptr_is_null, ptr_to_int, stack_alloc, store_ptr, strlen,
)

pcc_class_builtin_type_name = extern("pcc_class_super_class_name", (c_ptr,), c_ptr)
pcc_class_instance_builtin_payload_slot = extern(
    "pcc_class_instance_builtin_payload_slot", (c_ptr, c_ptr), c_ptr)
pcc_class_member_decimal = extern("pcc_class_member_decimal", (c_ptr, c_int64), c_ptr)
pcc_class_new_receiver_error = extern(
    "pcc_class_new_receiver_error", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_class_own_member = extern("pcc_class_own_member", (c_ptr, c_ptr), c_int64)
pcc_class_reserve_payload = extern("pcc_class_reserve_payload", (c_ptr,), c_int64)
pcc_class_super_raise_message = extern(
    "pcc_class_super_raise_message", (c_int64, c_ptr, c_int64), c_ptr)
pcc_gc_immortalize = extern("pcc_gc_immortalize", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int64)
py_class_add_method = extern("py_class_add_method", (c_ptr, c_ptr, c_ptr), c_void)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int32), c_ptr)
py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_discard = extern("py_dict_discard", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_identity_hex = extern("py_identity_hex", (c_ptr,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_instance_bind_method = extern("py_instance_bind_method", (c_ptr, c_ptr, c_ptr), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
py_property_new = extern("py_property_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_staticmethod_new = extern("py_staticmethod_new", (c_ptr,), c_ptr)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_weakref_call = extern("py_weakref_call", (c_ptr,), c_ptr)
py_weakref_callback = extern("py_weakref_callback", (c_ptr,), c_ptr)
py_weakref_eq = extern("py_weakref_eq", (c_ptr, c_ptr), c_int64)
py_weakref_hash = extern("py_weakref_hash", (c_ptr,), c_int64)
py_weakref_new = extern("py_weakref_new", (c_ptr, c_ptr), c_ptr)
py_weakref_new_held = extern("py_weakref_new_held", (c_ptr, c_ptr, c_ptr, c_int64), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int64)

define_global_null_ptr_array("pcc_weakref_type_class", 1)
# ProxyType and CallableProxyType.
define_global_null_ptr_array("pcc_weakref_proxy_classes", 2)

_TYPE_ERROR = 3
_REFERENCE_ERROR = 18
_OWNER_NAME = "weakref.ReferenceType"

_CALL = 0
_HASH = 1
_REPR = 2
_EQ = 3
_NE = 4
_INIT = 5
_CALLBACK = 6
_MEMBERS = 7


def _member_name(member: int):
    if member == _CALL:
        return cstr("__call__")
    if member == _HASH:
        return cstr("__hash__")
    if member == _REPR:
        return cstr("__repr__")
    if member == _EQ:
        return cstr("__eq__")
    if member == _NE:
        return cstr("__ne__")
    if member == _INIT:
        return cstr("__init__")
    return cstr("__callback__")


def _tag_of(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return -1
    return load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _held_weakref(value):
    """The weakref object an instance keeps in its payload slot, borrowed."""
    tag: int = _tag_of(value)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return null()
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    slot = pcc_class_instance_builtin_payload_slot(value, cls)
    if ptr_is_null(slot) != 0:
        return null()
    held = pcc_gc_load_ptr(value, slot)
    if _tag_of(held) != PY_TYPE_WEAKREF:
        return null()
    return held


@c_abi_export("py_weakref_is_proxy")
def py_weakref_is_proxy(value) -> int:
    """Whether ``value``, an object with a class, is a proxy."""
    address: int = ptr_to_int(load_ptr(value, PYINSTANCEOBJECT_CLS_OFFSET))
    if address == 0:
        return 0
    classes = global_addr("pcc_weakref_proxy_classes")
    if address == atomic_load_i64(classes, 0, "acquire"):
        return 1
    return 1 if address == atomic_load_i64(classes, C_POINTER_SIZE, "acquire") else 0


def _reference_or_proxy(value):
    if _tag_of(value) == PY_TYPE_WEAKREF:
        return value
    return _held_weakref(value)


PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)


@c_abi_typed_export("PyWeakref_Check", "i32", ("ptr",))
def PyWeakref_Check(value) -> int:
    return 1 - ptr_is_null(_reference_or_proxy(value))


@c_abi_typed_export("PyWeakref_NewRef", "ptr", ("ptr", "ptr"))
def PyWeakref_NewRef(target, callback) -> c_ptr:
    if ptr_is_null(target):
        PyErr_BadInternalCall()
        return null()
    return py_weakref_new(pcc_capi_type_to_value(target), pcc_capi_type_to_value(callback))


def _referent_new(value):
    """The same atomic promotion as ref(), translated back to the C type token."""
    held = _reference_or_proxy(value)
    if ptr_is_null(held):
        py_raise_owned(py_exc_new(3, cstr("expected a weak reference")))
        return null()
    return pcc_capi_class_to_type_new(py_weakref_call(held))


@c_abi_typed_export("PyWeakref_GetRef", "i32", ("ptr", "ptr"))
def PyWeakref_GetRef(value, target) -> int:
    if ptr_is_null(target):
        PyErr_BadInternalCall()
        return -1
    store_ptr(target, 0, null())
    obj = _referent_new(value)
    if ptr_is_null(obj):
        return -1
    if ptr_eq(obj, global_load_ptr("py_None")):
        py_decref(obj)
        return 0
    store_ptr(target, 0, obj)
    return 1


@c_abi_typed_export("PyWeakref_GetObject", "ptr", ("ptr",))
def PyWeakref_GetObject(value) -> c_ptr:
    """The legacy borrowed result. GetRef keeps the strong reference instead."""
    result = _referent_new(value)
    if not ptr_is_null(result):
        py_decref(result)
    return result


@c_abi_export("py_weakref_payload")
def py_weakref_payload(value):
    """The weakref object a ReferenceType instance stands for, borrowed: an
    exact ref itself; NULL for any other object, proxies included."""
    if _tag_of(value) == PY_TYPE_WEAKREF:
        return value
    held = _held_weakref(value)
    if ptr_is_null(held) == 0 and py_weakref_is_proxy(value) != 0:
        return null()
    return held


# ---- which objects have a weak-reference list ----------------------------------

# Answers kept in the class's word of marks (py_class, py_match_runtime).
_TAKES_WEAKREFS = 256
_TAKES_NO_WEAKREFS = 512


def _slots_name_weakref(cls) -> int:
    """Whether ``cls``'s own ``__slots__`` names ``__weakref__``; -1 with an
    exception."""
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return 0
    key = py_str_new(cstr("__slots__"), 9)
    if ptr_is_null(key) != 0:
        return -1
    declared = py_dict_get(attrs, key)
    py_decref(key)
    if ptr_is_null(declared) != 0:
        return 0
    found: int = -1
    key = py_str_new(cstr("__weakref__"), 11)
    if ptr_is_null(key) == 0:
        found = py_obj_contains(declared, key)
        py_decref(key)
    py_decref(declared)
    return found


def _class_adds_weakrefs(cls, sized: int) -> int:
    """Whether the instances of ``cls`` have the list because of ``cls``
    itself; ``sized`` when a base has instances of variable size."""
    if (atomic_load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, "relaxed") & _TAKES_NO_WEAKREFS) != 0:
        return 0
    tag: int = py_builtin_type_class_tag(cls)
    if tag == PY_TYPE_SET or tag == -6 or tag == PY_TYPE_CLASS:
        return 1
    if tag != -2:
        return 0
    if pcc_class_own_member(cls, cstr("__slots__")) != 0:
        return _slots_name_weakref(cls)
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        # A builtin type: these are the ones CPython gives a list.
        name = pcc_class_builtin_type_name(cls)
        if strcmp(name, cstr("module")) == 0 or strcmp(name, cstr("code")) == 0:
            return 1
        return 1 if strcmp(name, cstr("ExceptionGroup")) == 0 else 0
    return 1 if sized == 0 else 0


@c_abi_export("py_class_takes_weakrefs")
def py_class_takes_weakrefs(cls) -> int:
    """Whether an instance of ``cls`` can be the target of a weak reference;
    0 with an exception when reading ``__slots__`` raised."""
    if ptr_is_null(cls) != 0:
        return 0
    marks: int = atomic_load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, "relaxed")
    if (marks & (_TAKES_WEAKREFS | _TAKES_NO_WEAKREFS)) != 0:
        return 1 if (marks & _TAKES_WEAKREFS) != 0 else 0
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    sized: int = 0
    index: int = 0
    while index < count:
        tag: int = py_builtin_type_class_tag(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)))
        if tag == PY_TYPE_INT or tag == PY_TYPE_TUPLE or tag == PY_TYPE_BYTES:
            sized = 1
        index = index + 1
    takes: int = 0
    index = 0
    while takes == 0 and index < count:
        takes = _class_adds_weakrefs(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)), sized)
        index = index + 1
    if takes < 0:
        return 0
    atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET,
                   _TAKES_WEAKREFS if takes != 0 else _TAKES_NO_WEAKREFS, "relaxed")
    return takes


@c_abi_export("py_class_refuse_weakrefs")
def py_class_refuse_weakrefs(cls) -> None:
    """The library's stand-in for a type that CPython writes in C: its
    instances have no list, those of a subclass can."""
    atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, _TAKES_NO_WEAKREFS, "relaxed")


# ---- text --------------------------------------------------------------------
def _text(value):
    return py_str_new(value, strlen(value))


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


def _type_text(target):
    """The name of the target's type, with the module unless it is builtins
    or __main__."""
    cls = py_type_builtin(target)
    if ptr_is_null(cls) != 0:
        return null()
    name = py_obj_getattr(cls, cstr("__qualname__"))
    module = null()
    if ptr_is_null(name) == 0:
        module = py_obj_getattr_maybe(cls, cstr("__module__"))
    py_decref(cls)
    if ptr_is_null(module) != 0:
        return name
    if _tag_of(module) != PY_TYPE_STR:
        py_decref(module)
        return name
    text = py_str_utf8(module)
    if strcmp(text, cstr("builtins")) == 0 or strcmp(text, cstr("__main__")) == 0:
        py_decref(module)
        return name
    return _joined(_joined(module, _text(cstr("."))), name)


def _shown(value, wr, head, named: int):
    """``<weakref at 0x..; to 'C' at 0x..>`` or ``<weakref at 0x..; dead>``."""
    target = py_weakref_call(wr)
    if ptr_is_null(target) != 0:
        return null()
    result = _joined(_text(head), py_identity_hex(value))
    if ptr_eq(target, global_load_ptr("py_None")) != 0:
        py_decref(target)
        return _joined(result, _text(cstr("; dead>")))
    result = _joined(_joined(result, _text(cstr("; to '"))), _type_text(target))
    result = _joined(_joined(result, _text(cstr("' at "))), py_identity_hex(target))
    name = null()
    if named != 0 and ptr_is_null(result) == 0:
        name = py_obj_getattr_maybe(target, cstr("__name__"))
    py_decref(target)
    if ptr_is_null(name) == 0:
        if _tag_of(name) == PY_TYPE_STR:
            result = _joined(_joined(result, _text(cstr(" ("))), name)
            result = _joined(result, _text(cstr(")")))
        else:
            py_decref(name)
    if py_err_occurred() != 0:
        if ptr_is_null(result) == 0:
            py_decref(result)
        return null()
    return _joined(result, _text(cstr(">")))


@c_abi_export("py_weakref_repr")
def py_weakref_repr(value):
    """repr() of an exact ref."""
    return _shown(value, value, cstr("<weakref at "), 1)


# ---- construction --------------------------------------------------------------
def _arity(name, positional, minimum: int, maximum: int) -> int:
    """0 when the tuple has that many items, else -1 with CPython's error."""
    given: int = 0
    if ptr_is_null(positional) == 0:
        given = py_tuple_len(positional)
    if given >= minimum and given <= maximum:
        return 0
    bound: int = minimum
    parts = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(parts, 0, name)
    store_ptr(parts, C_POINTER_SIZE, cstr(" expected "))
    if minimum != maximum:
        store_ptr(parts, C_POINTER_SIZE, cstr(" expected at least "))
        if given > maximum:
            bound = maximum
            store_ptr(parts, C_POINTER_SIZE, cstr(" expected at most "))
    store_ptr(parts, 2 * C_POINTER_SIZE, pcc_class_member_decimal(stack_alloc(24), bound))
    store_ptr(parts, 3 * C_POINTER_SIZE, cstr(" arguments, got "))
    if bound == 1:
        store_ptr(parts, 3 * C_POINTER_SIZE, cstr(" argument, got "))
    store_ptr(parts, 4 * C_POINTER_SIZE, pcc_class_member_decimal(stack_alloc(24), given))
    pcc_class_super_raise_message(_TYPE_ERROR, parts, 5)
    return -1


def _no_keywords(name, keywords) -> int:
    """0 without keyword arguments, else -1 with CPython's error."""
    if ptr_is_null(keywords) != 0 or ptr_eq(keywords, global_load_ptr("py_None")) != 0:
        return 0
    if py_dict_len(keywords) == 0:
        return 0
    parts = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(parts, 0, name)
    store_ptr(parts, C_POINTER_SIZE, cstr("() takes no keyword arguments"))
    pcc_class_super_raise_message(_TYPE_ERROR, parts, 2)
    return -1


def _make(cls, positional):
    """``ReferenceType.__new__(cls, *positional)``: NEW; ``cls`` NULL for
    ReferenceType itself."""
    if _arity(cstr("__new__"), positional, 1, 2) != 0:
        return null()
    target = py_tuple_get(positional, 0)
    callback = null()
    if py_tuple_len(positional) > 1:
        callback = py_tuple_get(positional, 1)
    result = null()
    if ptr_is_null(cls) != 0:
        result = py_weakref_new(target, callback)
    else:
        result = py_weakref_new_held(target, callback, cls, 0)
    if ptr_is_null(callback) == 0:
        py_decref(callback)
    py_decref(target)
    return result


@c_abi_export("py_weakref_call_object")
def py_weakref_call_object(ref, args, kwargs):
    """``ref()`` of an exact ref: its target or None, NEW."""
    if _no_keywords(cstr("weakref"), kwargs) != 0 or _arity(cstr("weakref"), args, 0, 0) != 0:
        return null()
    return py_weakref_call(ref)


@c_abi_export("py_weakref_type_call")
def py_weakref_type_call(args, kwargs):
    """``weakref.ref(...)``."""
    result = _make(null(), args)
    if ptr_is_null(result) == 0 and _no_keywords(cstr("ref"), kwargs) != 0:
        py_decref(result)
        return null()
    return result


def _derives_reference(cls) -> int:
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    wanted = global_load_ptr("pcc_weakref_type_class")
    index: int = 0
    while index < count:
        if ptr_eq(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)), wanted) != 0:
            return 1
        index = index + 1
    return 0


def _new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    cls = py_tuple_get(args, 0)
    positional = py_tuple_get(args, 1)
    result = null()
    if _tag_of(cls) != PY_TYPE_CLASS:
        pcc_class_new_receiver_error(cstr("weakref.ReferenceType"), cls, 0)
    elif ptr_eq(cls, global_load_ptr("pcc_weakref_type_class")) != 0:
        result = _make(null(), positional)
    elif _derives_reference(cls) == 0:
        pcc_class_new_receiver_error(cstr("weakref.ReferenceType"), cls, 1)
    else:
        result = _make(cls, positional)
    py_decref(positional)
    py_decref(cls)
    return result


# ---- members -------------------------------------------------------------------
def _truth(value: int):
    result = global_load_ptr("py_False")
    if value != 0:
        result = global_load_ptr("py_True")
    py_incref(result)
    return result


def _not_implemented():
    result = global_load_ptr("py_NotImplemented")
    py_incref(result)
    return result


def _member_answer(receiver, wr, slots, member: int):
    positional = load_ptr(slots, C_POINTER_SIZE)
    keywords = load_ptr(slots, 2 * C_POINTER_SIZE)
    if member == _CALL:
        return py_weakref_call_object(wr, positional, keywords)
    if member == _INIT:
        if _no_keywords(cstr("ref"), keywords) != 0 or _arity(cstr("__init__"), positional, 1, 2) != 0:
            return null()
        nothing = global_load_ptr("py_None")
        py_incref(nothing)
        return nothing
    if member == _HASH:
        hashed: int = py_weakref_hash(wr)
        if py_err_occurred() != 0:
            return null()
        return py_int_from_i64(hashed)
    if member == _REPR:
        return _shown(receiver, wr, cstr("<weakref at "), 1)
    if member == _CALLBACK:
        return py_weakref_callback(wr)
    other = py_tuple_get(positional, 0)
    other_wr = py_weakref_payload(other)
    if ptr_is_null(other_wr) != 0:
        py_decref(other)
        return _not_implemented()
    equal: int = py_weakref_eq(wr, other_wr)
    py_decref(other)
    if py_err_occurred() != 0:
        return null()
    if member == _NE:
        equal = 1 - equal
    return _truth(equal)


def _member_call(args, member: int):
    """One call of a member: CPython's arity and receiver checks, then the
    member's NEW result, or NULL with an exception."""
    name = _member_name(member)
    slots = stack_alloc(3 * C_POINTER_SIZE)
    expected: int = 0
    if member == _EQ or member == _NE:
        expected = 1
    result = null()
    if member == _CALL or member == _INIT:
        # These take *args and **kwargs and word their own errors.
        store_ptr(slots, 0, py_tuple_get(args, 0))
        store_ptr(slots, C_POINTER_SIZE, py_tuple_get(args, 1))
        store_ptr(slots, 2 * C_POINTER_SIZE, py_tuple_get(args, 2))
        expected = -2
    elif py_builtin_member_begin(args, slots, cstr("weakref.ReferenceType"), name, 0, expected) == 0:
        expected = -2
    if expected == -2:
        receiver = load_ptr(slots, 0)
        wr = py_weakref_payload(receiver)
        if ptr_is_null(wr) != 0:
            py_builtin_member_receiver_error(0, cstr("weakref.ReferenceType"), name, receiver)
        else:
            result = _member_answer(receiver, wr, slots, member)
    py_builtin_member_end(slots)
    return result


def _call_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _CALL)


def _hash_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _HASH)


def _repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _REPR)


def _eq_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _EQ)


def _ne_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _NE)


def _init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _INIT)


def _callback_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _CALLBACK)


def _member_function(captures, member: int):
    # Each entry must appear in its own call: the compiler emits a function
    # address only there.
    name = _member_name(member)
    if member == _CALL:
        return py_func_new_bound(_call_entry, captures, name, null())
    if member == _HASH:
        return py_func_new_bound(_hash_entry, captures, name, null())
    if member == _REPR:
        return py_func_new_bound(_repr_entry, captures, name, null())
    if member == _EQ:
        return py_func_new_bound(_eq_entry, captures, name, null())
    if member == _NE:
        return py_func_new_bound(_ne_entry, captures, name, null())
    if member == _INIT:
        return py_func_new_bound(_init_entry, captures, name, null())
    return py_func_new_bound(_callback_entry, captures, name, null())


def _publish(cls, name, function, wrapped) -> int:
    """Put ``wrapped`` in the class's namespace and ``function``, unless it
    is null, in its method table, which borrows it. Releases ``wrapped``."""
    status: int = -1
    if ptr_is_null(wrapped) == 0:
        status = py_class_setattr_raw(cls, name, wrapped)
        py_decref(wrapped)
    if status == 0 and ptr_is_null(function) == 0:
        py_class_add_method(cls, name, function)
    return status


def _class_new():
    cls = py_class_new_builtin(cstr("ReferenceType"), null(), 0, null(), 0)
    captures = py_builtin_member_captures()
    if ptr_is_null(cls) != 0 or ptr_is_null(captures) != 0:
        return null()
    member: int = 0
    status: int = 0
    while member < _MEMBERS and status == 0:
        function = _member_function(captures, member)
        status = -1
        if ptr_is_null(function) == 0:
            if member == _CALLBACK:
                getter = py_property_new(function, null(), null())
                py_decref(function)
                status = _publish(cls, _member_name(member), null(), getter)
            else:
                status = _publish(cls, _member_name(member), function, function)
        member = member + 1
    if status == 0:
        # A staticmethod, as every __new__; class calls take the function.
        allocator = py_func_new_bound(_new_entry, captures, cstr("__new__"), null())
        status = _publish(cls, cstr("__new__"), allocator, py_staticmethod_new(allocator))
        py_decref(allocator)
    if status == 0:
        status = _publish(cls, cstr("__module__"), null(), _text(cstr("weakref")))
    py_decref(captures)
    if status != 0:
        return null()
    return cls


def _reference_class():
    """The class, borrowed: immortal and made once."""
    slot = global_addr("pcc_weakref_type_class")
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


@c_abi_export("py_weakref_type")
def py_weakref_type():
    """weakref.ReferenceType, which is weakref.ref: a NEW reference."""
    cls = _reference_class()
    py_incref(cls)
    return cls


@c_abi_export("py_weakref_getattr")
def py_weakref_getattr(ref, name):
    """An attribute of an exact ref from its class, NEW; NULL without an
    exception when the class has no such member."""
    if strcmp(name, cstr("__callback__")) == 0:
        return py_weakref_callback(ref)
    member: int = 0
    while member < _CALLBACK:
        if strcmp(name, _member_name(member)) == 0:
            cls = _reference_class()
            if ptr_is_null(cls) != 0:
                return null()
            function = py_obj_getattr(cls, name)
            if ptr_is_null(function) != 0:
                return null()
            bound = py_instance_bind_method(function, ref, _member_name(member))
            py_decref(function)
            return bound
        member = member + 1
    return null()


@c_abi_export("py_weakref_remove_dead")
def py_weakref_remove_dead(mapping, key):
    """Remove ``mapping[key]`` if it is a dead weak reference: None (NEW)."""
    found = py_dict_get(mapping, key)
    if ptr_is_null(found) == 0:
        wr = py_weakref_payload(found)
        if ptr_is_null(wr) != 0:
            py_raise_owned(py_exc_new(_TYPE_ERROR, cstr("not a weakref")))
        else:
            target = py_weakref_call(wr)
            if ptr_eq(target, global_load_ptr("py_None")) != 0:
                # A dead reference stays dead, but another thread may have
                # stored a new value: only this one goes.
                py_dict_discard(mapping, key, found)
            py_decref(target)
        py_decref(found)
    if py_err_occurred() != 0:
        return null()
    nothing = global_load_ptr("py_None")
    py_incref(nothing)
    return nothing


# ---- proxies -------------------------------------------------------------------
@c_abi_export("py_weakref_proxy_types_init")
def py_weakref_proxy_types_init(plain, callable) -> int:
    """Make the two classes of Lib ``_weakref`` the proxy types: builtin, with
    a payload slot for the weak reference."""
    # Complete both layouts before making either proxy type available.
    if pcc_class_reserve_payload(plain) == 0 or pcc_class_reserve_payload(callable) == 0:
        py_raise_owned(py_exc_new(_TYPE_ERROR, cstr("proxy class instance layout is already sealed")))
        return -1
    classes = global_addr("pcc_weakref_proxy_classes")
    index: int = 0
    while index < 2:
        cls = plain
        if index == 1:
            cls = callable
        pcc_gc_immortalize(cls)
        atomic_cas_i64(classes, index * C_POINTER_SIZE, 0, ptr_to_int(cls), "acq_rel", "acquire")
        index = index + 1
    return 0


@c_abi_export("py_weakref_is_proxy_class")
def py_weakref_is_proxy_class(cls) -> int:
    classes = global_addr("pcc_weakref_proxy_classes")
    address: int = ptr_to_int(cls)
    if address == atomic_load_i64(classes, 0, "acquire"):
        return 1
    return 1 if address == atomic_load_i64(classes, C_POINTER_SIZE, "acquire") else 0


@c_abi_export("py_weakref_proxy_new")
def py_weakref_proxy_new(target, callback, callable: int):
    """``weakref.proxy(target[, callback])``, NEW."""
    classes = global_addr("pcc_weakref_proxy_classes")
    offset: int = 0
    if callable != 0:
        offset = C_POINTER_SIZE
    return py_weakref_new_held(target, callback, int_to_ptr(atomic_load_i64(classes, offset, "acquire")), 1)


@c_abi_export("py_weakref_proxy_target")
def py_weakref_proxy_target(value):
    """What a proxy stands for, NEW: any other object itself, or NULL with
    ReferenceError when the target is gone."""
    held = _held_weakref(value)
    if ptr_is_null(held) != 0 or py_weakref_is_proxy(value) == 0:
        py_incref(value)
        return value
    target = py_weakref_call(held)
    if ptr_is_null(target) == 0 and ptr_eq(target, global_load_ptr("py_None")) != 0:
        py_decref(target)
        py_raise_owned(py_exc_new(_REFERENCE_ERROR, cstr("weakly-referenced object no longer exists")))
        return null()
    return target


@c_abi_export("py_weakref_proxy_repr")
def py_weakref_proxy_repr(value):
    held = _held_weakref(value)
    if ptr_is_null(held) != 0:
        return null()
    return _shown(value, held, cstr("<weakproxy at "), 0)
