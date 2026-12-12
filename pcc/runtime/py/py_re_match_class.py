"""Shared Match/Pattern class publication into registered owning slots.

Each class has exactly one cache, root handle and mutex. Their common factory
publishes a single winner and copies it into the caller's owning slot.
"""
__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    atomic_rmw_i32,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    global_addr,
    global_store_ptr,
    int_to_ptr,
    load_ptr,
    null,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_ptr,
)
from pcc.runtime.py.py_abi_constants import PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL

py_class_new = extern("py_class_new", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_gc_scheduler_root_register_handle = extern("pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr)
pcc_gc_publish_owned_root = extern("pcc_gc_publish_owned_root", (c_ptr,), c_int64)
pcc_gc_root_copy = extern("pcc_gc_root_copy", (c_ptr, c_ptr), c_int64)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_class_mark_exception_subclass = extern("py_class_mark_exception_subclass", (c_ptr,), c_void)
py_class_setattr = extern("py_class_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)

define_global_ptr_null("pcc_re_match_class")
define_global_ptr_null("pcc_re_match_class_root_handle")
define_global_i64("pcc_re_match_class_mutex_bits", 0)
define_global_ptr_null("pcc_re_pattern_class")
define_global_ptr_null("pcc_re_pattern_class_root_handle")
define_global_i64("pcc_re_pattern_class_mutex_bits", 0)
define_global_ptr_null("pcc_re_error_class")
define_global_ptr_null("pcc_re_error_class_root_handle")
define_global_i64("pcc_re_error_class_mutex_bits", 0)
define_global_i32("pcc_re_error_class_frame_map", 1)


def _regex_class_error(name: c_ptr, message: c_ptr) -> int:
    py_runtime_error_if_unset(name, message)
    return -1


def _regex_class_mutex(bits_slot: c_ptr) -> c_ptr:
    bits: int = atomic_load_i64(bits_slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate: c_ptr = pcc_mutex_new()
    if ptr_is_null(candidate) != 0:
        return null()
    previous: int = atomic_cas_i64(bits_slot, 0, 0, ptr_to_int(candidate), "acq_rel", "acquire")
    if previous != 0:
        pcc_mutex_free(candidate)
        return int_to_ptr(previous)
    return candidate


def _regex_class_unlock(mutex: c_ptr) -> None:
    if pcc_mutex_unlock(mutex) != 0:
        pcc_platform_abort()


def _regex_class_discard(result: c_ptr) -> None:
    pcc_gc_store_root(result, null())


def _regex_error_class_new(result: c_ptr) -> int:
    """Build ``re.PatternError`` (``re.error``) into the empty registered
    ``result``: an ``Exception`` subclass whose ``__module__`` is ``re``."""
    bases: c_ptr = stack_alloc(8)
    # The builtin class is immortal and published; py_class_new roots its
    # copy of the bases before its first safepoint.
    store_ptr(bases, 0, py_exc_builtin_class(1))
    if ptr_is_null(load_ptr(bases, 0)) != 0:
        return -1
    store_ptr(result, 0, py_class_new(cstr("PatternError"), bases, 1, null(), 0))
    if ptr_is_null(load_ptr(result, 0)) != 0:
        return -1
    py_class_mark_exception_subclass(load_ptr(result, 0))
    module: c_ptr = stack_alloc(8)
    store_ptr(module, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_re_error_class_frame_map"), module)
    store_ptr(module, 0, py_str_new(cstr("re"), 2))
    status: int = -1
    if ptr_is_null(load_ptr(module, 0)) == 0:
        status = py_class_setattr(load_ptr(result, 0), cstr("__module__"), load_ptr(module, 0))
    pcc_gc_store_root(module, null())
    pcc_gc_frame_leave(module)
    if status != 0:
        _regex_class_discard(result)
        return -1
    return 0


def _regex_class_copy(result: c_ptr, source: c_ptr, handle_slot: c_ptr, mutex_bits: c_ptr, name: c_ptr,
                      error_class: int) -> int:
    """Fill a fresh registered owning slot with the class: a status, 0 or -1.

    The caller keeps the slot registered and empty on entry and holds no
    graph, container or scheduler lock. Negative status leaves result empty,
    except invalid nonempty input (which is left untouched). No raw class
    pointer crosses the factory's ordinary managed prologue or its return.
    The one collector takes no lease.
    """
    if ptr_is_null(result) != 0:
        return _regex_class_error(name, cstr("missing registered result slot"))
    if ptr_is_null(load_ptr(result, 0)) == 0:
        return _regex_class_error(name, cstr("result slot is not empty"))
    mutex: c_ptr = _regex_class_mutex(mutex_bits)
    if ptr_is_null(mutex) != 0:
        return _regex_class_error(name, cstr("mutex allocation failed"))
    if pcc_mutex_lock(mutex) != 0:
        return _regex_class_error(name, cstr("mutex acquisition failed"))
    cached: int = 0
    if ptr_is_null(pcc_gc_load_ptr(null(), source)) == 0:
        cached = 1
    _regex_class_unlock(mutex)
    if cached != 0:
        if pcc_gc_root_copy(result, source) < 0:
            return _regex_class_error(name, cstr("cached owner copy failed"))
        return 0

    # Construct outside the publication mutex. A loser must remain collectible:
    # py_class_new_builtin would immortalize it before the winner is known.
    if error_class != 0:
        if _regex_error_class_new(result) < 0:
            return _regex_class_error(name, cstr("class allocation failed"))
    else:
        store_ptr(result, 0, py_class_new(name, null(), 0, null(), 0))
    if ptr_is_null(load_ptr(result, 0)) != 0:
        return _regex_class_error(name, cstr("class allocation failed"))
    if pcc_gc_publish_owned_root(result) < 0:
        _regex_class_discard(result)
        return _regex_class_error(name, cstr("class root publication failed"))
    if pcc_mutex_lock(mutex) != 0:
        _regex_class_discard(result)
        return _regex_class_error(name, cstr("publication mutex acquisition failed"))
    if ptr_is_null(pcc_gc_load_ptr(null(), source)) == 0:
        _regex_class_unlock(mutex)
        _regex_class_discard(result)
        if pcc_gc_root_copy(result, source) < 0:
            return _regex_class_error(name, cstr("winner owner copy failed"))
        return 0

    if ptr_is_null(load_ptr(handle_slot, 0)) != 0:
        handle: c_ptr = pcc_gc_scheduler_root_register_handle(source)
        if ptr_is_null(handle) != 0:
            _regex_class_unlock(mutex)
            _regex_class_discard(result)
            return _regex_class_error(name, cstr("global root registration failed"))
        store_ptr(handle_slot, 0, handle)
    if pcc_gc_root_copy(source, result) < 0:
        _regex_class_unlock(mutex)
        _regex_class_discard(result)
        return _regex_class_error(name, cstr("global owner publication failed"))
    # Only the published winner acquires builtin-type lifetime semantics.
    # Its result and global owners keep this raw header alive across untracking.
    py_gc_untrack(load_ptr(result, 0))
    atomic_rmw_i32("or", load_ptr(result, 0), PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL, "relaxed")
    _regex_class_unlock(mutex)
    return 0


@c_abi_export("pcc_re_match_class_copy")
def pcc_re_match_class_copy(result: c_ptr) -> int:
    return _regex_class_copy(result, global_addr("pcc_re_match_class"),
        global_addr("pcc_re_match_class_root_handle"),
        global_addr("pcc_re_match_class_mutex_bits"), cstr("re.Match"), 0)


@c_abi_export("pcc_re_pattern_class_copy")
def pcc_re_pattern_class_copy(result: c_ptr) -> int:
    return _regex_class_copy(result, global_addr("pcc_re_pattern_class"),
        global_addr("pcc_re_pattern_class_root_handle"),
        global_addr("pcc_re_pattern_class_mutex_bits"), cstr("re.Pattern"), 0)


@c_abi_export("py_re_error_type")
def py_re_error_type() -> c_ptr:
    """NEW reference to ``re.error``, the same class on every call."""
    result: c_ptr = stack_alloc(8)
    store_ptr(result, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_re_error_class_frame_map"), result)
    _regex_class_copy(result, global_addr("pcc_re_error_class"),
        global_addr("pcc_re_error_class_root_handle"),
        global_addr("pcc_re_error_class_mutex_bits"), cstr("re.PatternError"), 1)
    pcc_gc_frame_leave(result)
    return pcc_gc_take_slot(result)
