"""Objects whose references the compiled code counts itself.

pcc/ir/objects.py emits that code and describes the words of an object and of
its descriptor. Here the objects are ordinary ones of the described kind: they
come from the object slabs, the tracked population paces the collections, and
the collector finds their cycles from their counts. The slot walker
(freestanding_gc_described_layout.py) reads their descriptors.

The compiled code has no other gate, so an allocation gives an automatic
collection its turn. Every object is consistent there: what a frame owns is a
count that no slot accounts for. Freeing an object is never such a gate.

Only one thread uses the objects of a module, and its counts are not atomic.
So a process with such objects marks in its mutators' stops, and never again on
a collector thread, which would take references with the world running.
"""

__pcc_runtime_port__ = True
# As in py_obj.py, an annotated int is a native word here.

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_GC_DEALLOCATING, PY_FLAG_GC_TRACKED, PY_TYPE_DESCRIBED_LAYOUT, PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
)
from pcc.unsafe import (
    atomic_load_i32, atomic_rmw_i32, atomic_store_i32, define_global_i32, free, global_addr, load_i32,
    load_i64, memset, null, ptr_is_null, store_i32, store_i64, store_ptr,
)

pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
pcc_gc_safepoint = extern("pcc_gc_safepoint", (), c_void)
pcc_gc_note_alloc = extern("pcc_gc_note_alloc", (c_int64,), c_void)
pcc_gc_fix_backend = extern("pcc_gc_fix_backend", (), c_void)
pcc_gc_pointer_register = extern("pcc_gc_pointer_register", (c_ptr,), c_int64)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_gc_backend0_full_end_concurrent = extern("pcc_gc_backend0_full_end_concurrent", (), c_void)
pcc_allocator_alloc_object = extern("pcc_allocator_alloc_object", (c_int64,), c_ptr)
pcc_allocator_object_publish_fresh = extern("pcc_allocator_object_publish_fresh", (c_ptr,), c_int64)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)

_VERSION = 2
_DESCRIPTOR = 16
_ELEMENTS = 24
_FIRST = 32
# No process has room for more elements, or a language for longer ones, and
# the product of the two is a positive word.
_MOST_ELEMENTS = 281474976710656
_MOST_STRIDE = 16384
# The compiled code keeps dead objects of up to this many bytes for later
# ones of their size, which may have slots (POOLED in pcc/ir/objects.py).
_KEPT_BYTES = 160
_KEPT_OBJECTS = 1024

define_global_i32("pcc_counted_objects_ready", 0)


@c_abi_export("pcc_counted_objects_prepare")
def _prepare() -> None:
    """Before the first object: fix the collector and end its thread."""
    if atomic_load_i32(global_addr("pcc_gc_backend_frozen"), 0, "acquire") == 0:
        pcc_gc_fix_backend()
    pcc_gc_backend0_full_end_concurrent()
    atomic_store_i32(global_addr("pcc_counted_objects_ready"), 0, 1, "release")


@c_abi_export("pcc_rt_object_alloc")
def pcc_rt_object_alloc(descriptor, elements: int) -> c_ptr:
    """A zeroed object with the count 1, or null."""
    if ptr_is_null(descriptor) != 0 or elements < 0 or load_i64(descriptor, 0) != _VERSION:
        return null()
    prefix: int = load_i64(descriptor, 8)
    stride: int = load_i64(descriptor, 16)
    if prefix < _FIRST or stride < 0 or stride > _MOST_STRIDE or elements > _MOST_ELEMENTS:
        return null()
    if atomic_load_i32(global_addr("pcc_counted_objects_ready"), 0, "acquire") == 0:
        _prepare()
    if atomic_load_i32(global_addr("pcc_gc_backend4_auto_step_pending"), 0, "acquire") != 0:
        pcc_gc_safepoint()
    else:
        pcc_thread_safepoint()
    size: int = prefix + stride * elements
    pcc_gc_note_alloc(size)
    made = pcc_allocator_alloc_object(size)
    if ptr_is_null(made) != 0:
        return null()
    memset(made, 0, size)
    store_ptr(made, _DESCRIPTOR, descriptor)
    store_i64(made, _ELEMENTS, elements)
    store_i64(made, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
    store_i32(made, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_DESCRIBED_LAYOUT)
    published: int = pcc_allocator_object_publish_fresh(made)
    if published == 0:
        # A large mapping: the index of managed addresses knows it instead.
        published = pcc_gc_pointer_register(made)
    if published < 0:
        free(made)
        return null()
    if (stride == 0 and prefix <= _KEPT_BYTES) or load_i64(descriptor, 32) + load_i64(descriptor, 40) * elements != 0:
        py_gc_track(made)
    return made


@c_abi_export("pcc_rt_object_free")
def pcc_rt_object_free(dead) -> None:
    """Take back an object with the count 1 whose descriptor shows no slots."""
    if (load_i32(dead, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_TRACKED) != 0:
        py_gc_untrack(dead)
    store_i64(dead, PYOBJECTHEADER_REFCOUNT_OFFSET, 0)
    atomic_rmw_i32("or", dead, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_GC_DEALLOCATING, "release")
    pcc_gc_free_object_memory(dead)


@c_abi_export("pcc_rt_object_pool")
def pcc_rt_object_pool() -> int:
    """How many dead objects of one size the compiled code may keep."""
    return _KEPT_OBJECTS
