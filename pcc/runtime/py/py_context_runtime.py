"""pcc-Python owner for synchronous context-manager runtime entrypoints."""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_FUNC

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_ptr1,
    call_ptr4,
    cstr,
    define_global_i32,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    null,
    ptr_is_null,
    stack_alloc,
    store_ptr,
)


py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
py_instance_is_plain_context = extern("py_instance_is_plain_context", (c_ptr,), c_int64)
py_instance_special_function = extern("py_instance_special_function", (c_ptr, c_int64, c_ptr), c_ptr)
py_instance_exit_function = extern(
    "py_instance_exit_function", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_func_call = extern("py_func_call", (c_ptr, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_gc_pointer_is_managed = extern("pcc_gc_pointer_is_managed", (c_ptr,), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_tls_exc_set = extern("py_tls_exc_set", (c_ptr,), c_void)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_incref = extern("py_incref", (c_ptr,), c_void)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
py_handled_context_push = extern("py_handled_context_push", (c_ptr, c_ptr), c_void)
py_handled_context_pop = extern("py_handled_context_pop", (c_ptr,), c_int64)
py_cleanup_one_root_preserving_exception = extern(
    "py_cleanup_one_root_preserving_exception", (c_ptr,), c_void
)

define_global_i32("pcc_context_exit_frame_map", 1)


def _require_result(result, helper_name, message):
    if ptr_is_null(result):
        py_runtime_error_if_unset(helper_name, message)
    return result


def _is_bound_func(method) -> bool:
    if ptr_is_null(method) or is_tagged_int(method):
        return False
    return load_i32(method, 8) == PY_TYPE_FUNC


def _call_object(method, first, second, third):
    """``method()`` or, with a non-NULL ``first``, ``method(first, second,
    third)`` for a callable that is neither a function nor the address of
    native code: the lookup has bound it already."""
    args = py_tuple_new(0 if ptr_is_null(first) else 3)
    if ptr_is_null(args):
        return _require_result(
            null(),
            cstr("py_tuple_new"),
            cstr("a context method could not allocate its argument tuple"),
        )
    if not ptr_is_null(first):
        py_tuple_set_item(args, 0, first)
        py_tuple_set_item(args, 1, second)
        py_tuple_set_item(args, 2, third)
    result = py_obj_call(method, args, null())
    if ptr_is_null(result):
        # Before the release below can run a finalizer.
        _require_result(
            null(),
            cstr("py_obj_call"),
            cstr("a context method returned NULL without setting an exception"),
        )
    py_decref(args)
    return result


def _call_enter_method(method, manager):
    if ptr_is_null(method):
        return _require_result(
            null(),
            cstr("call_unary_method"),
            cstr("context __enter__ dispatch received NULL method"),
        )
    if _is_bound_func(method):
        args = py_tuple_new(0)
        if ptr_is_null(args):
            return _require_result(
                null(),
                cstr("py_tuple_new"),
                cstr("context __enter__ could not allocate its argument tuple"),
            )
        out = py_func_call(method, args)
        if ptr_is_null(out):
            _require_result(
                null(),
                cstr("context __enter__"),
                cstr("context __enter__ returned NULL without setting an exception"),
            )
        py_decref(args)
        return out
    if pcc_gc_pointer_is_managed(method) != 0:
        return _call_object(method, null(), null(), null())
    return _require_result(
        call_ptr1(method, manager),
        cstr("context __enter__"),
        cstr("context __enter__ returned NULL without setting an exception"),
    )


def _call_exit_method(method, manager, exc_type, exc, traceback):
    if ptr_is_null(method):
        return _require_result(
            null(),
            cstr("call_exit_method"),
            cstr("context __exit__ dispatch received NULL method"),
        )
    none = global_load_ptr("py_None")
    if ptr_is_null(exc_type):
        exc_type = none
    if ptr_is_null(exc):
        exc = none
    if ptr_is_null(traceback):
        traceback = none
    if _is_bound_func(method):
        args = py_tuple_new(3)
        if ptr_is_null(args):
            return _require_result(
                null(),
                cstr("py_tuple_new"),
                cstr("context __exit__ could not allocate its argument tuple"),
            )
        py_tuple_set_item(args, 0, exc_type)
        py_tuple_set_item(args, 1, exc)
        py_tuple_set_item(args, 2, traceback)
        out = py_func_call(method, args)
        if ptr_is_null(out):
            _require_result(
                null(),
                cstr("context __exit__"),
                cstr("context __exit__ returned NULL without setting an exception"),
            )
        py_decref(args)
        return out
    if pcc_gc_pointer_is_managed(method) != 0:
        return _call_object(method, exc_type, exc, traceback)
    return _require_result(
        call_ptr4(method, manager, exc_type, exc, traceback),
        cstr("context __exit__"),
        cstr("context __exit__ returned NULL without setting an exception"),
    )


def _has_method(manager, name) -> bool:
    method = py_obj_getattr_maybe(manager, name)
    if ptr_is_null(method):
        py_clear_exception()
        return False
    py_decref(method)
    return True


def _context_method(manager, name, missed, missed_with_hint):
    """NEW reference to ``manager``'s ``name`` method, or NULL with
    CPython's TypeError ``'<type>' object does not support the context
    manager protocol (missed <name> method)`` (``missed`` is that text from
    `` object``, ``missed_with_hint`` the one for an asynchronous context
    manager); an error other than AttributeError from the lookup propagates."""
    method = py_obj_getattr_maybe(manager, name)
    if not ptr_is_null(method):
        return method
    if py_err_occurred() != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:  # AttributeError
            return null()
        py_clear_exception()
    if _has_method(manager, cstr("__aenter__")) and _has_method(manager, cstr("__aexit__")):
        missed = missed_with_hint
    py_raise_type_named_error(cstr("'"), manager, missed)
    return null()


@c_abi_export("py_context_check")
def py_context_check(manager) -> int:
    """0 when ``manager`` has ``__exit__`` and ``__enter__``, else -1 with
    CPython's TypeError for the first one missing (``__exit__`` is looked
    up first). A with statement checks before entering, where CPython
    locates that error: at the context expression."""
    if ptr_is_null(manager):
        return -1
    if py_instance_is_plain_context(manager) != 0:
        return 0
    exit_method = _context_method(
        manager,
        cstr("__exit__"),
        cstr("' object does not support the context manager protocol (missed __exit__ method)"),
        cstr("' object does not support the context manager protocol (missed __exit__ method) but it supports the asynchronous context manager protocol. Did you mean to use 'async with'?"),
    )
    if ptr_is_null(exit_method):
        return -1
    py_decref(exit_method)
    enter_method = _context_method(
        manager,
        cstr("__enter__"),
        cstr("' object does not support the context manager protocol (missed __enter__ method)"),
        cstr("' object does not support the context manager protocol (missed __enter__ method) but it supports the asynchronous context manager protocol. Did you mean to use 'async with'?"),
    )
    if ptr_is_null(enter_method):
        return -1
    py_decref(enter_method)
    return 0


@c_abi_export("py_context_enter")
def py_context_enter(manager):
    if ptr_is_null(manager):
        return _require_result(
            null(),
            cstr("py_context_enter"),
            cstr("py_context_enter received NULL manager"),
        )
    if py_instance_is_plain_context(manager) != 0:
        handled = stack_alloc(8)
        entered = py_instance_special_function(manager, 11, handled)
        if load_i64(handled, 0) != 0:
            return entered
    # CPython looks __exit__ up before __enter__, and fails on the first
    # one missing.
    exit_method = _context_method(
        manager,
        cstr("__exit__"),
        cstr("' object does not support the context manager protocol (missed __exit__ method)"),
        cstr("' object does not support the context manager protocol (missed __exit__ method) but it supports the asynchronous context manager protocol. Did you mean to use 'async with'?"),
    )
    if ptr_is_null(exit_method):
        return null()
    py_decref(exit_method)
    method = _context_method(
        manager,
        cstr("__enter__"),
        cstr("' object does not support the context manager protocol (missed __enter__ method)"),
        cstr("' object does not support the context manager protocol (missed __enter__ method) but it supports the asynchronous context manager protocol. Did you mean to use 'async with'?"),
    )
    if ptr_is_null(method):
        return null()
    result = _call_enter_method(method, manager)
    if ptr_is_null(result):
        _require_result(
            null(),
            cstr("py_context_enter"),
            cstr("py_context_enter returned NULL without setting an exception"),
        )
    py_decref(method)
    return result


def _exit_result(manager, exc_type, exc, traceback):
    """NEW result of ``manager.__exit__(...)``, or NULL with its exception."""
    handled = stack_alloc(8)
    result = py_instance_exit_function(manager, exc_type, exc, traceback, handled)
    if load_i64(handled, 0) != 0:
        return result
    method = py_obj_getattr(manager, cstr("__exit__"))
    if ptr_is_null(method):
        return null()
    result = _call_exit_method(method, manager, exc_type, exc, traceback)
    if ptr_is_null(result):
        # Before the release below can run a finalizer.
        _require_result(
            null(),
            cstr("py_context_exit"),
            cstr("py_context_exit returned NULL without setting an exception"),
        )
    py_decref(method)
    return result


def _exit_result_handling(manager, exc_type, exc, traceback, pending):
    """The same while ``pending`` is the exception being handled: __exit__
    sees it in sys.exception(), and it is the context of what __exit__ raises."""
    record = stack_alloc(16)
    slot = stack_alloc(8)
    py_incref(pending)
    store_ptr(slot, 0, pending)
    pcc_gc_frame_enter(global_addr("pcc_context_exit_frame_map"), slot)
    py_handled_context_push(record, slot)
    result = _exit_result(manager, exc_type, exc, traceback)
    py_handled_context_pop(record)
    py_cleanup_one_root_preserving_exception(slot)
    pcc_gc_frame_leave(slot)
    return result


@c_abi_export("py_context_exit")
def py_context_exit(manager, exc_type, exc, traceback) -> int:
    if ptr_is_null(manager):
        _require_result(
            null(),
            cstr("py_context_exit"),
            cstr("py_context_exit received NULL manager"),
        )
        return 0

    stashed = py_current_exception()
    result = null()
    if ptr_is_null(stashed):
        result = _exit_result(manager, exc_type, exc, traceback)
    else:
        py_tls_exc_set(null())
        result = _exit_result_handling(manager, exc_type, exc, traceback, stashed)
    if ptr_is_null(result):
        _require_result(
            null(),
            cstr("py_context_exit"),
            cstr("py_context_exit returned NULL without setting an exception"),
        )
        if not ptr_is_null(stashed):
            py_decref(stashed)
        return 0

    truth: int = py_obj_truthy(result)
    py_decref(result)
    if not ptr_is_null(stashed):
        py_tls_exc_set(stashed)
    return truth
