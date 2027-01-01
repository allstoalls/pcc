"""Members of the classes of the builtin iterators, generators and coroutines.

py_iter_class_add_members gives them the methods that step them. Their
instances find the same methods without a look at the class.

``__length_hint__`` tells how many items are left. The iterators of py_iter
have it, except those over a memoryview or a callable, as in CPython.

py_iterable_ask_length asks an iterable for its length where CPython does. The
runtime needs no estimate, but the methods that give it are the program's.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PYCLASSOBJECT_NAME_OFFSET, PY_FLAG_ITER_DICT, PY_FLAG_ITER_SET, PY_TYPE_GEN, PY_TYPE_INSTANCE, PY_TYPE_ITER, PY_TYPE_MEMORYVIEW,
    PY_TYPE_USER_CLASS_START,
    PY_TYPE_BOOL, PY_TYPE_CLASS, PY_TYPE_INT, PY_TYPE_NONE, PYOBJECTHEADER_FLAGS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
)

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, define_global_i32, global_addr, global_load_ptr, is_tagged_int, load_i32, load_i64, load_ptr, null,
    ptr_add, ptr_eq, ptr_is_null, stack_alloc, store_i32, store_i64, store_ptr, untag_int,
)

pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_captures_of = extern("py_builtin_member_captures_of", (c_ptr,), c_ptr)
py_coroutine_bound_method = extern("py_coroutine_bound_method", (c_ptr, c_int64), c_ptr)
py_obj_isinstance_real = extern("py_obj_isinstance_real", (c_ptr, c_ptr), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_next = extern("py_obj_next", (c_ptr,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_publish_owned_root = extern("pcc_gc_publish_owned_root", (c_ptr,), c_int64)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_iter_adapter_kind = extern("py_iter_adapter_kind", (c_ptr,), c_int64)
py_number_payload = extern("py_number_payload", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_builtin_len = extern("py_builtin_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_raise_conversion_result_error = extern("py_raise_conversion_result_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_named_error = extern("py_raise_named_error", (c_int64, c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_set_len = extern("py_set_len", (c_ptr,), c_int64)
py_user_len_dispatch = extern("py_user_len_dispatch", (c_ptr, c_ptr), c_int64)
py_user_special_dispatch = extern(
    "py_user_special_dispatch", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_ptr)

# Kinds of py_iter's adapters.
_REVERSED = 4
_DICT_REVERSE = 6
_RANGE_ITER = 7
_LONGRANGE_ITER = 9


# What _protocol_call does, in the order of the methods of py_coroutine.py
# from _STEP_METHOD on.
_STEP_ITER = 0
_STEP_NEXT = 1
_STEP_METHOD = 2
_STEP_AWAIT = 5


def _steps_natively(receiver) -> int:
    """Whether py_obj_next steps ``receiver`` without a method of its class."""
    if is_tagged_int(receiver) != 0:
        return 0
    tag: int = load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_ITER or tag == PY_TYPE_GEN:
        return 1
    return 1 if py_iter_adapter_kind(receiver) >= 0 else 0


def _protocol_call(captures, args, name, step: int):
    """A member of the class in the captures, called with its receiver."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    cls = py_tuple_get(captures, 0)
    owner = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    kind: int = 1 if step >= _STEP_METHOD and step != _STEP_AWAIT else 0
    result = null()
    # A bound method of py_coroutine.py checks its arguments itself.
    if py_builtin_member_begin(args, slots, owner, name, kind, -1 if kind != 0 else 0) == 0:
        receiver = load_ptr(slots, 0)
        if py_obj_isinstance_real(receiver, cls) == 0 or step < _STEP_METHOD and _steps_natively(receiver) == 0:
            py_builtin_member_receiver_error(kind, owner, name, receiver)
        elif step == _STEP_ITER:
            py_incref(receiver)
            result = receiver
        elif step == _STEP_NEXT:
            result = py_obj_next(receiver)
        else:
            method = py_coroutine_bound_method(receiver, step - _STEP_METHOD)
            if ptr_is_null(method) == 0:
                result = py_obj_call(method, load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 2 * C_POINTER_SIZE))
                py_decref(method)
    py_builtin_member_end(slots)
    py_decref(cls)
    return result


def _iter_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _protocol_call(captures, args, cstr("__iter__"), _STEP_ITER)


def _next_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _protocol_call(captures, args, cstr("__next__"), _STEP_NEXT)


def _send_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _protocol_call(captures, args, cstr("send"), _STEP_METHOD)


def _throw_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _protocol_call(captures, args, cstr("throw"), _STEP_METHOD + 1)


def _close_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _protocol_call(captures, args, cstr("close"), _STEP_METHOD + 2)


def _await_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _protocol_call(captures, args, cstr("__await__"), _STEP_AWAIT)


def _add_member(cls, name, function) -> int:
    if ptr_is_null(function) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, name, function)
    py_decref(function)
    return -1 if status != 0 else 0


@c_abi_export("py_iter_class_add_members")
def py_iter_class_add_members(cls, members: int) -> int:
    """Give the class of a builtin iterator, generator or coroutine
    ``__iter__`` and ``__next__`` (1), ``send``, ``throw`` and ``close`` (2),
    ``__await__`` (4); -1 with an exception."""
    captures = py_builtin_member_captures_of(cls)
    if ptr_is_null(captures) != 0:
        return -1
    status: int = 0
    if (members & 1) != 0:
        status = _add_member(cls, cstr("__iter__"), py_func_new_bound(
            _iter_entry, captures, cstr("__iter__"), null()))
        status |= _add_member(cls, cstr("__next__"), py_func_new_bound(
            _next_entry, captures, cstr("__next__"), null()))
    if (members & 2) != 0:
        status |= _add_member(cls, cstr("send"), py_func_new_bound(_send_entry, captures, cstr("send"), null()))
        status |= _add_member(cls, cstr("throw"), py_func_new_bound(_throw_entry, captures, cstr("throw"), null()))
        status |= _add_member(cls, cstr("close"), py_func_new_bound(_close_entry, captures, cstr("close"), null()))
    if (members & 4) != 0:
        status |= _add_member(cls, cstr("__await__"), py_func_new_bound(
            _await_entry, captures, cstr("__await__"), null()))
    py_decref(captures)
    return -1 if status != 0 else 0


def _sequence_left(iterator) -> int:
    """For a PY_TYPE_ITER object; -1 when it has no hint."""
    if load_i64(iterator, 24) < 0:  # iter(callable, sentinel)
        return -1
    flags: int = load_i32(iterator, PYOBJECTHEADER_FLAGS_OFFSET)
    source = pcc_gc_load_ptr(iterator, ptr_add(iterator, 16))
    if ptr_is_null(source) != 0:
        return 0
    if (flags & PY_FLAG_ITER_DICT) != 0:
        return load_i64(iterator, 48) if py_dict_len(source) == load_i64(iterator, 40) else 0
    if (flags & PY_FLAG_ITER_SET) != 0:
        if py_set_len(pcc_gc_load_ptr(iterator, ptr_add(iterator, 32))) != load_i64(iterator, 40):
            return 0
    if is_tagged_int(source) == 0 and load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_MEMORYVIEW:
        return -1
    left: int = py_obj_len(source) - load_i64(iterator, 24)
    return left if left > 0 else 0


def _reverse_left(iterator, kind: int):
    """NEW int for reversed(), a reversed list or dict, or a range iterator."""
    if kind == _RANGE_ITER or kind == _LONGRANGE_ITER:
        return py_obj_getattr(iterator, cstr("__pcc_left__"))
    sequence = py_obj_getattr(iterator, cstr("__pcc_source__"))
    if ptr_is_null(sequence) != 0:
        return null()
    left: int = 0
    if ptr_eq(sequence, global_load_ptr("py_None")) == 0:
        at = py_obj_getattr(iterator, cstr("__pcc_at__"))
        if ptr_is_null(at) == 0:
            left = py_obj_index_i64(at) + 1
            py_decref(at)
        if kind != _DICT_REVERSE and py_err_occurred() == 0 and left > py_obj_len(sequence):
            left = 0
    py_decref(sequence)
    if py_err_occurred() != 0:
        return null()
    return py_int_from_i64(left)


def _length_hint_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    result = null()
    owner = cstr("iterator")
    if py_builtin_member_begin(args, slots, owner, cstr("__length_hint__"), 1, 0) == 0:
        receiver = load_ptr(slots, 0)
        left: int = -1
        kind: int = -1
        if is_tagged_int(receiver) == 0:
            if load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_ITER:
                left = _sequence_left(receiver)
            else:
                kind = py_iter_adapter_kind(receiver)
        if left >= 0:
            result = py_int_from_i64(left)
        elif kind >= _REVERSED:
            result = _reverse_left(receiver, kind)
        elif py_err_occurred() == 0:
            py_builtin_member_receiver_error(1, owner, cstr("__length_hint__"), receiver)
    py_builtin_member_end(slots)
    return result


@c_abi_export("py_iter_class_add_hint")
def py_iter_class_add_hint(cls) -> int:
    """Give the class of a builtin iterator its ``__length_hint__``; -1 with
    an exception."""
    captures = py_builtin_member_captures()
    if ptr_is_null(captures) != 0:
        return -1
    function = py_func_new_bound(_length_hint_entry, captures, cstr("__length_hint__"), null())
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, cstr("__length_hint__"), function)
    py_decref(function)
    return status


define_global_i32("pcc_length_hint_owned_map", 1)


def _type_error_ignored() -> int:
    """Clear a pending TypeError; 0 with any other exception, which stays."""
    if py_exc_matches(py_current_exception(), py_exc_builtin_class(3)) == 0:
        return 0
    py_clear_exception()
    return 1


def _check_hint(source, hint) -> int:
    """The number that a ``__length_hint__`` gives: -1 for NotImplemented, or with what CPython raises for a result
    that it refuses."""
    if ptr_eq(hint, global_load_ptr("py_NotImplemented")) != 0:
        return -1
    left: int = -1
    if is_tagged_int(hint) != 0:
        left = untag_int(hint)
    else:
        tag: int = load_i32(hint, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if tag == PY_TYPE_BOOL:
            return py_obj_truthy(hint)
        number = hint
        if tag != PY_TYPE_INT:
            number = py_number_payload(hint)
        if (ptr_is_null(number) != 0 or is_tagged_int(number) == 0
                and load_i32(number, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_INT):
            py_raise_conversion_result_error(source, cstr(".__length_hint__() must return an int, not "), hint)
            return -1
        overflow = stack_alloc(4)
        store_i32(overflow, 0, 0)
        left = py_int_to_i64(number, overflow)
        if load_i32(overflow, 0) != 0:
            py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C ssize_t")))
            return -1
    if left < 0:
        py_raise_named_error(2, cstr(""), source, cstr(".__length_hint__() must return a non-negative int"))
        return -1
    return left


@c_abi_export("py_obj_length_hint")
def py_obj_length_hint(source_slot, default: int) -> int:
    """``operator.length_hint`` of the object in a slot that keeps it alive, or -1 with an exception."""
    length: int = py_builtin_len(load_ptr(source_slot, 0))
    if py_err_occurred() == 0:
        return length
    if _type_error_ignored() == 0:
        return -1
    source = load_ptr(source_slot, 0)
    slots = stack_alloc(C_POINTER_SIZE)
    store_ptr(slots, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_length_hint_owned_map"), slots)
    tag: int = 0 if is_tagged_int(source) != 0 else load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        handled = stack_alloc(C_POINTER_SIZE)
        store_i64(handled, 0, 0)
        store_ptr(slots, 0, py_user_special_dispatch(
            source, cstr("__length_hint__"), null(), null(), 0, 0, null(), handled))
    elif tag != PY_TYPE_CLASS and tag != PY_TYPE_NONE:
        method = py_obj_getattr_maybe(source, cstr("__length_hint__"))
        if ptr_is_null(method) == 0:
            args = py_tuple_new(0)
            if ptr_is_null(args) == 0:
                store_ptr(slots, 0, py_obj_call(method, args, null()))
                py_decref(args)
            py_decref(method)
    found: int = default
    if ptr_is_null(load_ptr(slots, 0)) != 0:
        if py_err_occurred() != 0 and _type_error_ignored() == 0:
            found = -1
    elif pcc_gc_publish_owned_root(slots) == 0:
        found = _check_hint(load_ptr(source_slot, 0), load_ptr(slots, 0))
        if found < 0 and py_err_occurred() == 0:
            found = default
    pcc_gc_store_root(slots, null())
    pcc_gc_frame_leave(slots)
    return found


def _object_of_iterator(source):
    """The object of the program that a sequence iterator goes through, a NEW
    reference, or NULL."""
    if is_tagged_int(source) != 0 or load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_ITER:
        return null()
    if load_i64(source, 24) < 0:  # iter(callable, sentinel)
        return null()
    found = pcc_gc_load_ptr(source, ptr_add(source, 16))
    if ptr_is_null(found) != 0 or is_tagged_int(found) != 0:
        return null()
    tag: int = load_i32(found, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return null()
    py_incref(found)
    return found


def _asks_nothing(source) -> int:
    """1 for a generator and for the builtin iterators whose length CPython
    gets, if they have one, without the program's code or an exception."""
    if is_tagged_int(source) != 0:
        return 0
    if load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_GEN:
        return 1
    kind: int = py_iter_adapter_kind(source)
    return 1 if kind >= 0 and kind != _REVERSED and kind != _LONGRANGE_ITER else 0


@c_abi_export("py_iterable_ask_length")
def py_iterable_ask_length(source_slot) -> int:
    """Call the ``__len__``, else the ``__length_hint__``, of the iterable in a
    slot that keeps it alive. 0, or -1 with the exception. CPython sizes the
    result with the answer; a TypeError means that there is none."""
    if _asks_nothing(load_ptr(source_slot, 0)) != 0:
        return 0
    handled = stack_alloc(C_POINTER_SIZE)
    store_i64(handled, 0, 0)
    stepped = _object_of_iterator(load_ptr(source_slot, 0))
    if ptr_is_null(stepped) == 0:
        # CPython's iterator over an object with __getitem__ asks the object.
        py_user_len_dispatch(stepped, handled)
        py_decref(stepped)
        return 0 if py_err_occurred() == 0 or _type_error_ignored() != 0 else -1
    py_user_len_dispatch(load_ptr(source_slot, 0), handled)
    if py_err_occurred() != 0:
        if _type_error_ignored() == 0:
            return -1
    elif load_i64(handled, 0) != 0:
        return 0
    slots = stack_alloc(C_POINTER_SIZE)
    store_ptr(slots, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_length_hint_owned_map"), slots)
    store_i64(handled, 0, 0)
    store_ptr(slots, 0, py_user_special_dispatch(
        load_ptr(source_slot, 0), cstr("__length_hint__"), null(), null(), 0, 0, null(), handled))
    if ptr_is_null(load_ptr(slots, 0)) != 0:
        if py_err_occurred() != 0:
            _type_error_ignored()
    elif pcc_gc_publish_owned_root(slots) == 0:
        _check_hint(load_ptr(source_slot, 0), load_ptr(slots, 0))
    pcc_gc_store_root(slots, null())
    pcc_gc_frame_leave(slots)
    return 0 if py_err_occurred() == 0 else -1
