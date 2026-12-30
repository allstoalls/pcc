"""The abc module: ABCMeta's methods, virtual subclasses and the decorators.

py_class_create makes ABCMeta and ABC themselves and computes
``__abstractmethods__``. This module holds ABCMeta's methods, the other
members of abc and the functions CPython has in ``_abc``
(https://docs.python.org/3/library/abc.html).

A check asks, in CPython's order: the class's ``__subclasshook__``; the real
MRO; the classes registered with it; the ABCs below it.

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
is never read for another class. ``_get_dump`` finds an ABC's two caches in
that table, which can have dropped some of the answers.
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
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_PROPERTY,
    PY_TYPE_STATICMETHOD,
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
    define_global_i64_array,
    define_global_null_ptr_array,
    function_addr,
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
pcc_class_live_classes = extern("pcc_class_subclasses", (c_ptr,), c_ptr)
pcc_class_attr_lookup_in_mro = extern("pcc_class_attr_lookup_in_mro", (c_ptr, c_ptr), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
py_abc_class = extern("py_abc_class", (), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_builtin_function_publish_in = extern(
    "py_builtin_function_publish_in", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)
py_class_add_method = extern("py_class_add_method", (c_ptr, c_ptr, c_ptr), c_void)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int64), c_ptr)
py_class_delattr = extern("py_class_delattr", (c_ptr, c_ptr), c_int64)
py_class_init_abc = extern("py_class_init_abc", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_class_getattr = extern("py_class_getattr", (c_ptr, c_ptr), c_ptr)
py_class_mark_pattern_kind = extern("py_class_mark_pattern_kind", (c_ptr, c_int64), c_void)
py_class_metaclass = extern("py_class_metaclass", (c_ptr,), c_ptr)
py_class_update_abstractmethods = extern("py_class_update_abstractmethods", (c_ptr,), c_int64)
py_class_pattern_kind = extern("py_class_pattern_kind", (c_ptr,), c_int64)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_compiled_module_import_by_name = extern("py_compiled_module_import_by_name", (c_ptr,), c_ptr)
py_compiled_module_register_init = extern("py_compiled_module_register_init", (c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_func_new_named = extern("py_func_new_named", (c_ptr, c_ptr, c_ptr), c_ptr)
py_func_set_vector_entry = extern("py_func_set_vector_entry", (c_ptr, c_ptr), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_clear = extern("py_list_clear", (c_ptr,), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_module_attr_set = extern("py_module_attr_set", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_member_formal = extern("py_member_formal", (c_ptr, c_int64, c_ptr, c_int64, c_ptr), c_int64)
py_member_signature_new = extern("py_member_signature_new", (c_int64,), c_ptr)
py_obj_issubclass = extern("py_obj_issubclass", (c_ptr, c_ptr), c_int64)
py_obj_issubclass_real = extern("py_obj_issubclass_real", (c_ptr, c_ptr), c_int64)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_print_to_file = extern("py_print_to_file", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr)
py_set_add = extern("py_set_add", (c_ptr, c_ptr), c_void)
py_set_new = extern("py_set_new", (), c_ptr)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_super_getattr = extern("py_super_getattr", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_sys_modules_import_cached = extern("py_sys_modules_import_cached", (c_ptr,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_type_new_from_objects = extern(
    "py_type_new_from_objects", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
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


def _holds_class(classes, member) -> int:
    """Whether the list ``classes``, which may be NULL, has class ``member``."""
    if ptr_is_null(classes) != 0:
        return 0
    index: int = 0
    present: int = 0
    while present == 0 and index < py_list_len(classes):
        entry = py_list_get(classes, index)
        item = _class_of(entry)
        py_decref(entry)
        present = ptr_eq(item, member)
        py_decref(item)
        index = index + 1
    return present


def _state_add_locked(cls, part: int, member) -> int:
    state = _state(cls)
    if ptr_is_null(state) != 0 and py_err_occurred() == 0:
        state = _state_new(cls)
    if ptr_is_null(state) != 0:
        return -1
    classes = py_tuple_get(state, part)
    py_decref(state)
    if _holds_class(classes, member) == 0:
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


def _answer_place(asked: int, other: int) -> int:
    """The offset in pcc_abc_answers for the classes with these numbers."""
    return ((asked * 67 + other) & (_ANSWERS - 1)) * 8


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
        entry = _answer_place(asked, other)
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


# ---- registries and caches, for debugging ----------------------------------------


def _is_class(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    return 1 if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS else 0


def _is_managed(cls) -> int:
    """Whether ABCMeta manages ``cls``; if not, the AttributeError that
    CPython has for its missing ``_abc_impl``."""
    if _is_class(cls) != 0:
        if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _ABC_MANAGED_CLASS_FLAG) != 0:
            return 1
    found = py_obj_getattr(cls, cstr("_abc_impl"))
    if ptr_is_null(found) == 0:
        py_decref(found)
        py_raise_owned(py_exc_new(_EXC_TYPE_ERROR, cstr("_abc_impl is set to a wrong type")))
    return 0


def _registered(cls):
    """NEW reference to the list of the classes registered with ``cls``; NULL
    when it has none, or with an exception."""
    state = _state(cls)
    if ptr_is_null(state) != 0:
        return null()
    classes = py_tuple_get(state, _REGISTERED)
    py_decref(state)
    return classes


def _registry_set(cls):
    """NEW set of the weak references to the classes registered with ``cls``."""
    result = py_set_new()
    classes = _registered(cls)
    if ptr_is_null(classes) != 0:
        return result
    index: int = 0
    while index < py_list_len(classes) and py_err_occurred() == 0:
        entry = py_list_get(classes, index)
        if ptr_is_null(entry) == 0:
            py_set_add(result, entry)
            py_decref(entry)
        index = index + 1
    py_decref(classes)
    return result


def _cache_set(cls, answer: int):
    """NEW set of weak references to the classes for which ``cls`` remembers
    ``answer``. A registration makes no positive answer wrong. CPython finds
    a registered class in the registry and does not remember it as well."""
    result = py_set_new()
    classes = pcc_class_live_classes(null())
    if ptr_is_null(classes) != 0:
        return result
    registrations: int = atomic_load_i32(global_addr("pcc_abc_registrations"), 0, "acquire")
    asked: int = atomic_load_i32(cls, PYCLASSOBJECT_CHECK_SERIAL_OFFSET, "relaxed")
    registered = _registered(cls)
    index: int = 0
    while asked != 0 and index < py_list_len(classes) and py_err_occurred() == 0:
        candidate = py_list_get(classes, index)
        other: int = atomic_load_i32(candidate, PYCLASSOBJECT_CHECK_SERIAL_OFFSET, "relaxed")
        known: int = 0
        if other != 0:
            known = atomic_load_i64(global_addr("pcc_abc_answers"), _answer_place(asked, other), "relaxed")
        if (known != 0 and (known & 1) == answer and (known >> 16) == ((asked << 23) | other)
                and _holds_class(registered, candidate) == 0):
            if answer != 0 or ((known >> 1) & _REGISTRATIONS_MASK) == (registrations & _REGISTRATIONS_MASK):
                reference = _entry_of(candidate)
                if ptr_is_null(reference) == 0:
                    py_set_add(result, reference)
                    py_decref(reference)
        py_decref(candidate)
        index = index + 1
    if ptr_is_null(registered) == 0:
        py_decref(registered)
    py_decref(classes)
    return result


def _dump(cls):
    """``_abc._get_dump(cls)``: the registry, the positive cache, the negative
    cache and its version, a NEW tuple."""
    if _is_managed(cls) == 0:
        return null()
    result = py_tuple_new(4)
    if ptr_is_null(result) != 0:
        return null()
    part: int = 0
    while part < 4:
        value = null()
        if part == 0:
            value = _registry_set(cls)
        elif part == 3:
            value = py_int_from_i64(atomic_load_i32(global_addr("pcc_abc_registrations"), 0, "acquire"))
        else:
            value = _cache_set(cls, 1 if part == 1 else 0)
        if ptr_is_null(value) == 0:
            py_tuple_set_item(result, part, value)
            py_decref(value)
        part = part + 1
    if py_err_occurred() != 0:
        py_decref(result)
        return null()
    return result


def _print_part(file, line) -> int:
    """``print(line, file=file)``; takes over ``line``."""
    if ptr_is_null(line) != 0:
        return -1
    printed = py_tuple_new(1)
    if ptr_is_null(printed) != 0:
        py_decref(line)
        return -1
    py_tuple_set_item(printed, 0, line)
    py_decref(line)
    status: int = py_print_to_file(file, printed, null(), null(), null())
    py_decref(printed)
    return -1 if status != 0 or py_err_occurred() != 0 else 0


def _joined(left, right):
    """The NEW text ``left + right`` of two owned texts, or NULL."""
    result = null()
    if ptr_is_null(left) == 0 and ptr_is_null(right) == 0:
        result = py_str_concat(left, right)
    if ptr_is_null(left) == 0:
        py_decref(left)
    if ptr_is_null(right) == 0:
        py_decref(right)
    return result


def _text(text):
    return py_str_new(text, strlen(text))


def _attribute_text(cls, name):
    """``f"{cls.<name>}"``, NEW."""
    value = py_obj_getattr(cls, name)
    if ptr_is_null(value) != 0:
        return null()
    text = py_obj_str(value)
    py_decref(value)
    return text


def _print_member(file, label, dump, part: int) -> int:
    value = py_tuple_get(dump, part)
    shown = py_obj_repr(value)
    py_decref(value)
    return _print_part(file, _joined(_text(label), shown))


def _dump_registry(cls, file) -> int:
    line = _joined(_text(cstr("Class: ")), _attribute_text(cls, cstr("__module__")))
    line = _joined(_joined(line, _text(cstr("."))), _attribute_text(cls, cstr("__qualname__")))
    if _print_part(file, line) != 0:
        return -1
    token = py_int_from_i64(atomic_load_i32(global_addr("pcc_abc_registrations"), 0, "acquire"))
    shown = py_obj_repr(token)
    py_decref(token)
    if _print_part(file, _joined(_text(cstr("Inv. counter: ")), shown)) != 0:
        return -1
    dump = _dump(cls)
    if ptr_is_null(dump) != 0:
        return -1
    status: int = _print_member(file, cstr("_abc_registry: "), dump, 0)
    if status == 0:
        status = _print_member(file, cstr("_abc_cache: "), dump, 1)
    if status == 0:
        status = _print_member(file, cstr("_abc_negative_cache: "), dump, 2)
    if status == 0:
        status = _print_member(file, cstr("_abc_negative_cache_version: "), dump, 3)
    py_decref(dump)
    return status


def _forget_registered(cls, classes) -> None:
    """Forget what ``cls`` answered for the classes of the list ``classes``."""
    asked: int = atomic_load_i32(cls, PYCLASSOBJECT_CHECK_SERIAL_OFFSET, "relaxed")
    index: int = 0
    while asked != 0 and index < py_list_len(classes):
        entry = py_list_get(classes, index)
        item = _class_of(entry)
        py_decref(entry)
        other: int = 0
        if _is_class(item) != 0:
            other = atomic_load_i32(item, PYCLASSOBJECT_CHECK_SERIAL_OFFSET, "relaxed")
        py_decref(item)
        if other != 0:
            place: int = _answer_place(asked, other)
            known: int = atomic_load_i64(global_addr("pcc_abc_answers"), place, "relaxed")
            if (known >> 16) == ((asked << 23) | other):
                atomic_store_i64(global_addr("pcc_abc_answers"), place, 0, "relaxed")
        index = index + 1


def _reset_registry(cls) -> int:
    """Forget the classes registered with ``cls``. The answers for others,
    such as their subclasses, stay as CPython's cache does."""
    if _is_managed(cls) == 0:
        return -1
    mutex = _state_mutex()
    if ptr_is_null(mutex) != 0 or pcc_mutex_lock(mutex) != 0:
        py_raise_owned(py_exc_new(_EXC_MEMORY_ERROR, cstr("abc: out of memory")))
        return -1
    classes = _registered(cls)
    if ptr_is_null(classes) == 0:
        _forget_registered(cls, classes)
        py_list_clear(classes)
        py_decref(classes)
    pcc_mutex_unlock(mutex)
    return -1 if py_err_occurred() != 0 else 0


def _reset_caches(cls) -> int:
    """Forget the answers that ``cls`` gave."""
    if _is_managed(cls) == 0:
        return -1
    asked: int = atomic_load_i32(cls, PYCLASSOBJECT_CHECK_SERIAL_OFFSET, "relaxed")
    index: int = 0
    while asked != 0 and index < _ANSWERS:
        known: int = atomic_load_i64(global_addr("pcc_abc_answers"), index * 8, "relaxed")
        if known != 0 and (known >> 39) == asked:
            atomic_store_i64(global_addr("pcc_abc_answers"), index * 8, 0, "relaxed")
        index = index + 1
    return 0


# ---- ABCMeta's members and the functions of _abc -----------------------------------

_REGISTER = 0
_INSTANCE_CHECK = 1
_SUBCLASS_CHECK = 2
_DUMP_REGISTRY = 3
_REGISTRY_CLEAR = 4
_CACHES_CLEAR = 5
_METACLASS_MEMBERS = 6
_INIT = 6
_GET_DUMP = 7


def _member_name(member: int) -> c_ptr:
    if member == _REGISTER:
        return cstr("register")
    if member == _INSTANCE_CHECK:
        return cstr("__instancecheck__")
    if member == _SUBCLASS_CHECK:
        return cstr("__subclasscheck__")
    if member == _DUMP_REGISTRY:
        return cstr("_dump_registry")
    if member == _REGISTRY_CLEAR:
        return cstr("_abc_registry_clear")
    return cstr("_abc_caches_clear")


def _member_qualname(member: int) -> c_ptr:
    if member == _REGISTER:
        return cstr("ABCMeta.register")
    if member == _INSTANCE_CHECK:
        return cstr("ABCMeta.__instancecheck__")
    if member == _SUBCLASS_CHECK:
        return cstr("ABCMeta.__subclasscheck__")
    if member == _DUMP_REGISTRY:
        return cstr("ABCMeta._dump_registry")
    if member == _REGISTRY_CLEAR:
        return cstr("ABCMeta._abc_registry_clear")
    return cstr("ABCMeta._abc_caches_clear")


def _member_doc(member: int) -> c_ptr:
    if member == _REGISTER:
        return cstr(
            "Register a virtual subclass of an ABC.\n\nReturns the subclass, to allow usage as a class decorator.\n")
    if member == _INSTANCE_CHECK:
        return cstr("Override for isinstance(instance, cls).")
    if member == _SUBCLASS_CHECK:
        return cstr("Override for issubclass(subclass, cls).")
    if member == _DUMP_REGISTRY:
        return cstr("Debug helper to print the ABC registry.")
    if member == _REGISTRY_CLEAR:
        return cstr("Clear the registry (for debugging or testing).")
    return cstr("Clear the caches (for debugging or testing).")


def _function_captures(first, second, kind: int, default, inner_value):
    """The captures of a function whose formals are ``first`` and ``second``,
    static names or NULL, of binder kind ``kind`` (0, or 1 for positional
    only); ``default`` is the second's, or NULL. The entry gets
    ``(inner_value,)``, or an empty tuple for NULL. NEW."""
    count: int = 0
    if ptr_is_null(first) == 0:
        count = 1 if ptr_is_null(second) != 0 else 2
    signature = py_member_signature_new(count)
    if ptr_is_null(signature) != 0:
        return null()
    status: int = 0
    if count > 0:
        status = py_member_formal(signature, 0, first, kind, null())
    if status == 0 and count > 1:
        status = py_member_formal(signature, 1, second, kind, default)
    captures = null()
    if status == 0:
        captures = py_tuple_new(2)
    if ptr_is_null(captures) == 0:
        inner = py_tuple_new(0 if ptr_is_null(inner_value) != 0 else 1)
        if ptr_is_null(inner_value) == 0:
            py_tuple_set_item(inner, 0, inner_value)
        py_tuple_set_item(captures, 0, inner)
        py_decref(inner)
        py_tuple_set_item(captures, 1, signature)
    py_decref(signature)
    return captures


def _member_captures(member: int):
    """The captures of a member of ABCMeta with the formals CPython's
    function has. NEW."""
    if member == _INSTANCE_CHECK:
        return _function_captures(cstr("cls"), cstr("instance"), 0, null(), null())
    if member == _DUMP_REGISTRY:
        return _function_captures(cstr("cls"), cstr("file"), 0, global_load_ptr("py_None"), null())
    if member == _REGISTRY_CLEAR or member == _CACHES_CLEAR:
        return _function_captures(cstr("cls"), null(), 0, null(), null())
    return _function_captures(cstr("cls"), cstr("subclass"), 0, null(), null())


def _none_unless(status: int):
    """None for status 0, else NULL for the exception that is set. NEW."""
    if status != 0:
        return null()
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


def _call_checked(cls, operand, member: int):
    """Member ``member`` on the class ``cls``; a NEW result, or NULL."""
    if member == _REGISTER:
        if _register(cls, operand) != 0:
            return null()
        # The class itself, so register works as a decorator.
        py_incref(operand)
        return operand
    if member == _INSTANCE_CHECK or member == _SUBCLASS_CHECK:
        matched: int = 0
        if member == _INSTANCE_CHECK:
            matched = py_abc_instance_check(cls, operand)
        else:
            matched = py_abc_subclass_check(cls, operand)
        return null() if matched < 0 else py_bool_from_bit(matched)
    if member == _DUMP_REGISTRY:
        return _none_unless(_dump_registry(cls, operand))
    if member == _REGISTRY_CLEAR:
        return _none_unless(_reset_registry(cls))
    if member == _CACHES_CLEAR:
        return _none_unless(_reset_caches(cls))
    if member == _INIT:
        return _none_unless(py_class_init_abc(cls, null(), 0, 1))
    return _dump(cls)


def _member_call(args, member: int):
    cls = py_tuple_get(args, 0)
    operand = null()
    if py_tuple_len(args) > 1:
        operand = py_tuple_get(args, 1)
    result = null()
    if _is_class(cls) != 0:
        result = _call_checked(cls, operand, member)
    else:
        py_builtin_member_receiver_error(0, cstr("ABCMeta"), _member_name(member), cls)
    if ptr_is_null(operand) == 0:
        py_decref(operand)
    py_decref(cls)
    return result


def _function_call(args, member: int):
    """A function of ``_abc``: it takes the classes ABCMeta manages."""
    cls = py_tuple_get(args, 0)
    operand = null()
    if py_tuple_len(args) > 1:
        operand = py_tuple_get(args, 1)
    result = null()
    if member == _INIT and _is_class(cls) != 0:
        result = _call_checked(cls, operand, member)
    elif _is_managed(cls) != 0:
        result = _call_checked(cls, operand, member)
    if ptr_is_null(operand) == 0:
        py_decref(operand)
    py_decref(cls)
    return result


def _register_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _REGISTER)


def _instance_check_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _INSTANCE_CHECK)


def _subclass_check_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _SUBCLASS_CHECK)


def _dump_registry_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _DUMP_REGISTRY)


def _registry_clear_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _REGISTRY_CLEAR)


def _caches_clear_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _member_call(args, _CACHES_CLEAR)


def _set_text(target, name, text) -> int:
    """``target.<name> = text`` for static texts; 0, or -1."""
    value = _text(text)
    if ptr_is_null(value) != 0:
        return -1
    status: int = py_obj_setattr(target, name, value)
    py_decref(value)
    return status


@c_abi_export("py_abc_metaclass_fill")
def py_abc_metaclass_fill(metaclass) -> int:
    """Install the members in the new ABCMeta; 0, or -1."""
    member: int = _REGISTER
    while member < _METACLASS_MEMBERS:
        captures = _member_captures(member)
        if ptr_is_null(captures) != 0:
            return -1
        name = _member_name(member)
        function = null()
        if member == _REGISTER:
            function = py_func_new_named(_register_entry, captures, name)
        elif member == _INSTANCE_CHECK:
            function = py_func_new_named(_instance_check_entry, captures, name)
        elif member == _SUBCLASS_CHECK:
            function = py_func_new_named(_subclass_check_entry, captures, name)
        elif member == _DUMP_REGISTRY:
            function = py_func_new_named(_dump_registry_entry, captures, name)
        elif member == _REGISTRY_CLEAR:
            function = py_func_new_named(_registry_clear_entry, captures, name)
        else:
            function = py_func_new_named(_caches_clear_entry, captures, name)
        py_decref(captures)
        if ptr_is_null(function) != 0:
            return -1
        status: int = _set_text(function, cstr("__qualname__"), _member_qualname(member))
        status = status | _set_text(function, cstr("__module__"), cstr("abc"))
        status = status | _set_text(function, cstr("__doc__"), _member_doc(member))
        status = status | py_class_setattr_raw(metaclass, name, function)
        # isinstance() and issubclass() look in the method table, attribute
        # access in the namespace.
        py_class_add_method(metaclass, name, function)
        py_decref(function)
        if status != 0:
            return -1
        member = member + 1
    doc = _text(cstr(
        "Metaclass for defining Abstract Base Classes (ABCs).\n\nUse this metaclass to create an ABC.  An ABC can be "
        "subclassed\ndirectly, and then acts as a mix-in class.  You can also register\nunrelated concrete classes "
        "(even built-in classes) and unrelated\nABCs as 'virtual subclasses' -- these and their descendants will\nbe "
        "considered subclasses of the registering ABC by the built-in\nissubclass() function, but the registering ABC "
        "won't show up in\ntheir MRO (Method Resolution Order) nor will method\nimplementations defined by the "
        "registering ABC be callable (not\neven via super()).\n"))
    if ptr_is_null(doc) != 0:
        return -1
    member = py_class_setattr_raw(metaclass, cstr("__doc__"), doc)
    py_decref(doc)
    return member


# ---- the module abc ----------------------------------------------------------------


def _mark(function) -> int:
    """``function.__isabstractmethod__ = True``; 0, or -1."""
    return py_obj_setattr(function, cstr("__isabstractmethod__"), global_load_ptr("py_True"))


@c_abi_export("pcc_abc_abstractmethod_entry")
def _abstractmethod_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    function = py_tuple_get(args, 0)
    if _mark(function) != 0:
        py_decref(function)
        return null()
    return function


define_global_i64_array("pcc_abstractmethod_vector", 0, 1)


@c_abi_export("pcc_abstractmethod_frame_entry")
def _abstractmethod_frame_entry(frame: c_ptr) -> c_ptr:
    """The binder owns the argument through the setter, which can call
    Python. Acquire the return owner only after a successful write.
    """
    if _mark(load_ptr(frame, C_POINTER_SIZE)) != 0:
        return null()
    function = load_ptr(frame, C_POINTER_SIZE)
    py_incref(function)
    return function


@c_abi_export("pcc_abc_decorator_init_entry")
def _decorator_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """``__init__`` of abstractclassmethod and abstractstaticmethod, whose
    class ``captures`` holds: mark the function, then the base's __init__."""
    function = py_tuple_get(args, 1)
    if _mark(function) != 0:
        py_decref(function)
        return null()
    receiver = py_tuple_get(args, 0)
    cls = py_tuple_get(captures, 0)
    start = py_type_builtin(receiver)
    result = null()
    initialize = py_super_getattr(start, cls, receiver, cstr("__init__"))
    if ptr_is_null(initialize) == 0:
        operands = py_tuple_new(1)
        if ptr_is_null(operands) == 0:
            py_tuple_set_item(operands, 0, function)
            result = py_obj_call(initialize, operands, null())
            py_decref(operands)
        py_decref(initialize)
    if ptr_is_null(start) == 0:
        py_decref(start)
    py_decref(cls)
    py_decref(receiver)
    py_decref(function)
    return result


@c_abi_export("pcc_abc_update_abstractmethods_entry")
def _update_abstractmethods_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # A class ABCMeta does not manage is returned unchanged.
    cls = py_tuple_get(args, 0)
    if _is_class(cls) != 0 and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _ABC_MANAGED_CLASS_FLAG) != 0:
        if py_class_update_abstractmethods(cls) != 0:
            py_decref(cls)
            return null()
    return cls


@c_abi_export("pcc_abc_get_cache_token_entry")
def _get_cache_token_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return py_int_from_i64(atomic_load_i32(global_addr("pcc_abc_registrations"), 0, "acquire"))


@c_abi_export("pcc_abc_init_entry")
def _abc_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _function_call(args, _INIT)


@c_abi_export("pcc_abc_register_entry")
def _abc_register_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _function_call(args, _REGISTER)


@c_abi_export("pcc_abc_instancecheck_entry")
def _abc_instancecheck_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _function_call(args, _INSTANCE_CHECK)


@c_abi_export("pcc_abc_subclasscheck_entry")
def _abc_subclasscheck_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _function_call(args, _SUBCLASS_CHECK)


@c_abi_export("pcc_abc_get_dump_entry")
def _abc_get_dump_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _function_call(args, _GET_DUMP)


@c_abi_export("pcc_abc_reset_registry_entry")
def _abc_reset_registry_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _function_call(args, _REGISTRY_CLEAR)


@c_abi_export("pcc_abc_reset_caches_entry")
def _abc_reset_caches_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _function_call(args, _CACHES_CLEAR)


def _publish(name, value) -> int:
    """Bind ``name`` in abc to ``value``, which is taken over; 0, or -1."""
    if ptr_is_null(value) != 0:
        return -1
    status: int = py_module_attr_set(cstr("abc"), name, value)
    py_decref(value)
    return status


def _publish_function(name, formal, entry, doc) -> int:
    """A function of abc written in Python."""
    captures = _function_captures(formal, null(), 0, null(), null())
    if ptr_is_null(captures) != 0:
        return -1
    function = py_func_new_named(entry, captures, name)
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return -1
    if ptr_eq(entry, function_addr("pcc_abc_abstractmethod_entry")) != 0:
        descriptor = global_addr("pcc_abstractmethod_vector")
        atomic_store_i64(descriptor, 0, ptr_to_int(function_addr("pcc_abstractmethod_frame_entry")), "release")
        py_func_set_vector_entry(function, descriptor)
    if _set_text(function, cstr("__module__"), cstr("abc")) != 0 or _set_text(function, cstr("__doc__"), doc) != 0:
        py_decref(function)
        return -1
    return _publish(name, function)


def _publish_builtin(name, second, entry, doc) -> int:
    """A builtin function of ``_abc``, which abc imports."""
    first = cstr("self")
    if ptr_eq(entry, function_addr("pcc_abc_get_cache_token_entry")) != 0:
        first = null()
    captures = _function_captures(first, second, 1, null(), null())
    if ptr_is_null(captures) != 0:
        return -1
    candidate = py_func_new_named(entry, captures, name)
    py_decref(captures)
    if ptr_is_null(candidate) != 0:
        return -1
    if _set_text(candidate, cstr("__doc__"), doc) != 0:
        py_decref(candidate)
        return -1
    function = py_builtin_function_publish_in(candidate, cstr("_abc"), name, name)
    py_decref(candidate)
    return _publish(name, function)


def _namespace_set(namespace, name, value) -> int:
    """``namespace[name] = value`` with an owned value; 0, or -1."""
    key = _text(name)
    if ptr_is_null(value) != 0 or ptr_is_null(key) != 0:
        return -1
    py_dict_set(namespace, key, value)
    py_decref(value)
    py_decref(key)
    return -1 if py_err_occurred() != 0 else 0


def _set_decorator_init(cls, qualname) -> int:
    captures = _function_captures(cstr("self"), cstr("callable"), 0, null(), cls)
    if ptr_is_null(captures) != 0:
        return -1
    function = py_func_new_named(function_addr("pcc_abc_decorator_init_entry"), captures, cstr("__init__"))
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return -1
    status: int = _set_text(function, cstr("__qualname__"), qualname)
    status = status | _set_text(function, cstr("__module__"), cstr("abc"))
    status = status | py_obj_setattr(cls, cstr("__init__"), function)
    py_decref(function)
    return status


def _publish_decorator(name, tag: int, init_qualname, doc) -> int:
    """The class ``name``, derived from the builtin class of ``tag``."""
    namespace = py_dict_new()
    bases = py_tuple_new(1)
    name_object = _text(name)
    if ptr_is_null(namespace) != 0 or ptr_is_null(bases) != 0 or ptr_is_null(name_object) != 0:
        return -1
    base = py_builtin_type_for_tag(tag)
    py_tuple_set_item(bases, 0, base)
    py_decref(base)
    status: int = _namespace_set(namespace, cstr("__module__"), _text(cstr("abc")))
    status = status | _namespace_set(namespace, cstr("__doc__"), _text(doc))
    status = status | _namespace_set(namespace, cstr("__isabstractmethod__"), py_bool_from_bit(1))
    cls = null()
    if status == 0:
        metatype = py_builtin_type_for_tag(PY_TYPE_CLASS)
        cls = py_type_new_from_objects(metatype, name_object, bases, namespace, null())
        py_decref(metatype)
    py_decref(name_object)
    py_decref(bases)
    py_decref(namespace)
    if ptr_is_null(cls) != 0:
        return -1
    if ptr_is_null(init_qualname) == 0 and _set_decorator_init(cls, init_qualname) != 0:
        py_decref(cls)
        return -1
    return _publish(name, cls)


def _publish_decorators() -> int:
    status: int = _publish_function(
        cstr("abstractmethod"), cstr("funcobj"), function_addr("pcc_abc_abstractmethod_entry"), cstr(
            "A decorator indicating abstract methods.\n\nRequires that the metaclass is ABCMeta or derived from it.  "
            "A\nclass that has a metaclass derived from ABCMeta cannot be\ninstantiated unless all of its abstract "
            "methods are overridden.\nThe abstract methods can be called using any of the normal\n'super' call "
            "mechanisms.  abstractmethod() may be used to declare\nabstract methods for properties and descriptors."
            "\n\nUsage:\n\n    class C(metaclass=ABCMeta):\n        @abstractmethod\n"
            "        def my_abstract_method(self, arg1, arg2, argN):\n            ...\n"))
    if status == 0:
        status = _publish_decorator(
            cstr("abstractclassmethod"), PY_TYPE_CLASSMETHOD, cstr("abstractclassmethod.__init__"), cstr(
                "A decorator indicating abstract classmethods.\n\nDeprecated, use 'classmethod' with "
                "'abstractmethod' instead:\n\n    class C(ABC):\n        @classmethod\n        @abstractmethod\n"
                "        def my_abstract_classmethod(cls, ...):\n            ...\n\n"))
    if status == 0:
        status = _publish_decorator(
            cstr("abstractstaticmethod"), PY_TYPE_STATICMETHOD, cstr("abstractstaticmethod.__init__"), cstr(
                "A decorator indicating abstract staticmethods.\n\nDeprecated, use 'staticmethod' with "
                "'abstractmethod' instead:\n\n    class C(ABC):\n        @staticmethod\n        @abstractmethod\n"
                "        def my_abstract_staticmethod(...):\n            ...\n\n"))
    if status == 0:
        status = _publish_decorator(
            cstr("abstractproperty"), PY_TYPE_PROPERTY, null(), cstr(
                "A decorator indicating abstract properties.\n\nDeprecated, use 'property' with "
                "'abstractmethod' instead:\n\n    class C(ABC):\n        @property\n        @abstractmethod\n"
                "        def my_abstract_property(self):\n            ...\n\n"))
    if status == 0:
        status = _publish_function(
            cstr("update_abstractmethods"), cstr("cls"), function_addr("pcc_abc_update_abstractmethods_entry"), cstr(
                "Recalculate the set of abstract methods of an abstract class.\n\nIf a class has had one of its "
                "abstract methods implemented after the\nclass was created, the method will not be considered "
                "implemented until\nthis function is called. Alternatively, if a new abstract method has been\nadded "
                "to the class, it will only be considered an abstract method of the\nclass after this function is "
                "called.\n\nThis function should be called before any use is made of the class,\nusually in class "
                "decorators that add methods to the subject class.\n\nReturns cls, to allow usage as a class "
                "decorator.\n\nIf cls is not an instance of ABCMeta, does nothing.\n"))
    return status


def _publish_builtins() -> int:
    status: int = _publish_builtin(
        cstr("get_cache_token"), null(), function_addr("pcc_abc_get_cache_token_entry"), cstr(
            "Returns the current ABC cache token.\n\nThe token is an opaque object (supporting equality testing) "
            "identifying\nthe current version of the ABC cache for virtual subclasses.  The token\nchanges with "
            "every call to register() on any ABC."))
    if status == 0:
        status = _publish_builtin(cstr("_abc_init"), null(), function_addr("pcc_abc_init_entry"), cstr(
            "Internal ABC helper for class set-up. Should be never used outside abc module."))
    if status == 0:
        status = _publish_builtin(cstr("_abc_register"), cstr("subclass"), function_addr("pcc_abc_register_entry"),
                                  cstr("Internal ABC helper for subclasss registration. Should be never used outside "
                                       "abc module."))
    if status == 0:
        status = _publish_builtin(
            cstr("_abc_instancecheck"), cstr("instance"), function_addr("pcc_abc_instancecheck_entry"),
            cstr("Internal ABC helper for instance checks. Should be never used outside abc module."))
    if status == 0:
        status = _publish_builtin(
            cstr("_abc_subclasscheck"), cstr("subclass"), function_addr("pcc_abc_subclasscheck_entry"),
            cstr("Internal ABC helper for subclasss checks. Should be never used outside abc module."))
    if status == 0:
        status = _publish_builtin(cstr("_get_dump"), null(), function_addr("pcc_abc_get_dump_entry"), cstr(
            "Internal ABC helper for cache and registry debugging.\n\nReturn shallow copies of registry, of both "
            "caches, and\nnegative cache version. Don't call this function directly,\ninstead use "
            "ABC._dump_registry() for a nice repr."))
    if status == 0:
        status = _publish_builtin(cstr("_reset_registry"), null(), function_addr("pcc_abc_reset_registry_entry"), cstr(
            "Internal ABC helper to reset registry of a given class.\n\nShould be only used by refleak.py"))
    if status == 0:
        status = _publish_builtin(cstr("_reset_caches"), null(), function_addr("pcc_abc_reset_caches_entry"), cstr(
            "Internal ABC helper to reset both caches of a given class.\n\nShould be only used by refleak.py"))
    return status


@c_abi_export("py_abc_module_init")
def py_abc_module_init() -> None:
    """Fill the importer's abc namespace with the runtime's definitions."""
    cls = py_abc_class()
    if ptr_is_null(cls) != 0:
        return
    status: int = py_module_attr_set(cstr("abc"), cstr("ABC"), cls)
    if status == 0:
        status = _publish(cstr("ABCMeta"), py_class_metaclass(cls))
    if status == 0:
        status = _publish(cstr("__doc__"), _text(cstr("Abstract Base Classes (ABCs) according to PEP 3119.")))
    if status == 0:
        status = _publish_decorators()
    if status == 0:
        status = _publish_builtins()
    if status != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(_EXC_MEMORY_ERROR, cstr("abc: out of memory")))


@c_abi_export("py_abc_member")
def py_abc_member(name):
    """Member ``name`` of abc: a new reference, or NULL with an exception set."""
    module = py_abc_module()
    if ptr_is_null(module) != 0:
        return null()
    value = py_obj_getattr(module, name)
    py_decref(module)
    return value


@c_abi_export("py_abc_module")
def py_abc_module():
    """A NEW reference to the module whose initializer lives in the runtime."""
    name = cstr("abc")
    cached = py_sys_modules_import_cached(name)
    if ptr_is_null(cached) == 0 or py_err_occurred() != 0:
        return cached
    if py_compiled_module_register_init(name, function_addr("py_abc_module_init")) != 0:
        py_raise_owned(py_exc_new(_EXC_MEMORY_ERROR, cstr("abc: out of memory")))
        return null()
    return py_compiled_module_import_by_name(name)
