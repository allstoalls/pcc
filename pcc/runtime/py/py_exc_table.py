"""pcc-Python runtime ported from the removed C file py_exc_table.c.

Re-implements py_exc_builtin_class — the lazy-bootstrap accessor for
builtin exception classes. The STATIC ARRAYS (PY_EXC_BUILTIN_NAMES
and PY_EXC_PARENT) and per-tag class cache live in substrate storage,
but this Python port reaches them directly through pcc.unsafe global
and typed memory primitives.

Returned by: PyClassObject*. Recursive on parent chain.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void
from pcc.runtime.py.py_abi_constants import C_POINTER_SIZE
from pcc.unsafe import (
    atomic_store_i64,
    atomic_load_i64,
    define_global_i32,
    cstr,
    free,
    global_addr,
    int_to_ptr,
    load_i32,
    load_ptr,
    malloc,
    null,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_ptr,
)

pcc_class_new_cache_candidate = extern(
    "pcc_class_new_cache_candidate", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr
)
pcc_class_publish_cache_candidate = extern("pcc_class_publish_cache_candidate", (c_ptr,), c_int64)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
define_global_i32("pcc_exc_cache_candidate_frame_map", 1)

# Generated ABI constants are compile-time static exports in library-object
# builds; no stripped module initializer is needed to consume them.


def _exc_name(tag: int):
    return load_ptr(global_addr("PY_EXC_BUILTIN_NAMES"), tag * C_POINTER_SIZE)


def _exc_parent(tag: int) -> int:
    return load_i32(global_addr("PY_EXC_PARENT"), tag * 4)


def _exc_cache_get(tag: int):
    bits: int = atomic_load_i64(
        global_addr("py_exc_classes"), tag * C_POINTER_SIZE, "acquire"
    )
    return int_to_ptr(bits)


def _exc_cache_publish(tag: int, candidate_slot):
    cache = global_addr("py_exc_classes")
    off: int = tag * C_POINTER_SIZE
    failed: int = 0
    pcc_py_gc_minor_graph_lock()
    if atomic_load_i64(cache, off, "acquire") == 0:
        cls = pcc_gc_load_ptr(null(), candidate_slot)
        if pcc_class_publish_cache_candidate(cls) != 0:
            failed = 1
        else:
            atomic_store_i64(cache, off, ptr_to_int(cls), "release")
            store_ptr(candidate_slot, 0, null())
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_root(candidate_slot, null())
    pcc_gc_frame_leave(candidate_slot)
    if failed != 0:
        py_raise_owned(py_exc_new(19, cstr("class list allocation failed")))
        return null()
    return _exc_cache_get(tag)


@c_abi_export("py_exc_builtin_class_if_made")
def py_exc_builtin_class_if_made(exception_tag: int):
    """The builtin exception class ``exception_tag`` if it exists already,
    else NULL: unlike py_exc_builtin_class it never constructs one, so class
    construction can ask it while that class is the one being built."""
    if exception_tag < 0 or exception_tag >= 65:  # PY_EXC_N_BUILTIN
        return null()
    return _exc_cache_get(exception_tag)


@c_abi_export("py_exc_builtin_class")
def py_exc_builtin_class(tag: int):
    n_builtin: int = 65  # PY_EXC_N_BUILTIN
    if tag < 0 or tag >= n_builtin:
        tag = 1  # PY_EXC_EXCEPTION

    cached = _exc_cache_get(tag)
    if not ptr_is_null(cached):
        return cached

    parent: int = _exc_parent(tag)
    base = null()
    if parent >= 0:
        base = py_exc_builtin_class(parent)

    bases_ptr = null()
    n_bases: int = 0
    if not ptr_is_null(base):
        # py_class_new copies this temporary one-slot bases array.
        bases_ptr = malloc(C_POINTER_SIZE)
        store_ptr(bases_ptr, 0, base)
        n_bases = 1

    name_cstr = _exc_name(tag)
    cls = pcc_class_new_cache_candidate(name_cstr, bases_ptr, n_bases, null(), 0)

    if not ptr_is_null(cls):
        # Register before temp-array free or publication entry can safepoint.
        # A literal-sized slot preserves precise stack-map alloca identity.
        candidate_slot = stack_alloc(8)
        store_ptr(candidate_slot, 0, cls)
        pcc_gc_frame_enter(global_addr("pcc_exc_cache_candidate_frame_map"), candidate_slot)
        free(bases_ptr)
        return _exc_cache_publish(tag, candidate_slot)

    free(bases_ptr)
    return cls
