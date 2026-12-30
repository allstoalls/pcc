"""Actual direct no-park callsite paths.

True is one successful local enter and False one exit. Return paths
must end at zero. Loop iterations must end at their entry depth; a
fail-stop abort may retain depth but must never underflow. The described
allocation's immutable small_class test is split into the two consistent
source cases, not treated as unrelated condition occurrences. Direct
cross-function transfer primitives are recorded separately; ordinary
callee effects, exceptions that do not return normally, compiler and
platform semantics remain the corresponding composition obligations.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat

# freestanding_gc_frame_registry.py:pcc_gc_note_frame_enter: 3 lexical paths
# freestanding_gc_frame_registry.py:pcc_gc_note_frame_enter_lifo: 2 lexical paths
# freestanding_gc_frame_registry.py:pcc_gc_frame_enter_local_mode: 3 lexical paths
# py_capi_buffer_runtime.py:PyObject_GetBuffer: 2 lexical paths
# py_capi_method_call_runtime.py:_method_view_allocate: 2 lexical paths
# py_capi_method_entry.py:pcc_capi_method_call_entry: 3 lexical paths
# py_capi_method_entry.py:pcc_capi_method_invoke_into: 2 lexical paths
# py_exc_tls.py:py_clear_exception: 2 lexical paths
# py_list_native_entry.py:pcc_list_grow_for_mutation: 2 lexical paths
# py_list_native_entry.py:_py_list_new_framed: 1 lexical paths
# py_list_native_entry.py:_py_list_from_static_items_framed: 1 lexical paths
# py_list_native_entry.py:_py_list_from_owned_roots_framed: 1 lexical paths
# py_list_native_entry.py:_py_list_append_from_slots_framed: 1 lexical paths
# py_list_native_entry.py:py_list_append: 2 lexical paths
# py_list_native_entry.py:py_list_append_fresh_native_instance: 2 lexical paths
# py_list_native_entry.py:py_list_get: 2 lexical paths
# py_list_native_entry.py:py_list_loop_item: 2 lexical paths
# py_list_native_entry.py:py_list_getitem: 2 lexical paths
# py_list_native_entry.py:py_list_get_i64: 2 lexical paths
# py_list_native_entry.py:py_list_get_i64_nonnegative: 2 lexical paths
# py_list_native_entry.py:py_list_set: 2 lexical paths
# py_list_native_entry.py:py_list_get_for_frame: 2 lexical paths
# py_list_native_entry.py:py_list_set_from_owned_root: 2 lexical paths
# py_list_native_entry.py:py_list_setitem: 2 lexical paths
# py_list_native_entry.py:py_list_len: 2 lexical paths
# py_list_native_entry.py:py_list_concat: 2 lexical paths
# py_list_native_entry.py:py_list_copy: 2 lexical paths
# py_list_native_entry.py:py_list_repeat: 2 lexical paths
# py_list_native_entry.py:py_list_contains: 2 lexical paths
# py_list_native_entry.py:py_list_slice: 2 lexical paths
# py_list_native_entry.py:py_list_del_slice: 2 lexical paths
# py_list_native_entry.py:_extend: 2 lexical paths
# py_list_native_entry.py:py_list_insert: 2 lexical paths
# py_list_native_entry.py:py_list_pop: 2 lexical paths
# py_list_native_entry.py:py_list_remove: 1 lexical paths
# py_list_native_entry.py:py_list_clear: 2 lexical paths
# py_list_native_entry.py:py_list_index: 1 lexical paths
# py_list_native_entry.py:py_list_index_range: 1 lexical paths
# py_list_native_entry.py:py_list_count: 1 lexical paths
# py_list_native_entry.py:py_list_reverse: 2 lexical paths
# py_obj.py:pcc_gc_described_alloc_into_root: 3 lexical paths
# py_obj.py:pcc_gc_immortalize: 2 lexical paths
# py_virtual_thread_runtime.py:_start_fresh_on_carrier: 3 lexical paths
# py_virtual_thread_runtime.py:py_virtual_thread_poll_ready: 1 lexical paths
# py_weakref.py:_weakref_run_callback: 2 lexical paths
# transfer freestanding_gc_tracking.py:_tracked_shard_lock: 28e80681e055e41cb4fdd8b2eb00261361ef426d998b29e159985863dc53771d
# transfer freestanding_gc_tracking.py:_tracked_shard_unlock: 6c767d965814b2556cfe9d2cdfbd9dee22e4c4c82deb86cba27ee25070240842
# transfer freestanding_gc_tracking.py:pcc_gc_default_table_lock: 2402eefdffedb458e29991c5b5ecff64edb9adebdee03cc6f461f3a6ccd9c951
# transfer freestanding_gc_tracking.py:pcc_gc_default_table_unlock: 5183ea126c009973fbacd5488c0392a3913d96e52cfc943568595cefcb7771b7
# transfer freestanding_runtime_high_substrate.py:pcc_py_gc_minor_graph_unlock: 7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16
# transfer freestanding_thread_kernel_pthread.py:_graph_wait_acquire: 55f81a5ca5691a290a86d3d8018b84cafa876c8a73b5f6844cd75286090401ed
# transfer py_virtual_thread_runtime.py:_scheduler_lock: 49e7b154b171326778f6533311913b2f81ba262754c46624bec05b961a9e2c54
# transfer py_virtual_thread_runtime.py:_scheduler_unlock: e0d21530d70098159ac16ae5275353a68b016902dcd522b74ea1b1082a11fd7b
# transfer py_virtual_thread_runtime.py:_raw_queue_lock: 68cd5f7fff6ce1093a9d7a395a754d3fcf3f9e845a41aa6e16916d286555f750
# transfer py_virtual_thread_runtime.py:_raw_queue_unlock: 3fade74f5a993b81f04b3a014ffd082533a4701cede6c1cba27d714d7a92fde2

def lexical_paths() -> list[tuple[list[Bool],Nat]]:
    return [
        ([], 0),
        ([True], 1),
        ([True, False], 0)
    ]
