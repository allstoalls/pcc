"""pcc-Python runtime ported from the removed C file py_coroutine.c.

Coroutine object layout:
    offset  0   PyObjectHeader
    offset 16   name const char*
    offset 24   entry PyNativeFuncEntry
    offset 32   captures tuple
    offset 40   args tuple
    offset 48   suspended generator or cached result (selected by done)
    offset 56   closed i32
    offset 60   state: -3 executing, -2 suspended, -1 factory, 0 legacy, 1 done
    offset 64   code descriptor (py_code_object)
    offset 72   borrowed async generator whose body it is, or NULL
    offset 80   owned record of where it was made (py_frame_origin), or NULL
    total size: 88 bytes
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int32, c_int64, c_ptr, c_void
from pcc.runtime.py.py_abi_constants import PYGENOBJECT_CODE_OFFSET, PYOBJECTHEADER_FLAGS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_FLAG_IMMORTAL, PY_TYPE_CONTINUATION, PY_TYPE_INT, PY_TYPE_TASK
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PY_TYPE_CLASS,
    PY_FLAG_GEN_INLINE_FRAME,
    PY_TYPE_COROUTINE,
    PY_TYPE_EXC,
    PY_TYPE_GEN,
    PY_TYPE_TUPLE,
)
from pcc.unsafe import (
    atomic_load_i32,
    atomic_rmw_i32,
    atomic_store_i32,
    call_ptr2,
    calloc,
    cstr,
    define_global_i32,
    define_global_ptr_null,
    define_thread_local_i32,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
    write,
)

py_class_new_builtin = extern(
    "py_class_new_builtin",
    (c_ptr, c_ptr, c_int32, c_ptr, c_int32),
    c_ptr,
)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_user_special_dispatch = extern(
    "py_user_special_dispatch",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_ptr,
)
py_obj_is_iterator = extern("py_obj_is_iterator", (c_ptr,), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_gen_code = extern("py_gen_code", (c_ptr,), c_ptr)
py_frame_origin = extern("py_frame_origin", (c_ptr, c_int64), c_ptr)
py_frame_origin_tuple = extern("py_frame_origin_tuple", (c_ptr,), c_ptr)
py_frame_origin_free = extern("py_frame_origin_free", (c_ptr,), c_void)
py_gen_send = extern("py_gen_send", (c_ptr, c_ptr), c_ptr)
py_gen_next_direct = extern("py_gen_next_direct", (c_ptr, c_ptr), c_ptr)
py_gen_throw = extern("py_gen_throw", (c_ptr, c_ptr), c_ptr)
py_gen_step = extern("py_gen_step", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_gen_close = extern("py_gen_close", (c_ptr,), c_ptr)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_obj_next = extern("py_obj_next", (c_ptr,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_err_report_unraisable = extern("py_err_report_unraisable", (c_ptr, c_ptr), c_void)
py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_stop_iteration_value = extern("py_stop_iteration_value", (c_ptr,), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_load_method = extern("py_obj_load_method", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_context_is_deferred = extern("py_obj_call_context_is_deferred", (), c_int64)
py_obj_call_vector_borrowed_roots = extern(
    "py_obj_call_vector_borrowed_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64,
)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_iter_class_add_members = extern("py_iter_class_add_members", (c_ptr, c_int64), c_int64)
py_iter_coroutine_wrapper = extern("py_iter_coroutine_wrapper", (c_ptr,), c_ptr)
py_iter_adapter_kind = extern("py_iter_adapter_kind", (c_ptr,), c_int64)
py_instance_get_field = extern("py_instance_get_field", (c_ptr, c_int32), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_register_continuation_root = extern(
    "pcc_gc_register_continuation_root",
    (c_ptr, c_ptr),
    c_void,
)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
pcc_gc_register_continuation_root_node = extern(
    "pcc_gc_register_continuation_root_node", (c_ptr, c_ptr), c_ptr
)
pcc_gc_unregister_continuation_root_node = extern(
    "pcc_gc_unregister_continuation_root_node", (c_ptr,), c_void
)
pcc_gc_unregister_continuation_root = extern(
    "pcc_gc_unregister_continuation_root",
    (c_ptr,),
    c_void,
)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
py_obj_raise_not_awaitable = extern("py_obj_raise_not_awaitable", (c_ptr,), c_void)
py_obj_raise_bad_iterator = extern("py_obj_raise_bad_iterator", (c_ptr, c_ptr, c_ptr), c_void)
py_obj_raise_not_exception = extern("py_obj_raise_not_exception", (c_ptr,), c_void)


define_global_ptr_null("py_coroutine_class_cache")
# Whether some thread has asked for origins, and how many frames this thread wants.
define_global_i32("pcc_coroutine_origins_wanted", 0)
define_thread_local_i32("pcc_tls_coroutine_origin_depth", 0)
define_global_ptr_null("py_continuation_class_cache")


def _type_of(obj) -> int:
    if is_tagged_int(obj):
        return PY_TYPE_INT
    return load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _raise_typeerror(message) -> None:
    exc = py_exc_new(3, message)  # PY_EXC_TYPEERROR
    py_raise_owned(exc)


def _raise_runtimeerror(message) -> None:
    exc = py_exc_new(7, message)  # PY_EXC_RUNTIMEERROR
    py_raise_owned(exc)


def _coroutine_require_result(result, helper_name, message):
    if ptr_is_null(result):
        py_runtime_error_if_unset(helper_name, message)
    return result


@c_abi_export("py_coroutine_class")
def py_coroutine_class():
    cls = global_load_ptr("py_coroutine_class_cache")
    if not ptr_is_null(cls):
        return cls
    cls = py_class_new_builtin(cstr("coroutine"), null(), 0, null(), 0)
    if not ptr_is_null(cls) and py_iter_class_add_members(cls, 6) != 0:
        return null()
    if not ptr_is_null(cls):
        atomic_rmw_i32(
            "or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL, "relaxed",
        )
        global_store_ptr("py_coroutine_class_cache", cls)
    return cls


@c_abi_export("py_coroutine_new")
def py_coroutine_new(name):
    return py_coroutine_new_native(name, null(), null(), null())


@c_abi_export("py_coroutine_new_native")
def py_coroutine_new_native(name, entry, captures_tuple, args_tuple):
    coro = pcc_gc_alloc(_CORO_ORIGIN_OFFSET + 8, PY_TYPE_COROUTINE, 0)
    if ptr_is_null(coro):
        return _coroutine_require_result(
            null(),
            cstr("pcc_gc_alloc"),
            cstr("coroutine construction could not allocate coroutine state"),
        )
    store_ptr(coro, 16, name)
    store_ptr(coro, 24, entry)
    made_captures: int = 0
    if ptr_is_null(captures_tuple):
        captures_tuple = py_tuple_new(0)
        made_captures = 1
        if ptr_is_null(captures_tuple):
            _coroutine_require_result(
                null(),
                cstr("py_tuple_new"),
                cstr("coroutine construction could not allocate captures tuple"),
            )
            py_decref(coro)
            return null()
    made_args: int = 0
    if ptr_is_null(args_tuple):
        args_tuple = py_tuple_new(0)
        made_args = 1
        if ptr_is_null(args_tuple):
            _coroutine_require_result(
                null(),
                cstr("py_tuple_new"),
                cstr("coroutine construction could not allocate arguments tuple"),
            )
            if made_captures != 0:
                py_decref(captures_tuple)
            py_decref(coro)
            return null()
    store_ptr(coro, 32, null())
    store_ptr(coro, 40, null())
    store_ptr(coro, 48, null())  # result
    store_i32(coro, 56, 0)  # closed
    store_i32(coro, 60, 0)  # done
    store_ptr(coro, _CORO_CODE_OFFSET, null())
    store_ptr(coro, _CORO_SHOWN_OFFSET, null())
    store_ptr(coro, _CORO_ORIGIN_OFFSET, null())
    pcc_gc_store_ptr(coro, ptr_add(coro, 32), captures_tuple)
    pcc_gc_store_ptr(coro, ptr_add(coro, 40), args_tuple)
    if made_captures != 0:
        py_decref(captures_tuple)
    if made_args != 0:
        py_decref(args_tuple)
    py_gc_track(coro)
    return coro


@c_abi_export("py_coroutine_new_resumable")
def py_coroutine_new_resumable(descriptor, entry, captures_tuple, args_tuple):
    """A coroutine of the ``async def`` that ``descriptor`` describes
    (py_code_object)."""
    coro = py_coroutine_new_native(load_ptr(descriptor, 16), entry, captures_tuple, args_tuple)
    if ptr_is_null(coro) == 0:
        store_i32(coro, 60, -1)
        store_ptr(coro, _CORO_CODE_OFFSET, descriptor)
        if atomic_load_i32(global_addr("pcc_coroutine_origins_wanted"), 0, "relaxed") != 0:
            store_ptr(coro, _CORO_ORIGIN_OFFSET,
                      py_frame_origin(descriptor, py_coroutine_origin_depth()))
    return coro


@c_abi_export("py_coroutine_never_awaited")
def py_coroutine_never_awaited(coro) -> int:
    """1 for a coroutine that neither started nor was closed. The body of an
    async generator is none: nobody is expected to await it."""
    if load_i32(coro, _CORO_STATE_OFFSET) != _CORO_FRESH_STATE or ptr_is_null(load_ptr(coro, _CORO_SHOWN_OFFSET)) == 0:
        return 0
    return 1


@c_abi_export("py_coroutine_warn_never_awaited")
def py_coroutine_warn_never_awaited(coro) -> None:
    """The RuntimeWarning at the end of such a coroutine, and the report if a
    filter makes it an exception. warnings words it in a program that has it."""
    module = py_linked_module_import(cstr("warnings"))
    if ptr_is_null(module):
        if ptr_is_null(py_current_exception()) != 0:
            name = load_ptr(coro, 16)
            write(2, cstr("RuntimeWarning: coroutine '"), 27)
            write(2, name, strlen(name))
            write(2, cstr("' was never awaited\n"), 20)
    else:
        warn = py_obj_getattr(module, cstr("_warn_unawaited_coroutine"))
        py_decref(module)
        if ptr_is_null(warn) == 0:
            args = py_tuple_new(1)
            if ptr_is_null(args) == 0:
                py_tuple_set_item(args, 0, coro)
                result = py_obj_call(warn, args, null())
                if ptr_is_null(result) == 0:
                    py_decref(result)
                py_decref(args)
            py_decref(warn)
    py_err_report_unraisable(cstr("Exception ignored while finalizing coroutine"), coro)


@c_abi_export("py_coroutine_origin_depth")
def py_coroutine_origin_depth() -> int:
    """sys.get_coroutine_origin_tracking_depth() of this thread."""
    return load_i32(global_addr("pcc_tls_coroutine_origin_depth"), 0)


@c_abi_export("py_coroutine_set_origin_depth")
def py_coroutine_set_origin_depth(depth: int) -> None:
    store_i32(global_addr("pcc_tls_coroutine_origin_depth"), 0, depth)
    if depth != 0:
        # Threads that never ask for origins do not look at their own depth.
        atomic_store_i32(global_addr("pcc_coroutine_origins_wanted"), 0, 1, "relaxed")


@c_abi_export("py_coroutine_origin")
def py_coroutine_origin(coro):
    """NEW cr_origin: a tuple of (file name, line, function name), or None."""
    return py_frame_origin_tuple(load_ptr(coro, _CORO_ORIGIN_OFFSET))


@c_abi_export("py_coroutine_body")
def py_coroutine_body(coro):
    """The borrowed generator that runs a coroutine, or NULL before its start."""
    body = pcc_gc_load_ptr(coro, ptr_add(coro, 48))
    if ptr_is_null(body) != 0 or is_tagged_int(body) != 0 or load_i32(body, 8) != PY_TYPE_GEN:
        return null()
    return body


@c_abi_export("py_coroutine_show_as")
def py_coroutine_show_as(coro, generator) -> None:
    """Name the async generator whose body ``coro`` runs. It holds the
    coroutine, which borrows it; None takes the name back."""
    if ptr_eq(generator, global_load_ptr("py_None")) != 0:
        generator = null()
    store_ptr(coro, _CORO_SHOWN_OFFSET, generator)


@c_abi_export("py_gen_shown")
def py_gen_shown(gen):
    """Borrowed object that programs know ``gen`` as: a generator itself, and
    for a coroutine or its body that coroutine or its async generator."""
    coroutine = gen
    if load_i32(gen, 8) == PY_TYPE_GEN:
        owner: int = load_i64(gen, PYGENOBJECT_CODE_OFFSET)
        if (owner & 1) == 0:
            return gen
        coroutine = int_to_ptr(owner - 1)
    shown = load_ptr(coroutine, _CORO_SHOWN_OFFSET)
    return coroutine if ptr_is_null(shown) != 0 else shown


def _checked_coroutine(coro):
    if ptr_is_null(coro):
        _raise_typeerror(cstr("object is not a coroutine"))
        return null()
    if is_tagged_int(coro):
        _raise_typeerror(cstr("object is not a coroutine"))
        return null()
    if _type_of(coro) != PY_TYPE_COROUTINE:  # PY_TYPE_COROUTINE
        _raise_typeerror(cstr("object is not a coroutine"))
        return null()
    return coro


@c_abi_export("py_coroutine_run")
def py_coroutine_run(coro):
    coro = _checked_coroutine(coro)
    if ptr_is_null(coro):
        return null()
    if load_i32(coro, 56) != 0:
        _raise_runtimeerror(cstr("cannot reuse closed coroutine"))
        return null()
    if load_i32(coro, 60) < 0:
        result = py_coroutine_send(coro, global_load_ptr("py_None"), null())
        if ptr_is_null(result) == 0:
            py_decref(result)
            _raise_runtimeerror(cstr("suspended coroutine requires an asyncio event loop"))
            return null()
        error = py_current_exception()
        if py_exc_matches(error, py_exc_builtin_class(8)) != 0:
            value = py_stop_iteration_value(error)
            if ptr_is_null(value):
                value = global_load_ptr("py_None")
            py_incref(value)
            py_clear_exception()
            return value
        return null()
    if load_i32(coro, 60) == 1:
        _raise_runtimeerror(cstr("cannot reuse already awaited coroutine"))
        return null()
    entry = load_ptr(coro, 24)
    result = global_load_ptr("py_None")
    if not ptr_is_null(entry):
        captures = pcc_gc_load_ptr(coro, ptr_add(coro, 32))
        args = pcc_gc_load_ptr(coro, ptr_add(coro, 40))
        result = call_ptr2(entry, captures, args)
        if ptr_is_null(result):
            entry_name = load_ptr(coro, 16)
            if ptr_is_null(entry_name):
                entry_name = cstr("coroutine entry")
            return _coroutine_require_result(
                null(),
                entry_name,
                cstr("coroutine entry returned NULL without setting an exception"),
            )
    else:
        py_incref(result)
    pcc_gc_store_ptr(coro, ptr_add(coro, 48), result)
    store_i32(coro, 60, 1)
    return result


@c_abi_export("py_coroutine_is_done")
def py_coroutine_is_done(coro) -> int:
    coro = _checked_coroutine(coro)
    if ptr_is_null(coro):
        return 1
    if load_i32(coro, 60) == 1:
        return 1
    return 0


@c_abi_export("py_coroutine_get_result")
def py_coroutine_get_result(coro):
    coro = _checked_coroutine(coro)
    if ptr_is_null(coro):
        return null()
    result = null()
    if load_i32(coro, 60) == 1:
        result = pcc_gc_load_ptr(coro, ptr_add(coro, 48))
    if ptr_is_null(result):
        result = global_load_ptr("py_None")
    py_incref(result)
    return result


# Existing object layouts; the protocol adds no fields or trace families.
_CORO_ENTRY_OFFSET = 24
_CORO_CODE_OFFSET = 64
_CORO_SHOWN_OFFSET = 72
_CORO_ORIGIN_OFFSET = 80
_CORO_CAPTURES_OFFSET = 32
_CORO_ARGUMENTS_OFFSET = 40
_CORO_SUSPENDED_OFFSET = 48
_CORO_CLOSED_OFFSET = 56
_CORO_STATE_OFFSET = 60
_CORO_EXCEPTION_VALUE_OFFSET = 24
_CORO_LEGACY_STATE = 0
_CORO_FRESH_STATE = -1
_CORO_SUSPENDED_STATE = -2
_CORO_EXECUTING_STATE = -3
_CORO_DONE_STATE = 1
_GEN_ENTRY_OFFSET = 16
_GEN_FRAME_OFFSET = 24
_GEN_STATE_OFFSET = 32
_GEN_DONE_OFFSET = 40
_GEN_SEND_OFFSET = 48
# Generator state 0 is unstarted; positive values identify suspension sites.
# Only an internal coroutine throw negates a positive suspension index. The
# negative index means GEN_SEND owns a tuple of ORIGINAL throw arguments.
# py_gen_state decodes the index for dispatch; take_throw_arguments restores
# the positive index and transfers GEN_SEND before handled scopes resume.
_GEN_INITIAL_STATE = 0


@c_abi_export("py_coroutine_async_yielded")
def py_coroutine_async_yielded(coro) -> int:
    """1 for a bare yield, -1 for a delegate, 0 for the wrapper protocol.

    A delegate can pass any object, even an instance of the wrapper class.
    The non-delegating use of bit 62 is checked in pcc.proof.eqsat_yield.
    Read only while the async generator owns the step. A completed
    coroutine may hold the return value instead of a generator at +48.
    """
    if ptr_is_null(coro) != 0 or _type_of(coro) != PY_TYPE_COROUTINE:
        return 0
    if load_i32(coro, _CORO_STATE_OFFSET) != _CORO_SUSPENDED_STATE:
        return 0
    gen = py_coroutine_body(coro)
    if ptr_is_null(gen) != 0:
        return 0
    state: int = load_i64(gen, _GEN_STATE_OFFSET)
    if ((state >> 22) & 0xFFFFF) != 0:
        return -1
    return 1 if (state >> 62) == 1 else 0


def _coroutine_resume(coro, value, error, slots, scratch, returned):
    state: int = load_i32(coro, _CORO_STATE_OFFSET)
    if state == _CORO_DONE_STATE or load_i32(coro, _CORO_CLOSED_OFFSET) != 0:
        _raise_runtimeerror(cstr("cannot reuse already awaited coroutine"))
        return null()
    if state == _CORO_EXECUTING_STATE:
        py_raise_owned(py_exc_new(2, cstr("coroutine already executing")))
        return null()
    if state == _CORO_LEGACY_STATE or state == _CORO_FRESH_STATE:
        if ptr_is_null(error) and ptr_is_null(value) == 0 and ptr_eq(value, global_load_ptr("py_None")) == 0:
            _raise_typeerror(cstr("can't send non-None value to a just-started coroutine"))
            return null()
    if state == _CORO_LEGACY_STATE:
        if ptr_is_null(error) == 0:
            store_i32(coro, _CORO_STATE_OFFSET, _CORO_DONE_STATE)
            py_raise(error)
            return null()
        result = py_coroutine_run(coro)
        if ptr_is_null(result):
            store_i32(coro, _CORO_STATE_OFFSET, _CORO_DONE_STATE)
            return null()
        stopped = py_exc_new_with_value(8, result)
        py_decref(result)
        py_raise_owned(stopped)
        return null()
    if state == _CORO_FRESH_STATE:
        if ptr_is_null(error) == 0:
            store_i32(coro, _CORO_STATE_OFFSET, _CORO_DONE_STATE)
            py_raise(error)
            return null()
        if ptr_is_null(value) == 0 and ptr_eq(value, global_load_ptr("py_None")) == 0:
            _raise_typeerror(cstr("can't send non-None value to a just-started coroutine"))
            return null()
        entry = load_ptr(coro, _CORO_ENTRY_OFFSET)
        store_ptr(slots, _CORO_TEMP, call_ptr2(entry, pcc_gc_load_ptr(coro, ptr_add(coro, _CORO_CAPTURES_OFFSET)), pcc_gc_load_ptr(coro, ptr_add(coro, _CORO_ARGUMENTS_OFFSET))))
        iterator = load_ptr(slots, _CORO_TEMP)
        if ptr_is_null(iterator):
            store_i32(coro, _CORO_STATE_OFFSET, _CORO_DONE_STATE)
            return _coroutine_require_result(null(), cstr("coroutine factory"), cstr("coroutine factory returned NULL"))
        # The coroutine has the code descriptor; its body has it, marked.
        store_ptr(iterator, PYGENOBJECT_CODE_OFFSET, ptr_add(coro, 1))
        pcc_gc_store_ptr(coro, ptr_add(coro, _CORO_SUSPENDED_OFFSET), iterator)
        store_i32(coro, _CORO_STATE_OFFSET, _CORO_SUSPENDED_STATE)
    if _coroutine_slot_borrow(slots, scratch, _CORO_ARGS, ptr_add(coro, _CORO_SUSPENDED_OFFSET)) < 0:
        return null()
    iterator = load_ptr(slots, _CORO_ARGS)
    store_i32(coro, _CORO_STATE_OFFSET, _CORO_EXECUTING_STATE)
    result = null()
    if ptr_is_null(returned) == 0:
        # Only an ordinary next step from a compiled await reaches this
        # path. The generator owns the result until the driver takes it.
        result = py_gen_next_direct(iterator, returned)
        if load_i64(returned, 0) != 0:
            store_i32(coro, _CORO_STATE_OFFSET, _CORO_DONE_STATE)
            return result
    elif ptr_is_null(error):
        result = py_gen_send(iterator, value)
    else:
        result = py_gen_throw(iterator, error)
    if ptr_is_null(result):
        store_i32(coro, _CORO_STATE_OFFSET, _CORO_DONE_STATE)
    else:
        store_i32(coro, _CORO_STATE_OFFSET, _CORO_SUSPENDED_STATE)
    return result


# Bound methods and the raw coroutine ABI share this ownership frame. The
# receiver/inputs/operand slots own the public call inputs. AUX and TEMP own
# extracted delegates, callable/argument temporaries, or completion values.
# RESULT and ERROR preserve the outcome across callbacks and owner release.
# The nonmanaged scratch word remembers the borrowed-input frame to retire.
_CORO_RECEIVER = 0
_CORO_ARGS = 8
_CORO_OPERAND = 16
_CORO_AUX = 24
_CORO_TEMP = 32
_CORO_RESULT = 40
_CORO_ERROR = 48
_CORO_FRAME_SIZE = 56
_CORO_BORROWED_FRAME = 0  # the scratch block: one borrowed-frame pointer
_CORO_SCRATCH_SIZE = 8
define_global_i32("pcc_coroutine_protocol_frame_map", 7)
define_global_i32("pcc_coroutine_borrowed_one_map", -1)
define_global_i32("pcc_coroutine_borrowed_two_map", -2)
define_global_i32("pcc_coroutine_borrowed_three_map", -3)

pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_root_copy_borrowed = extern("pcc_gc_root_copy_borrowed", (c_ptr, c_ptr), c_int64)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)


def _coroutine_slot_borrow(slots, scratch, offset: int, source) -> int:
    if pcc_gc_root_copy_borrowed(ptr_add(slots, offset), source) < 0:
        _raise_runtimeerror(cstr("coroutine argument owner copy failed"))
        return -1
    return 0


def _coroutine_slot_drop(slots, scratch, offset: int) -> None:
    pcc_gc_store_root(ptr_add(slots, offset), null())


def _coroutine_keep_error(slots, scratch) -> None:
    if ptr_is_null(load_ptr(slots, _CORO_ERROR)):
        py_tls_exc_swap_slot(ptr_add(slots, _CORO_ERROR))


def _coroutine_finish(slots, scratch):
    if ptr_is_null(load_ptr(slots, _CORO_RESULT)):
        _coroutine_keep_error(slots, scratch)
    offset: int = _CORO_RESULT
    while offset > 0:
        offset = offset - 8
        _coroutine_slot_drop(slots, scratch, offset)
    if ptr_is_null(load_ptr(slots, _CORO_ERROR)) == 0:
        py_clear_exception()
        py_tls_exc_swap_slot(ptr_add(slots, _CORO_ERROR))
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(load_ptr(scratch, _CORO_BORROWED_FRAME))
    return pcc_gc_take_slot(ptr_add(slots, _CORO_RESULT))


def _coroutine_part_from_body(coro) -> None:
    """Give the body its own code descriptor instead of the coroutine."""
    body = py_coroutine_body(coro)
    if ptr_is_null(body) == 0:
        store_ptr(body, PYGENOBJECT_CODE_OFFSET, load_ptr(coro, _CORO_CODE_OFFSET))


def _coroutine_release_completed(slots, scratch, keep_result: int) -> None:
    # Save the original outcome before frame destruction can invoke finalizers.
    _coroutine_keep_error(slots, scratch)
    _coroutine_slot_drop(slots, scratch, _CORO_TEMP)
    completed = null()
    if keep_result != 0:
        # A direct completion already has its own rooted value. The public
        # send/throw protocol delivers it through StopIteration instead.
        completed = load_ptr(slots, _CORO_RESULT)
        if ptr_is_null(completed):
            error = load_ptr(slots, _CORO_ERROR)
            if py_exc_matches(error, py_exc_builtin_class(8)) != 0:
                if _type_of(load_ptr(slots, _CORO_ERROR)) == PY_TYPE_EXC:
                    _coroutine_slot_borrow(slots, scratch, _CORO_TEMP, ptr_add(load_ptr(slots, _CORO_ERROR), _CORO_EXCEPTION_VALUE_OFFSET))
                    completed = load_ptr(slots, _CORO_TEMP)
    if ptr_is_null(completed):
        completed = global_load_ptr("py_None")
    coro = load_ptr(slots, _CORO_RECEIVER)
    _coroutine_part_from_body(coro)
    pcc_gc_store_ptr(coro, ptr_add(coro, _CORO_SUSPENDED_OFFSET), completed)
    pcc_gc_store_ptr(coro, ptr_add(coro, _CORO_CAPTURES_OFFSET), null())
    pcc_gc_store_ptr(coro, ptr_add(coro, _CORO_ARGUMENTS_OFFSET), null())


@c_abi_export("py_coroutine_send")
def py_coroutine_send(coro, value, error):
    return _coroutine_send(coro, value, error, null())


def _coroutine_send(coro, value, error, returned):
    borrowed = stack_alloc(24)
    store_ptr(borrowed, 0, coro)
    store_ptr(borrowed, 8, value)
    store_ptr(borrowed, 16, error)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_borrowed_three_map"), borrowed)
    slots = stack_alloc(_CORO_FRAME_SIZE)
    scratch = stack_alloc(_CORO_SCRATCH_SIZE)
    memset(slots, 0, _CORO_FRAME_SIZE)
    store_ptr(scratch, _CORO_BORROWED_FRAME, borrowed)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_protocol_frame_map"), slots)
    if _coroutine_slot_borrow(slots, scratch, _CORO_RECEIVER, borrowed) < 0:
        return _coroutine_finish(slots, scratch)
    if _coroutine_slot_borrow(slots, scratch, _CORO_OPERAND, ptr_add(borrowed, 8)) < 0:
        return _coroutine_finish(slots, scratch)
    if _coroutine_slot_borrow(slots, scratch, _CORO_AUX, ptr_add(borrowed, 16)) < 0:
        return _coroutine_finish(slots, scratch)
    if ptr_is_null(_checked_coroutine(load_ptr(slots, _CORO_RECEIVER))):
        return _coroutine_finish(slots, scratch)
    store_ptr(slots, _CORO_RESULT, _coroutine_resume(
        load_ptr(slots, _CORO_RECEIVER), load_ptr(slots, _CORO_OPERAND),
        load_ptr(slots, _CORO_AUX), slots, scratch, returned,
    ))
    if load_i32(load_ptr(slots, _CORO_RECEIVER), _CORO_STATE_OFFSET) == _CORO_DONE_STATE:
        _coroutine_release_completed(slots, scratch, 1)
    return _coroutine_finish(slots, scratch)


@c_abi_export("py_coroutine_close")
def py_coroutine_close(coro):
    borrowed = stack_alloc(8)
    store_ptr(borrowed, 0, coro)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_borrowed_one_map"), borrowed)
    slots = stack_alloc(_CORO_FRAME_SIZE)
    scratch = stack_alloc(_CORO_SCRATCH_SIZE)
    memset(slots, 0, _CORO_FRAME_SIZE)
    store_ptr(scratch, _CORO_BORROWED_FRAME, borrowed)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_protocol_frame_map"), slots)
    if _coroutine_slot_borrow(slots, scratch, _CORO_RECEIVER, borrowed) < 0:
        return _coroutine_finish(slots, scratch)
    coro = _checked_coroutine(load_ptr(slots, _CORO_RECEIVER))
    if ptr_is_null(coro):
        return _coroutine_finish(slots, scratch)
    state: int = load_i32(coro, _CORO_STATE_OFFSET)
    if state == _CORO_EXECUTING_STATE:
        py_raise_owned(py_exc_new(2, cstr("coroutine already executing")))
        return _coroutine_finish(slots, scratch)
    if state == _CORO_SUSPENDED_STATE:
        if _coroutine_slot_borrow(slots, scratch, _CORO_ARGS, ptr_add(coro, _CORO_SUSPENDED_OFFSET)) < 0:
            return _coroutine_finish(slots, scratch)
        store_i32(coro, _CORO_STATE_OFFSET, _CORO_EXECUTING_STATE)
        store_ptr(slots, _CORO_AUX, py_gen_close(load_ptr(slots, _CORO_ARGS)))
        coro = load_ptr(slots, _CORO_RECEIVER)
        iterator = pcc_gc_load_ptr(coro, ptr_add(coro, _CORO_SUSPENDED_OFFSET))
        if ptr_is_null(load_ptr(slots, _CORO_AUX)) and load_i64(iterator, _GEN_DONE_OFFSET) == 0:
            # A body that yields during GeneratorExit is still suspended.
            store_i32(coro, _CORO_STATE_OFFSET, _CORO_SUSPENDED_STATE)
            return _coroutine_finish(slots, scratch)
    store_i32(coro, _CORO_CLOSED_OFFSET, 1)
    store_i32(coro, _CORO_STATE_OFFSET, _CORO_DONE_STATE)
    _coroutine_release_completed(slots, scratch, 0)
    if ptr_is_null(load_ptr(slots, _CORO_ERROR)):
        if state == _CORO_SUSPENDED_STATE:
            _coroutine_slot_borrow(slots, scratch, _CORO_RESULT, ptr_add(slots, _CORO_AUX))
        else:
            pcc_gc_store_root(ptr_add(slots, _CORO_RESULT), global_load_ptr("py_None"))
    return _coroutine_finish(slots, scratch)


def _coroutine_normalize_throw(slots, scratch, count: int) -> int:
    # Validate completely before resuming or closing the target coroutine.
    if count < 1 or count > 3:
        _raise_typeerror(cstr("throw() takes one to three arguments"))
        return -1
    store_ptr(slots, _CORO_OPERAND, py_tuple_get(load_ptr(slots, _CORO_ARGS), 0))
    if count == 3:
        store_ptr(slots, _CORO_AUX, py_tuple_get(load_ptr(slots, _CORO_ARGS), 2))
        if ptr_eq(load_ptr(slots, _CORO_AUX), global_load_ptr("py_None")) == 0:
            _raise_typeerror(cstr("throw() third argument must be a traceback object"))
            return -1
        _coroutine_slot_drop(slots, scratch, _CORO_AUX)
    if py_exc_matches(load_ptr(slots, _CORO_OPERAND), py_exc_builtin_class(0)) == 0:
        py_obj_raise_not_exception(load_ptr(slots, _CORO_OPERAND))
        return -1
    if count >= 2:
        store_ptr(slots, _CORO_AUX, py_tuple_get(load_ptr(slots, _CORO_ARGS), 1))
    value = load_ptr(slots, _CORO_AUX)
    if _type_of(load_ptr(slots, _CORO_OPERAND)) != PY_TYPE_CLASS:
        if ptr_is_null(value) == 0 and ptr_eq(value, global_load_ptr("py_None")) == 0:
            _raise_typeerror(cstr("instance exception may not have a separate value"))
            return -1
        return 0
    if ptr_is_null(value) == 0 and py_exc_matches(value, load_ptr(slots, _CORO_OPERAND)) != 0 and _type_of(value) != PY_TYPE_CLASS:
        _coroutine_slot_drop(slots, scratch, _CORO_OPERAND)
        return _coroutine_slot_borrow(slots, scratch, _CORO_OPERAND, ptr_add(slots, _CORO_AUX))
    arity: int = 0
    if ptr_is_null(value) == 0 and ptr_eq(value, global_load_ptr("py_None")) == 0:
        arity = 1
        if _type_of(value) == PY_TYPE_TUPLE:
            if _coroutine_slot_borrow(slots, scratch, _CORO_TEMP, ptr_add(slots, _CORO_AUX)) < 0:
                return -1
    if ptr_is_null(load_ptr(slots, _CORO_TEMP)):
        store_ptr(slots, _CORO_TEMP, py_tuple_new(arity))
        if arity == 1:
            py_tuple_set_item(load_ptr(slots, _CORO_TEMP), 0, load_ptr(slots, _CORO_AUX))
    _coroutine_slot_drop(slots, scratch, _CORO_AUX)
    store_ptr(slots, _CORO_AUX, py_obj_call(load_ptr(slots, _CORO_OPERAND), load_ptr(slots, _CORO_TEMP), null()))
    if ptr_is_null(load_ptr(slots, _CORO_AUX)):
        return -1
    if _type_of(load_ptr(slots, _CORO_AUX)) == PY_TYPE_CLASS or py_exc_matches(load_ptr(slots, _CORO_AUX), py_exc_builtin_class(0)) == 0:
        _raise_typeerror(cstr("calling exception class did not return a BaseException instance"))
        return -1
    _coroutine_slot_drop(slots, scratch, _CORO_OPERAND)
    return _coroutine_slot_borrow(slots, scratch, _CORO_OPERAND, ptr_add(slots, _CORO_AUX))


def _coroutine_throw_call(slots, scratch) -> None:
    count: int = py_tuple_len(load_ptr(slots, _CORO_ARGS))
    if count < 1 or count > 3:
        _raise_typeerror(cstr("throw() takes one to three arguments"))
        return
    coro = load_ptr(slots, _CORO_RECEIVER)
    state: int = load_i32(coro, _CORO_STATE_OFFSET)
    if state == _CORO_DONE_STATE or load_i32(coro, _CORO_CLOSED_OFFSET) != 0:
        _raise_runtimeerror(cstr("cannot reuse already awaited coroutine"))
        return
    if state == _CORO_EXECUTING_STATE:
        py_raise_owned(py_exc_new(2, cstr("coroutine already executing")))
        return
    if state == _CORO_SUSPENDED_STATE:
        # A negative resume index means the existing traced send slot owns
        # the original throw-argument tuple. No synthetic exception enters
        # TLS: generated await resume code consumes this slot before restoring
        # handled exceptions or running any user callback.
        if _coroutine_slot_borrow(slots, scratch, _CORO_AUX, ptr_add(coro, _CORO_SUSPENDED_OFFSET)) < 0:
            return
        gen = load_ptr(slots, _CORO_AUX)
        resume_state: int = load_i64(gen, _GEN_STATE_OFFSET)
        if resume_state <= _GEN_INITIAL_STATE:
            _raise_runtimeerror(cstr("coroutine has no suspended await state"))
            return
        frame_source = ptr_add(gen, _GEN_FRAME_OFFSET)
        if (load_i32(gen, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
            frame_source = ptr_add(slots, _CORO_AUX)
        if _coroutine_slot_borrow(slots, scratch, _CORO_TEMP, frame_source) < 0:
            return
        store_i32(coro, _CORO_STATE_OFFSET, _CORO_EXECUTING_STATE)
        pcc_gc_store_ptr(gen, ptr_add(gen, _GEN_SEND_OFFSET), load_ptr(slots, _CORO_ARGS))
        store_i64(gen, _GEN_STATE_OFFSET, -resume_state)
        store_ptr(slots, _CORO_RESULT, call_ptr2(load_ptr(gen, _GEN_ENTRY_OFFSET), gen, load_ptr(slots, _CORO_TEMP)))
        coro = load_ptr(slots, _CORO_RECEIVER)
        if ptr_is_null(load_ptr(slots, _CORO_RESULT)):
            py_runtime_error_if_unset(cstr("coroutine throw"), cstr("coroutine throw returned NULL without setting an exception"))
            store_i32(coro, _CORO_STATE_OFFSET, _CORO_DONE_STATE)
            _coroutine_release_completed(slots, scratch, 1)
        else:
            store_i32(coro, _CORO_STATE_OFFSET, _CORO_SUSPENDED_STATE)
        return
    # Exception construction can run user code. Match CPython's executing
    # guard while it runs, restoring a fresh coroutine after validation fails.
    store_i32(coro, _CORO_STATE_OFFSET, _CORO_EXECUTING_STATE)
    if _coroutine_normalize_throw(slots, scratch, count) < 0:
        store_i32(load_ptr(slots, _CORO_RECEIVER), _CORO_STATE_OFFSET, state)
        return
    store_i32(load_ptr(slots, _CORO_RECEIVER), _CORO_STATE_OFFSET, _CORO_DONE_STATE)
    py_raise(load_ptr(slots, _CORO_OPERAND))
    _coroutine_release_completed(slots, scratch, 1)


@c_abi_export("py_coroutine_has_throw_arguments")
def py_coroutine_has_throw_arguments(gen) -> int:
    return 1 if load_i64(gen, _GEN_STATE_OFFSET) < _GEN_INITIAL_STATE else 0


@c_abi_export("py_coroutine_take_throw_arguments")
def py_coroutine_take_throw_arguments(gen):
    borrowed = stack_alloc(8)
    store_ptr(borrowed, 0, gen)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_borrowed_one_map"), borrowed)
    slots = stack_alloc(_CORO_FRAME_SIZE)
    scratch = stack_alloc(_CORO_SCRATCH_SIZE)
    memset(slots, 0, _CORO_FRAME_SIZE)
    store_ptr(scratch, _CORO_BORROWED_FRAME, borrowed)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_protocol_frame_map"), slots)
    if _coroutine_slot_borrow(slots, scratch, _CORO_RECEIVER, borrowed) < 0:
        return _coroutine_finish(slots, scratch)
    gen = load_ptr(slots, _CORO_RECEIVER)
    state: int = load_i64(gen, _GEN_STATE_OFFSET)
    if state >= _GEN_INITIAL_STATE:
        _raise_runtimeerror(cstr("coroutine has no pending throw arguments"))
        return _coroutine_finish(slots, scratch)
    if _coroutine_slot_borrow(slots, scratch, _CORO_RESULT, ptr_add(gen, _GEN_SEND_OFFSET)) < 0:
        return _coroutine_finish(slots, scratch)
    store_i64(gen, _GEN_STATE_OFFSET, -state)
    pcc_gc_store_ptr(gen, ptr_add(gen, _GEN_SEND_OFFSET), global_load_ptr("py_None"))
    return _coroutine_finish(slots, scratch)


def _await_close_iterator(slots, scratch) -> int:
    tag: int = _type_of(load_ptr(slots, _CORO_RECEIVER))
    if tag == PY_TYPE_COROUTINE:
        store_ptr(slots, _CORO_RESULT, py_coroutine_close(load_ptr(slots, _CORO_RECEIVER)))
    elif tag == PY_TYPE_GEN:
        store_ptr(slots, _CORO_RESULT, py_gen_close(load_ptr(slots, _CORO_RECEIVER)))
    else:
        store_ptr(slots, _CORO_TEMP, py_obj_getattr(load_ptr(slots, _CORO_RECEIVER), cstr("close")))
        if ptr_is_null(load_ptr(slots, _CORO_TEMP)):
            if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
                return -1
            py_clear_exception()
            return 0
        store_ptr(slots, _CORO_AUX, py_tuple_new(0))
        if ptr_is_null(load_ptr(slots, _CORO_AUX)):
            return -1
        store_ptr(slots, _CORO_RESULT, py_obj_call(load_ptr(slots, _CORO_TEMP), load_ptr(slots, _CORO_AUX), null()))
    if ptr_is_null(load_ptr(slots, _CORO_RESULT)):
        return -1
    # A delegate close return value is discarded; only the outer coroutine's
    # own return value belongs to the public close() result.
    _coroutine_slot_drop(slots, scratch, _CORO_RESULT)
    _coroutine_slot_drop(slots, scratch, _CORO_TEMP)
    _coroutine_slot_drop(slots, scratch, _CORO_AUX)
    return 0


def _await_close_and_raise(iterator, error):
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, iterator)
    store_ptr(borrowed, 8, error)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_borrowed_two_map"), borrowed)
    slots = stack_alloc(_CORO_FRAME_SIZE)
    scratch = stack_alloc(_CORO_SCRATCH_SIZE)
    memset(slots, 0, _CORO_FRAME_SIZE)
    store_ptr(scratch, _CORO_BORROWED_FRAME, borrowed)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_protocol_frame_map"), slots)
    if _coroutine_slot_borrow(slots, scratch, _CORO_RECEIVER, borrowed) < 0:
        return _coroutine_finish(slots, scratch)
    if _coroutine_slot_borrow(slots, scratch, _CORO_OPERAND, ptr_add(borrowed, 8)) < 0:
        return _coroutine_finish(slots, scratch)
    if _await_close_iterator(slots, scratch) == 0:
        py_raise(load_ptr(slots, _CORO_OPERAND))
    return _coroutine_finish(slots, scratch)


@c_abi_export("py_await_throw_arguments")
def py_await_throw_arguments(iterator, args):
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, iterator)
    store_ptr(borrowed, 8, args)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_borrowed_two_map"), borrowed)
    slots = stack_alloc(_CORO_FRAME_SIZE)
    scratch = stack_alloc(_CORO_SCRATCH_SIZE)
    memset(slots, 0, _CORO_FRAME_SIZE)
    store_ptr(scratch, _CORO_BORROWED_FRAME, borrowed)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_protocol_frame_map"), slots)
    if _coroutine_slot_borrow(slots, scratch, _CORO_RECEIVER, borrowed) < 0:
        return _coroutine_finish(slots, scratch)
    if _coroutine_slot_borrow(slots, scratch, _CORO_ARGS, ptr_add(borrowed, 8)) < 0:
        return _coroutine_finish(slots, scratch)
    store_ptr(slots, _CORO_OPERAND, py_tuple_get(load_ptr(slots, _CORO_ARGS), 0))
    closing: int = py_exc_matches(load_ptr(slots, _CORO_OPERAND), py_exc_builtin_class(55))
    _coroutine_slot_drop(slots, scratch, _CORO_OPERAND)
    if closing != 0:
        if _await_close_iterator(slots, scratch) < 0:
            return _coroutine_finish(slots, scratch)
        if _coroutine_normalize_throw(slots, scratch, py_tuple_len(load_ptr(slots, _CORO_ARGS))) == 0:
            py_raise(load_ptr(slots, _CORO_OPERAND))
        return _coroutine_finish(slots, scratch)
    tag: int = _type_of(load_ptr(slots, _CORO_RECEIVER))
    if tag == PY_TYPE_COROUTINE:
        _coroutine_throw_call(slots, scratch)
        return _coroutine_finish(slots, scratch)
    elif tag == PY_TYPE_GEN:
        if _coroutine_normalize_throw(slots, scratch, py_tuple_len(load_ptr(slots, _CORO_ARGS))) < 0:
            return _coroutine_finish(slots, scratch)
        store_ptr(slots, _CORO_RESULT, py_gen_throw(load_ptr(slots, _CORO_RECEIVER), load_ptr(slots, _CORO_OPERAND)))
    else:
        store_ptr(slots, _CORO_TEMP, py_obj_getattr(load_ptr(slots, _CORO_RECEIVER), cstr("throw")))
        if ptr_is_null(load_ptr(slots, _CORO_TEMP)):
            if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
                return _coroutine_finish(slots, scratch)
            py_clear_exception()
            if _coroutine_normalize_throw(slots, scratch, py_tuple_len(load_ptr(slots, _CORO_ARGS))) < 0:
                return _coroutine_finish(slots, scratch)
            py_raise(load_ptr(slots, _CORO_OPERAND))
            return _coroutine_finish(slots, scratch)
        store_ptr(slots, _CORO_RESULT, py_obj_call(load_ptr(slots, _CORO_TEMP), load_ptr(slots, _CORO_ARGS), null()))
    return _coroutine_finish(slots, scratch)


def _coroutine_method_entry(captures, args, operation: int):
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, captures)
    store_ptr(borrowed, 8, args)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_borrowed_two_map"), borrowed)
    slots = stack_alloc(_CORO_FRAME_SIZE)
    scratch = stack_alloc(_CORO_SCRATCH_SIZE)
    memset(slots, 0, _CORO_FRAME_SIZE)
    store_ptr(scratch, _CORO_BORROWED_FRAME, borrowed)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_protocol_frame_map"), slots)
    if _coroutine_slot_borrow(slots, scratch, _CORO_TEMP, borrowed) < 0:
        return _coroutine_finish(slots, scratch)
    if _coroutine_slot_borrow(slots, scratch, _CORO_ARGS, ptr_add(borrowed, 8)) < 0:
        return _coroutine_finish(slots, scratch)
    count: int = py_tuple_len(load_ptr(slots, _CORO_ARGS))
    if operation == 0 and count != 1:
        _raise_typeerror(cstr("send() takes exactly one argument"))
        return _coroutine_finish(slots, scratch)
    if operation == 2 and count != 0:
        _raise_typeerror(cstr("close() takes no arguments"))
        return _coroutine_finish(slots, scratch)
    if operation == 3 and count != 0:
        _raise_typeerror(cstr("coroutine.__await__() takes no arguments"))
        return _coroutine_finish(slots, scratch)
    store_ptr(slots, _CORO_RECEIVER, py_tuple_get(load_ptr(slots, _CORO_TEMP), 0))
    _coroutine_slot_drop(slots, scratch, _CORO_TEMP)
    generator: int = 1 if _type_of(load_ptr(slots, _CORO_RECEIVER)) == PY_TYPE_GEN else 0
    if operation == 3:
        store_ptr(slots, _CORO_RESULT, py_iter_coroutine_wrapper(load_ptr(slots, _CORO_RECEIVER)))
    elif operation == 0:
        store_ptr(slots, _CORO_OPERAND, py_tuple_get(load_ptr(slots, _CORO_ARGS), 0))
        if generator != 0:
            store_ptr(slots, _CORO_RESULT, py_gen_send(load_ptr(slots, _CORO_RECEIVER), load_ptr(slots, _CORO_OPERAND)))
        else:
            store_ptr(slots, _CORO_RESULT, py_coroutine_send(load_ptr(slots, _CORO_RECEIVER), load_ptr(slots, _CORO_OPERAND), null()))
    elif operation == 1:
        if generator != 0:
            if _coroutine_normalize_throw(slots, scratch, count) < 0:
                return _coroutine_finish(slots, scratch)
            store_ptr(slots, _CORO_RESULT, py_gen_throw(load_ptr(slots, _CORO_RECEIVER), load_ptr(slots, _CORO_OPERAND)))
        else:
            _coroutine_throw_call(slots, scratch)
            return _coroutine_finish(slots, scratch)
    elif generator != 0:
        store_ptr(slots, _CORO_RESULT, py_gen_close(load_ptr(slots, _CORO_RECEIVER)))
    else:
        store_ptr(slots, _CORO_RESULT, py_coroutine_close(load_ptr(slots, _CORO_RECEIVER)))
    return _coroutine_finish(slots, scratch)


def _coroutine_send_entry(captures, args):
    return _coroutine_method_entry(captures, args, 0)


def _coroutine_throw_entry(captures, args):
    return _coroutine_method_entry(captures, args, 1)


def _coroutine_close_entry(captures, args):
    return _coroutine_method_entry(captures, args, 2)


def _coroutine_await_entry(captures, args):
    return _coroutine_method_entry(captures, args, 3)


@c_abi_export("py_coroutine_bound_method")
def py_coroutine_bound_method(coro, operation: int):
    """Bind the shared send/throw/close protocol to a coroutine or generator,
    or a coroutine's __await__ (3)."""
    borrowed = stack_alloc(8)
    store_ptr(borrowed, 0, coro)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_borrowed_one_map"), borrowed)
    slots = stack_alloc(_CORO_FRAME_SIZE)
    scratch = stack_alloc(_CORO_SCRATCH_SIZE)
    memset(slots, 0, _CORO_FRAME_SIZE)
    store_ptr(scratch, _CORO_BORROWED_FRAME, borrowed)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_protocol_frame_map"), slots)
    if _coroutine_slot_borrow(slots, scratch, _CORO_RECEIVER, borrowed) < 0:
        return _coroutine_finish(slots, scratch)
    store_ptr(slots, _CORO_ARGS, py_tuple_new(1))
    if ptr_is_null(load_ptr(slots, _CORO_ARGS)):
        return _coroutine_finish(slots, scratch)
    py_tuple_set_item(load_ptr(slots, _CORO_ARGS), 0, load_ptr(slots, _CORO_RECEIVER))
    if operation == 0:
        store_ptr(slots, _CORO_RESULT, py_func_new_bound(_coroutine_send_entry, load_ptr(slots, _CORO_ARGS), cstr("send"), load_ptr(slots, _CORO_RECEIVER)))
    elif operation == 1:
        store_ptr(slots, _CORO_RESULT, py_func_new_bound(_coroutine_throw_entry, load_ptr(slots, _CORO_ARGS), cstr("throw"), load_ptr(slots, _CORO_RECEIVER)))
    elif operation == 2:
        store_ptr(slots, _CORO_RESULT, py_func_new_bound(_coroutine_close_entry, load_ptr(slots, _CORO_ARGS), cstr("close"), load_ptr(slots, _CORO_RECEIVER)))
    else:
        store_ptr(slots, _CORO_RESULT, py_func_new_bound(_coroutine_await_entry, load_ptr(slots, _CORO_ARGS), cstr("__await__"), load_ptr(slots, _CORO_RECEIVER)))
    return _coroutine_finish(slots, scratch)


# ---- coroutine_wrapper ---------------------------------------------------------
#
# coroutine.__await__() returns one. It is py_iter's lazy iterator of kind 10
# and holds the coroutine in its first field. Its send, throw and close are
# members of its class that call those of the coroutine.
_COROUTINE_WRAPPER_KIND = 10


def _wrapper_member(args, name, operation: int):
    slots = stack_alloc(3 * C_POINTER_SIZE)
    owner = cstr("coroutine_wrapper")
    result = null()
    if py_builtin_member_begin(args, slots, owner, name, 1, -1) == 0:
        wrapper = load_ptr(slots, 0)
        if py_iter_adapter_kind(wrapper) != _COROUTINE_WRAPPER_KIND:
            py_builtin_member_receiver_error(1, owner, name, wrapper)
        else:
            coro = py_instance_get_field(wrapper, 0)
            if ptr_is_null(coro) == 0:
                method = py_coroutine_bound_method(coro, operation)
                py_decref(coro)
                if ptr_is_null(method) == 0:
                    result = py_obj_call(method, load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 2 * C_POINTER_SIZE))
                    py_decref(method)
    py_builtin_member_end(slots)
    return result


def _wrapper_send_entry(captures, args):
    return _wrapper_member(args, cstr("send"), 0)


def _wrapper_throw_entry(captures, args):
    return _wrapper_member(args, cstr("throw"), 1)


def _wrapper_close_entry(captures, args):
    return _wrapper_member(args, cstr("close"), 2)


@c_abi_export("py_coroutine_wrapper_add_members")
def py_coroutine_wrapper_add_members(cls) -> int:
    """Give the class coroutine_wrapper its send, throw and close; -1 with an
    exception."""
    captures = py_builtin_member_captures()
    if ptr_is_null(captures) != 0:
        return -1
    operation: int = 0
    while operation < 3:
        name = cstr("send")
        if operation == 0:
            function = py_func_new_bound(_wrapper_send_entry, captures, name, null())
        elif operation == 1:
            name = cstr("throw")
            function = py_func_new_bound(_wrapper_throw_entry, captures, name, null())
        else:
            name = cstr("close")
            function = py_func_new_bound(_wrapper_close_entry, captures, name, null())
        if ptr_is_null(function) != 0:
            break
        added: int = py_class_setattr_raw(cls, name, function)
        py_decref(function)
        if added != 0:
            break
        operation += 1
    py_decref(captures)
    return 0 if operation == 3 else -1


def _await_iterator(it):
    if ptr_is_null(it):
        return _coroutine_require_result(
            null(),
            cstr("await_iterator"),
            cstr("await iterator received NULL iterator"),
        )
    while True:
        item = py_obj_next(it)
        if not ptr_is_null(item):
            py_decref(item)
            continue
        cur = py_current_exception()
        stop_cls = py_exc_builtin_class(8)  # PY_EXC_STOPITERATION
        if py_exc_matches(cur, stop_cls) != 0:
            value = py_stop_iteration_value(cur)
            if ptr_is_null(value):
                value = global_load_ptr("py_None")
            py_incref(value)
            py_clear_exception()
            return value
        return null()


@c_abi_export("py_await")
def py_await(awaitable):
    if ptr_is_null(awaitable):
        return _coroutine_require_result(
            null(),
            cstr("py_await"),
            cstr("py_await received NULL awaitable"),
        )
    if is_tagged_int(awaitable) == 0 and _type_of(awaitable) == PY_TYPE_COROUTINE:
        return py_coroutine_run(awaitable)
    iterator = py_await_iterator(awaitable)
    if ptr_is_null(iterator):
        return null()
    result = _await_iterator(iterator)
    py_decref(iterator)
    return result


@c_abi_export("py_await_iterator")
def py_await_iterator(awaitable):
    if ptr_is_null(awaitable):
        _raise_typeerror(cstr("object is not awaitable"))
        return null()
    if is_tagged_int(awaitable) == 0:
        tag: int = _type_of(awaitable)
        # types.coroutine() marks the code of a generator function.
        if tag == PY_TYPE_COROUTINE or tag == PY_TYPE_GEN and _awaits_as_coroutine(awaitable) != 0:
            py_incref(awaitable)
            return awaitable
    # Special method lookup ignores instance attributes. Dispatch owns
    # descriptor binding, arguments and the NEW iterator across callbacks.
    handled = stack_alloc(8)
    store_i64(handled, 0, 0)
    iterator = py_user_special_dispatch(
        awaitable, cstr("__await__"), null(), null(), 0, 0, null(), handled,
    )
    if ptr_is_null(iterator):
        if load_i64(handled, 0) == 0:
            py_obj_raise_not_awaitable(awaitable)
            return null()
        return _coroutine_require_result(
            iterator, cstr("__await__"), cstr("__await__ returned NULL without setting an exception"),
        )
    # PyIter_Check asks for a next slot. Calling iter() here could execute
    # arbitrary code, or reject a valid iterator without an __iter__ method.
    coroutine: int = 0
    if is_tagged_int(iterator) == 0:
        kind: int = _type_of(iterator)
        if kind == PY_TYPE_GEN:
            coroutine = _awaits_as_coroutine(iterator)
            if coroutine == 0:
                return iterator
        elif kind == PY_TYPE_COROUTINE:
            coroutine = 1
    if coroutine == 0 and py_obj_is_iterator(iterator) != 0:
        return iterator
    if coroutine != 0:
        py_obj_raise_bad_iterator(awaitable, cstr(".__await__() must return an iterator, not coroutine"), null())
    else:
        py_obj_raise_bad_iterator(awaitable, cstr(".__await__() must return an iterator, not "), iterator)
    py_decref(iterator)
    return null()


def _awaits_as_coroutine(generator) -> int:
    """Whether the code of ``generator`` has CO_ITERABLE_COROUTINE."""
    descriptor = py_gen_code(generator)
    if ptr_is_null(descriptor):
        return 0
    return 1 if (load_i64(descriptor, 56) & 0x100) != 0 else 0


@c_abi_export("py_await_step_direct")
def py_await_step_direct(iterator, value, error, returned):
    """Give compiled await its child's normal return without an exception.

    A suspension still yields an owner with returned=0. Foreign iterators,
    non-None sends and throws retain the full public protocol.
    """
    store_i64(returned, 0, 0)
    if (ptr_is_null(iterator) == 0 and _type_of(iterator) == PY_TYPE_COROUTINE
            and ptr_is_null(error) != 0
            and (ptr_is_null(value) != 0 or ptr_eq(value, global_load_ptr("py_None")) != 0)):
        return _coroutine_send(iterator, value, error, returned)
    return py_await_step(iterator, value, error)


@c_abi_export("py_await_send")
def py_await_send(iterator, value):
    """One explicit send. An await-iterator's next and throw are separate.

    Coroutine.send(value) enters py_coroutine_send with an empty error slot.
    Otherwise load the current method exactly once. A plain function gets
    the original receiver first. A descriptor or a shadowing attribute
    supplies the actual callable and takes only the value.
    """
    if ptr_is_null(iterator) or ptr_is_null(value):
        _raise_typeerror(cstr("invalid send arguments"))
        return null()
    if _type_of(iterator) == PY_TYPE_COROUTINE:
        return py_coroutine_send(iterator, value, null())
    if py_obj_call_context_is_deferred() != 0 or ptr_is_null(py_current_exception()) == 0:
        return _await_packed_call(iterator, value, null())

    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, iterator)
    store_ptr(borrowed, 8, value)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_borrowed_two_map"), borrowed)
    slots = stack_alloc(_CORO_FRAME_SIZE)
    scratch = stack_alloc(_CORO_SCRATCH_SIZE)
    memset(slots, 0, _CORO_FRAME_SIZE)
    store_ptr(scratch, _CORO_BORROWED_FRAME, borrowed)
    pcc_gc_frame_enter(global_addr("pcc_coroutine_protocol_frame_map"), slots)
    if _coroutine_slot_borrow(slots, scratch, _CORO_RECEIVER, borrowed) < 0:
        return _coroutine_finish(slots, scratch)
    if _coroutine_slot_borrow(slots, scratch, _CORO_OPERAND, ptr_add(borrowed, 8)) < 0:
        return _coroutine_finish(slots, scratch)
    bound = stack_alloc(8)
    method = ptr_add(slots, _CORO_TEMP)
    store_ptr(method, 0, py_obj_load_method(load_ptr(slots, _CORO_RECEIVER), cstr("send"), bound))
    if ptr_is_null(load_ptr(method, 0)) != 0:
        return _coroutine_finish(slots, scratch)
    # out_self is a borrowed indicator. Use the registered receiver slot
    # after lookup, never the raw pointer returned before a possible poll.
    receiver = null()
    if ptr_is_null(load_ptr(bound, 0)) == 0:
        receiver = ptr_add(slots, _CORO_RECEIVER)
    sources = stack_alloc(8)
    store_ptr(sources, 0, ptr_add(slots, _CORO_OPERAND))
    result = ptr_add(slots, _CORO_RESULT)
    if py_obj_call_vector_borrowed_roots(method, receiver, sources, 1, result, 1) != 0:
        _coroutine_keep_error(slots, scratch)
        _coroutine_slot_drop(slots, scratch, _CORO_RESULT)
    return _coroutine_finish(slots, scratch)


@c_abi_export("py_await_step")
def py_await_step(iterator, value, error):
    if ptr_is_null(iterator) or is_tagged_int(iterator):
        _raise_typeerror(cstr("invalid await iterator"))
        return null()
    # "No exception" arrives here spelled two ways. The compiler passes NULL;
    # a Python-level caller passes None, which is a real object pointer. Every
    # test below decides between send and throw by null-checking `error`, so
    # None used to select throw and asyncio's `Task._step` failed every
    # ordinary resume with "exceptions must derive from BaseException". The
    # `value` argument has always accepted either spelling (see the send test
    # further down); this makes `error` agree with it.
    if ptr_is_null(error) == 0 and ptr_eq(error, global_load_ptr("py_None")) != 0:
        error = null()
    if ptr_is_null(error) == 0 and py_exc_matches(error, py_exc_builtin_class(55)) != 0:
        return _await_close_and_raise(iterator, error)
    tag: int = _type_of(iterator)
    if tag == PY_TYPE_COROUTINE:
        return py_coroutine_send(iterator, value, error)
    if tag == PY_TYPE_GEN:
        if ptr_is_null(error) == 0:
            return py_gen_throw(iterator, error)
        return py_gen_send(iterator, value)
    if ptr_is_null(error) and (ptr_is_null(value) or ptr_eq(value, global_load_ptr("py_None")) != 0):
        return py_obj_next(iterator)
    if ptr_is_null(error):
        return py_await_send(iterator, value)
    return _await_packed_call(iterator, value, error)


def _await_packed_call(iterator, value, error):
    method = null()
    argument = value
    if ptr_is_null(error):
        method = py_obj_getattr(iterator, cstr("send"))
    else:
        method = py_obj_getattr(iterator, cstr("throw"))
        argument = error
    if ptr_is_null(method):
        if ptr_is_null(error) == 0:
            py_clear_exception()
            py_raise(error)
        return null()
    args = py_tuple_new(1)
    if ptr_is_null(args):
        py_decref(method)
        return null()
    py_tuple_set_item(args, 0, argument)
    result = py_obj_call(method, args, global_load_ptr("py_None"))
    py_decref(args)
    py_decref(method)
    return result


@c_abi_export("py_yield_from_step")
def py_yield_from_step(iterator, value, error, waits):
    """py_await_step for a generator that can wait while the generator it
    delegates to waits; see py_gen_step."""
    if ptr_is_null(iterator) == 0 and is_tagged_int(iterator) == 0 and _type_of(iterator) == PY_TYPE_GEN:
        if ptr_is_null(error) or py_exc_matches(error, py_exc_builtin_class(55)) == 0:
            return py_gen_step(iterator, value, error, waits)
    store_i64(waits, 0, 0)
    return py_await_step(iterator, value, error)


@c_abi_export("py_asyncio_sleep")
def py_asyncio_sleep(delay):
    return py_coroutine_new_native(cstr("sleep"), null(), null(), null())


@c_abi_export("py_coroutine_get_args")
def py_coroutine_get_args(coro):
    coro = _checked_coroutine(coro)
    if ptr_is_null(coro):
        return null()
    args = pcc_gc_load_ptr(coro, ptr_add(coro, 40))
    if ptr_is_null(args):
        args = global_load_ptr("py_None")
    py_incref(args)
    return args


def _continuation_slot_count_from_map(frame_map) -> int:
    if ptr_is_null(frame_map):
        return 0
    n: int = load_i32(frame_map, 0)
    if n > 0:
        return n
    return 0


def _continuation_frame_map(cont):
    chunk = load_ptr(cont, 24)
    if ptr_is_null(chunk):
        return null()
    return chunk


def _checked_continuation(cont):
    if ptr_is_null(cont):
        _raise_typeerror(cstr("object is not a continuation"))
        return null()
    if is_tagged_int(cont):
        _raise_typeerror(cstr("object is not a continuation"))
        return null()
    cont = cont
    if _type_of(cont) != PY_TYPE_CONTINUATION:
        _raise_typeerror(cstr("object is not a continuation"))
        return null()
    return cont


@c_abi_export("py_continuation_class")
def py_continuation_class():
    cls = global_load_ptr("py_continuation_class_cache")
    if not ptr_is_null(cls):
        return cls
    cls = py_class_new_builtin(cstr("continuation"), null(), 0, null(), 0)
    if not ptr_is_null(cls):
        atomic_rmw_i32(
            "or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL, "relaxed",
        )
        global_store_ptr("py_continuation_class_cache", cls)
    return cls


def _py_continuation_new_with_abi(frame_map, slots, resume_pc, resume_abi: int):
    n_slots: int = _continuation_slot_count_from_map(frame_map)
    if n_slots > 0 and ptr_is_null(slots):
        _raise_typeerror(cstr("continuation slots are null"))
        return null()
    # 32, not 24: [24] holds the continuation-root registration node so
    # unregistering is O(1) instead of a walk of the whole root list.
    chunk = calloc(1, 32)
    if ptr_is_null(chunk):
        return null()
    store_i32(chunk, 0, n_slots)
    store_i32(chunk, 4, 0)
    store_i64(chunk, 8, n_slots)
    store_ptr(chunk, 16, null())
    store_ptr(chunk, 24, null())
    chunk_slots = null()
    if n_slots > 0:
        chunk_slots = calloc(n_slots, 8)
        if ptr_is_null(chunk_slots):
            free(chunk)
            return null()
        store_ptr(chunk, 16, chunk_slots)

    cont = pcc_gc_alloc(48, PY_TYPE_CONTINUATION, 0)
    if ptr_is_null(cont):
        if not ptr_is_null(chunk_slots):
            free(chunk_slots)
        free(chunk)
        return null()
    store_ptr(cont, 16, resume_pc)  # resume_pc
    store_ptr(cont, 24, chunk)  # stack_chunk
    store_i64(cont, 32, 1)  # mounted
    store_i64(cont, 40, resume_abi)  # typed resume ABI

    i: int = 0
    while i < n_slots:
        value = load_ptr(slots, i * 8)
        pcc_gc_store_ptr(cont, ptr_add(chunk_slots, i * 8), value)
        i = i + 1
    py_gc_track(cont)
    if py_continuation_unmount(cont, null(), resume_pc) != 0:
        py_decref(cont)
        return null()
    return cont


@c_abi_export("py_continuation_new")
def py_continuation_new(frame_map, slots, resume_pc):
    return _py_continuation_new_with_abi(frame_map, slots, resume_pc, 0)


@c_abi_export("py_continuation_new_typed")
def py_continuation_new_typed(frame_map, slots, resume_pc):
    return _py_continuation_new_with_abi(frame_map, slots, resume_pc, 1)


define_global_i32("pcc_continuation_root_handle_cache", -1)


def _continuation_root_handle_enabled() -> int:
    """Keep the O(n) removal reachable as a measurement control arm.

    ``PCC_CONTINUATION_ROOT_HANDLE=0`` makes unmount not retain the
    registration node, so removal falls back to searching the root list -- the
    behaviour before the handle existed.  One archive, one binary, two arms
    differing in exactly this, which is what an A/B of this change needs.
    Same cached-global idiom as pcc_debug_runtime_enabled.
    """
    slot = global_addr("pcc_continuation_root_handle_cache")
    cached: int = load_i32(slot, 0)
    if cached >= 0:
        return cached
    value: int = 1
    setting = pcc_platform_getenv(cstr("PCC_CONTINUATION_ROOT_HANDLE"))
    if ptr_is_null(setting) == 0:
        if load_i32(setting, 0) & 255 == 48:
            value = 0
    store_i32(slot, 0, value)
    return value


@c_abi_export("py_continuation_mount")
def py_continuation_mount(cont, slots_out) -> int:
    cont = _checked_continuation(cont)
    if ptr_is_null(cont):
        return -1
    chunk = load_ptr(cont, 24)
    if ptr_is_null(chunk):
        return -1
    slots = load_ptr(chunk, 16)
    n_slots: int = load_i64(chunk, 8)
    if load_i64(cont, 32) == 0:
        root_node = load_ptr(chunk, 24)
        store_ptr(chunk, 24, null())
        if ptr_is_null(root_node):
            pcc_gc_unregister_continuation_root(slots)
        else:
            pcc_gc_unregister_continuation_root_node(root_node)
    if not ptr_is_null(slots_out):
        i: int = 0
        while i < n_slots:
            value = load_ptr(slots, i * 8)
            pcc_gc_store_root(ptr_add(slots_out, i * 8), value)
            i = i + 1
    store_i64(cont, 32, 1)
    return 0


@c_abi_export("py_continuation_unmount")
def py_continuation_unmount(cont, slots_in, resume_pc) -> int:
    cont = _checked_continuation(cont)
    if ptr_is_null(cont):
        return -1
    chunk = load_ptr(cont, 24)
    if ptr_is_null(chunk):
        return -1
    slots = load_ptr(chunk, 16)
    n_slots: int = load_i64(chunk, 8)
    if not ptr_is_null(slots_in):
        i: int = 0
        while i < n_slots:
            value = load_ptr(slots_in, i * 8)
            pcc_gc_store_ptr(cont, ptr_add(slots, i * 8), value)
            i = i + 1
    store_ptr(cont, 16, resume_pc)
    if load_i64(cont, 32) != 0:
        if _continuation_root_handle_enabled() != 0:
            store_ptr(
                chunk,
                24,
                pcc_gc_register_continuation_root_node(
                    _continuation_frame_map(cont), slots
                ),
            )
        else:
            pcc_gc_register_continuation_root(
                _continuation_frame_map(cont), slots
            )
    store_i64(cont, 32, 0)
    return 0


@c_abi_export("py_continuation_is_mounted")
def py_continuation_is_mounted(cont) -> int:
    cont = _checked_continuation(cont)
    if ptr_is_null(cont):
        return 0
    if load_i64(cont, 32) != 0:
        return 1
    return 0


@c_abi_export("py_continuation_resume_pc")
def py_continuation_resume_pc(cont):
    cont = _checked_continuation(cont)
    if ptr_is_null(cont):
        return null()
    return load_ptr(cont, 16)


@c_abi_export("py_continuation_resume_abi")
def py_continuation_resume_abi(cont) -> int:
    cont = _checked_continuation(cont)
    if ptr_is_null(cont):
        return 0
    return load_i64(cont, 40)


@c_abi_export("py_continuation_slot_count")
def py_continuation_slot_count(cont) -> int:
    cont = _checked_continuation(cont)
    if ptr_is_null(cont):
        return 0
    chunk = load_ptr(cont, 24)
    if ptr_is_null(chunk):
        return 0
    return load_i64(chunk, 8)


@c_abi_export("py_continuation_get_slot")
def py_continuation_get_slot(cont, index: int):
    cont = _checked_continuation(cont)
    if ptr_is_null(cont):
        return null()
    chunk = load_ptr(cont, 24)
    if ptr_is_null(chunk):
        return null()
    n_slots: int = load_i64(chunk, 8)
    if index < 0 or index >= n_slots:
        exc = py_exc_new(5, cstr("continuation slot out of range"))
        py_raise_owned(exc)
        return null()
    slots = load_ptr(chunk, 16)
    value = pcc_gc_load_ptr(cont, ptr_add(slots, index * 8))
    if ptr_is_null(value):
        value = global_load_ptr("py_None")
    py_incref(value)
    return value


@c_abi_export("py_continuation_set_slot")
def py_continuation_set_slot(cont, index: int, value) -> int:
    cont = _checked_continuation(cont)
    if ptr_is_null(cont):
        return -1
    chunk = load_ptr(cont, 24)
    if ptr_is_null(chunk):
        return -1
    n_slots: int = load_i64(chunk, 8)
    if index < 0 or index >= n_slots:
        exc = py_exc_new(5, cstr("continuation slot out of range"))
        py_raise_owned(exc)
        return -1
    slots = load_ptr(chunk, 16)
    pcc_gc_store_ptr(cont, ptr_add(slots, index * 8), value)
    return 0


def _checked_task(task):
    original = task
    if ptr_is_null(task):
        _raise_typeerror(cstr("object is not a task"))
        return null()
    if is_tagged_int(task):
        _raise_typeerror(cstr("object is not a task"))
        return null()
    task = task
    if _type_of(task) != PY_TYPE_TASK:
        _raise_typeerror(cstr("object is not a task"))
        return null()
    if ptr_eq(task, original) == 0:
        if _type_of(original) == PY_TYPE_TASK:
            pcc_gc_store_ptr(original, ptr_add(original, 16), null())
            pcc_gc_store_ptr(original, ptr_add(original, 24), null())
            pcc_gc_store_ptr(original, ptr_add(original, 32), null())
    return task


@c_abi_export("py_task_new")
def py_task_new(coro):
    task = pcc_gc_alloc(48, PY_TYPE_TASK, 0)
    if ptr_is_null(task):
        return null()
    store_ptr(task, 16, null())  # coro
    store_ptr(task, 24, null())  # result
    store_ptr(task, 32, null())  # waiter
    store_i32(task, 40, 0)  # done low word
    store_i32(task, 44, 0)  # done high word / padding
    if ptr_is_null(coro):
        coro = global_load_ptr("py_None")
    pcc_gc_store_ptr(task, ptr_add(task, 16), coro)
    py_gc_track(task)
    return task


@c_abi_export("py_task_step")
def py_task_step(task):
    task = _checked_task(task)
    if ptr_is_null(task):
        return null()
    if load_i32(task, 40) != 0:
        result = pcc_gc_load_ptr(task, ptr_add(task, 24))
        if ptr_is_null(result):
            result = global_load_ptr("py_None")
        py_incref(result)
        return result
    coro = pcc_gc_load_ptr(task, ptr_add(task, 16))
    result = py_await(coro)
    if ptr_is_null(result):
        return null()
    pcc_gc_store_ptr(task, ptr_add(task, 24), result)
    pcc_gc_store_ptr(task, ptr_add(task, 32), null())
    store_i32(task, 40, 1)
    return result


@c_abi_export("py_task_is_done")
def py_task_is_done(task) -> int:
    task = _checked_task(task)
    if ptr_is_null(task):
        return 1
    if load_i32(task, 40) != 0:
        return 1
    return 0


@c_abi_export("py_task_set_result")
def py_task_set_result(task, result) -> None:
    task = _checked_task(task)
    if ptr_is_null(task):
        return
    if ptr_is_null(result):
        result = global_load_ptr("py_None")
    pcc_gc_store_ptr(task, ptr_add(task, 24), result)
    pcc_gc_store_ptr(task, ptr_add(task, 32), null())
    store_i32(task, 40, 1)


@c_abi_export("py_task_set_waiter")
def py_task_set_waiter(task, waiter) -> None:
    task = _checked_task(task)
    if ptr_is_null(task):
        return
    pcc_gc_store_ptr(task, ptr_add(task, 32), waiter)


@c_abi_export("py_task_get_coro")
def py_task_get_coro(task):
    task = _checked_task(task)
    if ptr_is_null(task):
        return null()
    coro = pcc_gc_load_ptr(task, ptr_add(task, 16))
    if ptr_is_null(coro):
        coro = global_load_ptr("py_None")
    py_incref(coro)
    return coro


@c_abi_export("py_task_get_result")
def py_task_get_result(task):
    task = _checked_task(task)
    if ptr_is_null(task):
        return null()
    result = pcc_gc_load_ptr(task, ptr_add(task, 24))
    if ptr_is_null(result):
        result = global_load_ptr("py_None")
    py_incref(result)
    return result


@c_abi_export("py_task_get_waiter")
def py_task_get_waiter(task):
    task = _checked_task(task)
    if ptr_is_null(task):
        return null()
    waiter = pcc_gc_load_ptr(task, ptr_add(task, 32))
    if ptr_is_null(waiter):
        waiter = global_load_ptr("py_None")
    py_incref(waiter)
    return waiter


@c_abi_export("py_dealloc_task")
def py_dealloc_task(o) -> None:
    coro = pcc_gc_load_ptr(o, ptr_add(o, 16))
    if not ptr_is_null(coro):
        py_decref(coro)
    result = pcc_gc_load_ptr(o, ptr_add(o, 24))
    if not ptr_is_null(result):
        py_decref(result)
    waiter = pcc_gc_load_ptr(o, ptr_add(o, 32))
    if not ptr_is_null(waiter):
        py_decref(waiter)
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_coroutine")
def py_dealloc_coroutine(o) -> None:
    captures = pcc_gc_load_ptr(o, ptr_add(o, 32))
    if not ptr_is_null(captures):
        py_decref(captures)
    args = pcc_gc_load_ptr(o, ptr_add(o, 40))
    if not ptr_is_null(args):
        py_decref(args)
    # The body's cleanup code may run now, when nothing can own this object.
    _coroutine_part_from_body(o)
    result = pcc_gc_load_ptr(o, ptr_add(o, 48))
    if not ptr_is_null(result):
        py_decref(result)
    py_frame_origin_free(load_ptr(o, _CORO_ORIGIN_OFFSET))
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_continuation")
def py_dealloc_continuation(o) -> None:
    chunk = load_ptr(o, 24)
    if not ptr_is_null(chunk):
        slots = load_ptr(chunk, 16)
        if load_i64(o, 32) == 0:
            root_node = load_ptr(chunk, 24)
            store_ptr(chunk, 24, null())
            if ptr_is_null(root_node):
                pcc_gc_unregister_continuation_root(slots)
            else:
                pcc_gc_unregister_continuation_root_node(root_node)
        n_slots: int = load_i64(chunk, 8)
        if not ptr_is_null(slots):
            i: int = 0
            while i < n_slots:
                value = pcc_gc_load_ptr(o, ptr_add(slots, i * 8))
                if not ptr_is_null(value):
                    py_decref(value)
                i = i + 1
            free(slots)
        free(chunk)
    store_ptr(o, 24, null())
    pcc_gc_free_object_memory(o)
