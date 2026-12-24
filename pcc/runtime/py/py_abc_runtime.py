"""Virtual subclasses: what abc.ABCMeta adds to isinstance() and issubclass().

py_class makes ABCMeta itself and computes ``__abstractmethods__``. This
module holds the three methods of ABCMeta a program sees: ``register``,
``__instancecheck__`` and ``__subclasscheck__``
(https://docs.python.org/3/library/abc.html#abc.ABCMeta.register). A check
asks, in CPython's order: the class's ``__subclasshook__``; the real MRO; the
classes registered with it; the ABCs below it.

A class with something to ask keeps ``_abc_impl`` in its namespace, a pair of
lists: the classes registered with it, and the ABCs below it that have
registrations or a ``__subclasshook__`` of their own. CPython asks every
subclass instead, but any other one can only repeat the answer of the MRO, and
an ABC over many plain subclasses stays cheap to ask. A hook that is assigned
to a class after its class statement is asked for that class only. The lists
hold weak references, so neither a registration nor a hook keeps a class
alive; a C extension type is held as it is.

CPython remembers answers in weak sets per class, until something is
registered. Here one table holds them, keyed by the serial numbers of the two
classes. A number is never used twice, so an answer keeps no class alive and
is never read for another class.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void
from pcc.runtime.py.py_abi_constants import (
    PYCLASSOBJECT_CHECK_SERIAL_OFFSET,
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_TYPE_CLASS,
    PY_TYPE_TUPLE,
    PY_TYPE_WEAKREF,
)
from pcc.unsafe import (
    atomic_cas_i32,
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i64,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_null_ptr_array,
    global_addr,
    global_load_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    strlen,
    untag_int,
)

C_POINTER_SIZE = 8

pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
pcc_capi_type_has_class = extern("pcc_capi_type_has_class", (c_ptr,), c_int64)
pcc_capi_type_to_class = extern("pcc_capi_type_to_class", (c_ptr,), c_ptr)
pcc_class_attr_lookup_in_mro = extern("pcc_class_attr_lookup_in_mro", (c_ptr, c_ptr), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_class_add_method = extern("py_class_add_method", (c_ptr, c_ptr, c_ptr), c_void)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int64), c_ptr)
py_class_delattr = extern("py_class_delattr", (c_ptr, c_ptr), c_int64)
py_class_getattr = extern("py_class_getattr", (c_ptr, c_ptr), c_ptr)
py_class_mark_pattern_kind = extern("py_class_mark_pattern_kind", (c_ptr, c_int64), c_void)
py_class_metaclass = extern("py_class_metaclass", (c_ptr,), c_ptr)
py_class_pattern_kind = extern("py_class_pattern_kind", (c_ptr,), c_int64)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_member_formal = extern("py_member_formal", (c_ptr, c_int64, c_ptr, c_int64, c_ptr), c_int64)
py_member_signature_new = extern("py_member_signature_new", (c_int64,), c_ptr)
py_obj_issubclass = extern("py_obj_issubclass", (c_ptr, c_ptr), c_int64)
py_obj_issubclass_real = extern("py_obj_issubclass_real", (c_ptr, c_ptr), c_int64)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_weakref_call = extern("py_weakref_call", (c_ptr,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_weakref_new = extern("py_weakref_new", (c_ptr, c_ptr), c_ptr)

_EXC_TYPE_ERROR = 3
_EXC_RUNTIME_ERROR = 7
_EXC_ASSERTION_ERROR = 16
_EXC_MEMORY_ERROR = 19

# py_class's flag of a class that ABCMeta manages.
_ABC_MANAGED_CLASS_FLAG = 67108864

# The parts of ``_abc_impl``.
_REGISTERED = 0
_BELOW = 1

# An answer: the asked class's serial (bits 39-61), the other class's (bits
# 16-38), the low 15 bits of pcc_abc_registrations and the answer in bit 0.
# No serial is 0, so an empty entry (0) matches no question.
_ANSWERS = 1024
_SERIALS = 8388608
_REGISTRATIONS_MASK = 32767

define_global_null_ptr_array("pcc_abc_answers", 1024)
define_global_i32("pcc_abc_registrations", 0)
define_global_i32("pcc_class_serials", 0)
define_global_i64("pcc_abc_state_mutex_bits", 0)


# ---- the state of one class ----------------------------------------------------


def _state_mutex() -> c_ptr:
    slot = global_addr("pcc_abc_state_mutex_bits")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate = pcc_mutex_new()
    if ptr_is_null(candidate) != 0:
        return null()
    installed: int = atomic_cas_i64(slot, 0, 0, ptr_to_int(candidate), "acq_rel", "acquire")
    if installed != 0:
        pcc_mutex_free(candidate)
        return int_to_ptr(installed)
    return candidate


def _own_attribute(cls, name, length: int):
    """``vars(cls).get(name)``: a NEW reference, or NULL."""
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return null()
    key = py_str_new(name, length)
    if ptr_is_null(key) != 0:
        return null()
    found = py_dict_get(attrs, key)
    py_decref(key)
    return found


def _state(cls):
    """``cls``'s own ``_abc_impl``, a NEW reference, or NULL when it has none."""
    found = _own_attribute(cls, cstr("_abc_impl"), 9)
    if ptr_is_null(found) != 0:
        return null()
    if is_tagged_int(found) == 0:
        if load_i32(found, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE and py_tuple_len(found) == 2:
            return found
    # The program put something else there.
    py_decref(found)
    return null()


def _state_new(cls):
    """Give ``cls`` an empty ``_abc_impl``; the caller holds the mutex."""
    made = py_tuple_new(2)
    if ptr_is_null(made) != 0:
        return null()
    part: int = _REGISTERED
    while part <= _BELOW:
        classes = py_list_new(0)
        if ptr_is_null(classes) != 0:
            py_decref(made)
            return null()
        py_tuple_set_item(made, part, classes)
        py_decref(classes)
        part = part + 1
    if py_class_setattr_raw(cls, cstr("_abc_impl"), made) != 0:
        py_decref(made)
        return null()
    return made


def _entry_of(member):
    """What a list holds for class ``member``: a NEW reference, or NULL."""
    if load_i32(member, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS:
        return py_weakref_new(member, null())
    py_incref(member)
    return member


def _class_of(entry):
    """The class of one list entry, a NEW reference; None when it is gone."""
    if load_i32(entry, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_WEAKREF:
        return py_weakref_call(entry)
    py_incref(entry)
    return entry


def _state_add_locked(cls, part: int, member) -> int:
    state = _state(cls)
    if ptr_is_null(state) != 0 and py_err_occurred() == 0:
        state = _state_new(cls)
    if ptr_is_null(state) != 0:
        return -1
    classes = py_tuple_get(state, part)
    py_decref(state)
    count: int = py_list_len(classes)
    index: int = 0
    present: int = 0
    while index < count and present == 0:
        entry = py_list_get(classes, index)
        item = _class_of(entry)
        py_decref(entry)
        present = ptr_eq(item, member)
        py_decref(item)
        index = index + 1
    if present == 0:
        entry = _entry_of(member)
        if ptr_is_null(entry) == 0:
            py_list_append(classes, entry)
            py_decref(entry)
    py_decref(classes)
    return -1 if py_err_occurred() != 0 else 0


def _state_add(cls, part: int, member) -> int:
    """Add ``member`` to one list of ``cls``; 0, or -1 with an exception."""
    mutex = _state_mutex()
    status: int = -1
    if ptr_is_null(mutex) == 0 and pcc_mutex_lock(mutex) == 0:
        status = _state_add_locked(cls, part, member)
        pcc_mutex_unlock(mutex)
    if status != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(_EXC_MEMORY_ERROR, cstr("abc: out of memory")))
    return status


def _tell_bases(cls) -> int:
    """Have every ABC above ``cls`` ask it; 0, or -1 with an exception."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 1
    while index < count:
        base = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(base) == 0:
            if (load_i32(base, PYOBJECTHEADER_FLAGS_OFFSET) & _ABC_MANAGED_CLASS_FLAG) != 0:
                if _state_add(base, _BELOW, cls) != 0:
                    return -1
        index = index + 1
    return 0


def _take_pattern_kind(cls) -> int:
    """``__abc_tpflags__`` in the namespace of an ABC says what its instances
    are for a pattern. As in CPython it does not stay there."""
    boxed = _own_attribute(cls, cstr("__abc_tpflags__"), 15)
    if ptr_is_null(boxed) != 0:
        return -1 if py_err_occurred() != 0 else 0
    # Py_TPFLAGS_SEQUENCE is bit 5 and Py_TPFLAGS_MAPPING bit 6.
    kind: int = 0
    if is_tagged_int(boxed) != 0:
        kind = (untag_int(boxed) >> 5) & 3
    py_decref(boxed)
    py_class_mark_pattern_kind(cls, kind)
    return -1 if py_class_delattr(cls, cstr("__abc_tpflags__")) != 0 else 0


@c_abi_export("py_abc_class_created")
def py_abc_class_created(cls) -> int:
    """py_class_init_abc's step for virtual subclasses, on a class that
    ABCMeta manages: 0, or -1 with an exception."""
    copied = _own_attribute(cls, cstr("_abc_impl"), 9)
    if ptr_is_null(copied) == 0:
        # A namespace copied from another class (dataclass(slots=True) makes
        # its class that way) does not bring that class's registrations.
        py_decref(copied)
        if py_class_delattr(cls, cstr("_abc_impl")) != 0:
            return -1
    if _take_pattern_kind(cls) != 0:
        return -1
    hook = _own_attribute(cls, cstr("__subclasshook__"), 16)
    if ptr_is_null(hook) != 0:
        return -1 if py_err_occurred() != 0 else 0
    py_decref(hook)
    return _tell_bases(cls)


# ---- remembered answers --------------------------------------------------------


def _serial(cls) -> int:
    """The number of class ``cls``, given when it is first asked about; 0 for
    a class that has none (a C extension type, or one past the last number)."""
    if is_tagged_int(cls) != 0:
        return 0
    if load_i32(cls, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_CLASS:
        return 0
    serial: int = atomic_load_i32(cls, PYCLASSOBJECT_CHECK_SERIAL_OFFSET, "relaxed")
    if serial != 0:
        return serial
    counter = global_addr("pcc_class_serials")
    if atomic_load_i32(counter, 0, "relaxed") >= _SERIALS - 65536:
        # The margin is more than the threads that can be past this test.
        return 0
    serial = atomic_rmw_i32("add", counter, 0, 1, "relaxed") + 1
    before: int = atomic_cas_i32(
        cls, PYCLASSOBJECT_CHECK_SERIAL_OFFSET, 0, serial, "relaxed", "relaxed")
    return serial if before == 0 else before


def _forget_answers() -> None:
    """A class was registered: no answer given so far counts any more."""
    seen: int = atomic_rmw_i32("add", global_addr("pcc_abc_registrations"), 0, 1, "acq_rel") + 1
    if (seen & _REGISTRATIONS_MASK) == 0:
        # The low bits start over, so old answers would match again.
        index: int = 0
        while index < _ANSWERS:
            atomic_store_i64(global_addr("pcc_abc_answers"), index * 8, 0, "relaxed")
            index = index + 1


# ---- the checks ----------------------------------------------------------------


def _ask_hook(cls, subclass) -> int:
    """``cls.__subclasshook__(subclass)``: 1, 0, 2 for NotImplemented, or -1
    with an exception."""
    hook = py_class_getattr(cls, cstr("__subclasshook__"))
    if ptr_is_null(hook) != 0:
        return -1 if py_err_occurred() != 0 else 2
    args = py_tuple_new(1)
    if ptr_is_null(args) != 0:
        py_decref(hook)
        return -1
    py_tuple_set_item(args, 0, subclass)
    answer = py_obj_call(hook, args, null())
    py_decref(args)
    py_decref(hook)
    if ptr_is_null(answer) != 0:
        py_runtime_error_if_unset(cstr("__subclasshook__"), cstr("the call failed without an exception"))
        return -1
    result: int = -1
    if ptr_eq(answer, global_load_ptr("py_True")) != 0:
        result = 1
    elif ptr_eq(answer, global_load_ptr("py_False")) != 0:
        result = 0
    elif ptr_eq(answer, global_load_ptr("py_NotImplemented")) != 0:
        result = 2
    py_decref(answer)
    if result < 0:
        py_raise_owned(py_exc_new(_EXC_ASSERTION_ERROR, cstr(
            "__subclasshook__ must return either False, True, or NotImplemented")))
    return result


def _issubclass_for_abc(subclass, cls) -> int:
    """issubclass(subclass, cls) in a check of abc itself. A metaclass with a
    true ``_abc_asks_directly`` (typing's, of protocols) has a
    ``__subclasscheck__`` that is for other callers."""
    metaclass = null()
    if is_tagged_int(cls) == 0 and load_i32(cls, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS:
        metaclass = py_class_metaclass(cls)
    if ptr_is_null(metaclass) != 0:
        return py_obj_issubclass(subclass, cls)
    direct = null()
    if ptr_to_int(metaclass) != atomic_load_i64(global_addr("pcc_abc_metaclass_bits"), 0, "acquire"):
        direct = pcc_class_attr_lookup_in_mro(metaclass, cstr("_abc_asks_directly"))
        if ptr_is_null(direct) != 0:
            py_decref(metaclass)
            return -1 if py_err_occurred() != 0 else py_obj_issubclass(subclass, cls)
        py_decref(direct)
    py_decref(metaclass)
    return py_abc_subclass_check(cls, subclass)


def _ask_classes(classes, subclass) -> int:
    """Whether ``subclass`` is a subclass of one of ``classes``."""
    index: int = 0
    matched: int = 0
    # The length is read each time: a check can run code that registers more.
    while matched == 0 and index < py_list_len(classes):
        entry = py_list_get(classes, index)
        if ptr_is_null(entry) != 0:
            return -1 if py_err_occurred() != 0 else 0
        candidate = _class_of(entry)
        py_decref(entry)
        if ptr_eq(candidate, global_load_ptr("py_None")) == 0:
            matched = _issubclass_for_abc(subclass, candidate)
        py_decref(candidate)
        index = index + 1
    return matched


def _ask(cls, subclass) -> int:
    answer: int = _ask_hook(cls, subclass)
    if answer != 2:
        return answer
    answer = py_obj_issubclass_real(subclass, cls)
    if answer != 0:
        return answer
    state = _state(cls)
    if ptr_is_null(state) != 0:
        return -1 if py_err_occurred() != 0 else 0
    part: int = _REGISTERED
    while part <= _BELOW and answer == 0:
        classes = py_tuple_get(state, part)
        answer = _ask_classes(classes, subclass)
        py_decref(classes)
        part = part + 1
    py_decref(state)
    return answer


@c_abi_export("py_abc_subclass_check")
def py_abc_subclass_check(cls, subclass) -> int:
    """``ABCMeta.__subclasscheck__(cls, subclass)``: 1, 0, or -1 with an
    exception."""
    is_class: int = 0
    if ptr_is_null(subclass) == 0 and is_tagged_int(subclass) == 0:
        if load_i32(subclass, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS:
            is_class = 1
        elif pcc_capi_is_type_object_value(subclass) != 0:
            is_class = 1
            if pcc_capi_type_has_class(subclass) != 0:
                # The C view of a class that the runtime has: ask about that.
                own = pcc_capi_type_to_class(subclass)
                matched: int = py_abc_subclass_check(cls, own)
                py_decref(own)
                return matched
    if is_class == 0:
        py_raise_owned(py_exc_new(_EXC_TYPE_ERROR, cstr("issubclass() arg 1 must be a class")))
        return -1
    registrations: int = atomic_load_i32(global_addr("pcc_abc_registrations"), 0, "acquire")
    asked: int = _serial(cls)
    other: int = _serial(subclass)
    question: int = 0
    entry: int = 0
    if asked != 0 and other != 0:
        question = (asked << 39) | (other << 16) | ((registrations & _REGISTRATIONS_MASK) << 1)
        entry = ((asked * 67 + other) & (_ANSWERS - 1)) * 8
        known: int = atomic_load_i64(global_addr("pcc_abc_answers"), entry, "relaxed")
        if (known | 1) == (question | 1):
            return known & 1
    answer: int = _ask(cls, subclass)
    if question != 0 and answer >= 0:
        atomic_store_i64(global_addr("pcc_abc_answers"), entry, question | answer, "relaxed")
    return answer


@c_abi_export("py_abc_instance_check")
def py_abc_instance_check(cls, value) -> int:
    """``ABCMeta.__instancecheck__(cls, value)``: 1, 0, or -1 with an
    exception. The class ``value`` says it has counts, and so does its own."""
    subclass = py_obj_getattr(value, cstr("__class__"))
    if ptr_is_null(subclass) != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:  # AttributeError
            return -1
        py_clear_exception()
        subclass = py_type_builtin(value)
        if ptr_is_null(subclass) != 0:
            return -1 if py_err_occurred() != 0 else 0
    matched: int = _issubclass_for_abc(subclass, cls)
    if matched == 0:
        subtype = py_type_builtin(value)
        if ptr_is_null(subtype) == 0:
            if ptr_eq(subtype, subclass) == 0:
                matched = _issubclass_for_abc(subtype, cls)
            py_decref(subtype)
    py_decref(subclass)
    return matched


def _register(cls, subclass) -> int:
    """``ABCMeta.register``: 0, or -1 with an exception."""
    is_class: int = 0
    if is_tagged_int(subclass) == 0:
        if load_i32(subclass, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS:
            is_class = 1
        elif pcc_capi_is_type_object_value(subclass) != 0:
            is_class = 1
    if is_class == 0:
        py_raise_owned(py_exc_new(_EXC_TYPE_ERROR, cstr("Can only register classes")))
        return -1
    known: int = py_obj_issubclass(subclass, cls)
    if known != 0:
        return -1 if known < 0 else 0
    # Checked after the line above: X.register(X) is a no-op.
    cycle: int = py_obj_issubclass(cls, subclass)
    if cycle != 0:
        if cycle > 0:
            py_raise_owned(py_exc_new(
                _EXC_RUNTIME_ERROR, cstr("Refusing to create an inheritance cycle")))
        return -1
    if _state_add(cls, _REGISTERED, subclass) != 0 or _tell_bases(cls) != 0:
        return -1
    if load_i32(subclass, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS:
        # What is registered with Sequence or Mapping is one for a pattern.
        kind: int = py_class_pattern_kind(cls)
        if kind != 0 and kind != py_class_pattern_kind(subclass):
            py_class_mark_pattern_kind(subclass, kind)
    _forget_answers()
    return 0


# ---- ABCMeta's members ---------------------------------------------------------

_REGISTER = 0
_INSTANCE_CHECK = 1
_SUBCLASS_CHECK = 2


def _member_name(member: int) -> c_ptr:
    if member == _REGISTER:
        return cstr("register")
    if member == _INSTANCE_CHECK:
        return cstr("__instancecheck__")
    return cstr("__subclasscheck__")


def _member_qualname(member: int) -> c_ptr:
    if member == _REGISTER:
        return cstr("ABCMeta.register")
    if member == _INSTANCE_CHECK:
        return cstr("ABCMeta.__instancecheck__")
    return cstr("ABCMeta.__subclasscheck__")


def _member_captures(member: int) -> c_ptr:
    """The captures of a member with the formals CPython's function has:
    (cls, instance) for __instancecheck__, else (cls, subclass). NEW."""
    signature = py_member_signature_new(2)
    if ptr_is_null(signature) != 0:
        return null()
    operand = cstr("instance") if member == _INSTANCE_CHECK else cstr("subclass")
    if (py_member_formal(signature, 0, cstr("cls"), 0, null()) != 0
            or py_member_formal(signature, 1, operand, 0, null()) != 0):
        py_decref(signature)
        return null()
    captures = py_tuple_new(2)
    if ptr_is_null(captures) == 0:
        inner = py_tuple_new(0)
        py_tuple_set_item(captures, 0, inner)
        py_decref(inner)
        py_tuple_set_item(captures, 1, signature)
    py_decref(signature)
    return captures


def _member_call(args, member: int):
    cls = py_tuple_get(args, 0)
    operand = py_tuple_get(args, 1)
    result = null()
    is_class: int = 0
    if is_tagged_int(cls) == 0 and ptr_is_null(cls) == 0:
        if load_i32(cls, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS:
            is_class = 1
    if is_class == 0:
        py_builtin_member_receiver_error(0, cstr("ABCMeta"), _member_name(member), cls)
    elif member == _REGISTER:
        if _register(cls, operand) == 0:
            # The class itself, so register works as a decorator.
            py_incref(operand)
            result = operand
    else:
        matched: int = 0
        if member == _INSTANCE_CHECK:
            matched = py_abc_instance_check(cls, operand)
        else:
            matched = py_abc_subclass_check(cls, operand)
        if matched >= 0:
            result = py_bool_from_bit(matched)
    py_decref(operand)
    py_decref(cls)
    return result


def _register_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _REGISTER)


def _instance_check_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _INSTANCE_CHECK)


def _subclass_check_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _SUBCLASS_CHECK)


@c_abi_export("py_abc_metaclass_fill")
def py_abc_metaclass_fill(metaclass) -> int:
    """Install the members in the new ABCMeta; 0, or -1."""
    member: int = _REGISTER
    while member <= _SUBCLASS_CHECK:
        captures = _member_captures(member)
        if ptr_is_null(captures) != 0:
            return -1
        name = _member_name(member)
        function = null()
        if member == _REGISTER:
            function = py_func_new_bound(_register_entry, captures, name, null())
        elif member == _INSTANCE_CHECK:
            function = py_func_new_bound(_instance_check_entry, captures, name, null())
        else:
            function = py_func_new_bound(_subclass_check_entry, captures, name, null())
        py_decref(captures)
        if ptr_is_null(function) != 0:
            return -1
        qualname = _member_qualname(member)
        text = py_str_new(qualname, strlen(qualname))
        py_obj_setattr(function, cstr("__qualname__"), text)
        py_decref(text)
        status: int = py_class_setattr_raw(metaclass, name, function)
        # isinstance() and issubclass() look in the method table, attribute
        # access in the namespace.
        py_class_add_method(metaclass, name, function)
        py_decref(function)
        if status != 0:
            return -1
        member = member + 1
    return 0
