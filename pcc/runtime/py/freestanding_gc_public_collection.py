"""Raw GC configuration and public tracing-collection entrypoints."""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i32, atomic_store_i32, cstr, global_addr, load_i8, load_i32, ptr_is_null, store_i32,
)

__pcc_freestanding__ = True

pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
pcc_publish_counts_alone = extern("pcc_publish_counts_alone", (), c_void)
pcc_threads_enabled = extern("pcc_threads_enabled", (), c_int64)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)


@c_abi_export("pcc_gc_config_setting")
def _setting(raw, unset: i64, most: i64) -> i64:
    """The number that the digits of ``raw`` spell, at most ``most``.

    ``unset`` for no text, an empty one, and one with anything else in it.
    pcc/proof/gc_setting.py proves it for a text of any length."""
    if ptr_is_null(raw) != 0:
        return unset
    if load_i8(raw, 0) == 0:
        return unset
    value: i64 = 0
    i: i64 = 0
    while True:
        ch: i64 = load_i8(raw, i) & 255
        if ch == 0:
            return value
        if ch < 48 or ch > 57:
            return unset
        value = value * 10 + (ch - 48)
        if value > most:
            value = most
        i = i + 1


@c_abi_export("pcc_gc_config_ensure")
def pcc_gc_config_ensure() -> i64:
    if atomic_load_i32(global_addr("pcc_gc_config_initialized"), 0, "acquire") != 0:
        return load_i32(global_addr("pcc_gc_backend_selected"), 0)
    # The same cold-path lock orders configuration, explicit selection and
    # first-allocation freeze. Readers never observe partially chosen policy.
    pcc_py_gc_minor_graph_lock()
    if atomic_load_i32(global_addr("pcc_gc_config_initialized"), 0, "acquire") != 0:
        selected: i64 = load_i32(global_addr("pcc_gc_backend_selected"), 0)
        pcc_py_gc_minor_graph_unlock()
        return selected
    # pcc has one collector: there is nothing to select.
    backend: i64 = 0
    # New containers that ask for a collection, as in gc.set_threshold(n).
    threshold: i64 = _setting(pcc_platform_getenv(cstr("PCC_GC_THRESHOLD")), -1, 2147483647)
    if threshold >= 0:
        atomic_store_i32(global_addr("py_gc_threshold0"), 0, threshold, "release")
    # Unset trusts the caller. The probe checks that a refcount
    # operation names a managed object. An explicit setting audits.
    refcount_probe: i64 = _setting(pcc_platform_getenv(cstr("PCC_GC_REFCOUNT_PROVENANCE_PROBE")), 0, 3)
    store_i32(global_addr("pcc_gc_backend_selected"), 0, backend)
    # The configuration is initialized; publish the frame-registry word.
    store_i32(global_addr("pcc_gc_frame_registry_inactive"), 0, 1)
    store_i32(global_addr("pcc_gc_refcount_provenance_probe"), 0, refcount_probe)
    # The allocator audits double frees at the same level, from its own word.
    store_i32(global_addr("pcc_allocator_double_free_audit"), 0, refcount_probe)
    refcount_fast: i64 = 0
    if refcount_probe == 0 and pcc_threads_enabled() == 0:
        refcount_fast = 1
    store_i32(global_addr("pcc_gc_refcount_fast"), 0, refcount_fast)
    refcount_atomic: i64 = 0
    if refcount_probe == 0:
        refcount_atomic = 1
    store_i32(global_addr("pcc_gc_refcount_atomic"), 0, refcount_atomic)
    pcc_publish_counts_alone()
    store_i32(global_addr("pcc_gc_pins_inert"), 0, refcount_atomic)
    leases_inert: i64 = 0
    if refcount_probe == 0:
        leases_inert = 1
    store_i32(global_addr("pcc_gc_leases_inert"), 0, leases_inert)
    atomic_store_i32(global_addr("pcc_gc_config_initialized"), 0, 1, "release")
    pcc_py_gc_minor_graph_unlock()
    return backend
