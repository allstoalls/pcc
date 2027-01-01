"""The memory orders of the runtime's locks and reference counts.

Written by ``python -m pcc.proof.extract_orders``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.order_words import AcqRel, Acquire, Order, Relaxed, Release
from pcc.proof.prelude import Cons, List, Nil


def takes() -> List[Order]:
    """Where a lock is taken."""
    return (
        Cons(Acquire(),  # freestanding_allocator.py: pcc_allocator_lock_acquire
        Cons(Acquire(),  # freestanding_extension_lock.py: pcc_extension_lock_try
        Cons(AcqRel(),  # freestanding_gc_cycle_incremental.py: _join_barred_worker
        Cons(AcqRel(),  # freestanding_gc_cycle_incremental.py: _worker_start
        Cons(AcqRel(),  # freestanding_gc_cycle_incremental.py: pcc_gc_cycle_worker_shutdown
        Cons(AcqRel(),  # freestanding_gc_pressure.py: pcc_gc_pressure_poll
        Cons(AcqRel(),  # freestanding_gc_root_registry.py: _continuation_root_spin_acquire
        Cons(AcqRel(),  # freestanding_gc_root_registry.py: _scheduler_root_spin_acquire
        Cons(AcqRel(),  # freestanding_gc_tracking.py: _tracked_shard_lock
        Cons(AcqRel(),  # freestanding_gc_tracking.py: pcc_gc_default_table_lock
        Cons(Acquire(),  # freestanding_linux_libc.py: _atexit_acquire
        Cons(AcqRel(),  # freestanding_linux_libc.py: exit_c
        Cons(Acquire(),  # freestanding_linux_libc.py: pthread_atfork_c
        Cons(AcqRel(),  # freestanding_linux_thread_data.py: pthread_once
        Cons(Acquire(),  # freestanding_linux_threads.py: mutex_trylock
        Cons(Acquire(),  # freestanding_memory_trace.py: _acquire
        Cons(Acquire(),  # freestanding_platform_env.py: _env_lock_acquire
        Cons(Acquire(),  # freestanding_shared_raw.py: _lock
        Cons(Acquire(),  # freestanding_stdio.py: _registry_acquire
        Cons(Acquire(),  # freestanding_thread_kernel_pthread.py: _container_acquire
        Cons(AcqRel(),  # freestanding_thread_kernel_pthread.py: _graph_wait_acquire
        Cons(Acquire(),  # freestanding_thread_kernel_pthread.py: _primitive_current
        Cons(AcqRel(),  # freestanding_thread_kernel_pthread.py: _world_init
        Cons(Acquire(),  # freestanding_thread_kernel_pthread.py: pcc_container_lock
        Cons(AcqRel(),  # freestanding_thread_kernel_pthread.py: pcc_thread_graph_lock_acquire_for
        Cons(Acquire(),  # freestanding_time_format.py: intern_zone
        Cons(Acquire(),  # freestanding_windows.py: _atexit_acquire
        Cons(AcqRel(),  # freestanding_windows.py: exit_c
        Cons(Acquire(),  # freestanding_windows.py: fd_lock
        Cons(Acquire(),  # freestanding_windows_process.py: lock
        Cons(AcqRel(),  # freestanding_windows_signal.py: ensure_handler
        Cons(AcqRel(),  # freestanding_windows_socket.py: ensure
        Cons(AcqRel(),  # freestanding_windows_threads.py: pthread_once
        Cons(Acquire(),  # py_capi_critical_section_runtime.py: _take
        Cons(Acquire(),  # py_capi_critical_section_runtime.py: _wait_for
        Cons(Acquire(),  # py_capi_thread_runtime.py: PyThread_acquire_lock
        Cons(Acquire(),  # py_capi_thread_runtime.py: PyThread_acquire_lock_timed
        Cons(Acquire(),  # py_capi_type_runtime.py: PyMutex_Lock
        Cons(AcqRel(),  # py_dlpack_runtime.py: _managed_deleter
        Cons(AcqRel(),  # py_gen.py: py_gen_take_completed
        Cons(AcqRel(),  # py_module_attrs_runtime.py: _name_table_grow
        Cons(AcqRel(),  # py_runtime_log.py: _init_once
        Cons(AcqRel(),  # py_runtime_log.py: _thread_transition_event
        Cons(AcqRel(),  # py_runtime_log.py: _write_lock_acquire
        Cons(AcqRel(),  # py_runtime_log.py: pcc_runtime_log_close
        Cons(Acquire(),  # py_str_accessors.py: _intern_lock
        Cons(AcqRel(),  # py_virtual_thread_runtime.py: _publish_ready_node
        Cons(Acquire(),  # py_virtual_thread_runtime.py: _raw_queue_lock
        Cons(AcqRel(),  # py_virtual_thread_runtime.py: _start_fresh_on_carrier
        Cons(AcqRel(),  # py_virtual_thread_runtime.py: py_virtual_thread_cancel
        Cons(AcqRel(),  # py_virtual_thread_runtime.py: py_virtual_thread_carrier_pool_stop
        Nil())))))))))))))))))))))))))))))))))))))))))))))))))))
    )


def gives() -> List[Order]:
    """Where a lock is given up."""
    return (
        Cons(Release(),  # freestanding_allocator.py: pcc_allocator_lock_release
        Cons(Release(),  # freestanding_extension_lock.py: pcc_extension_lock_release
        Cons(Release(),  # freestanding_gc_external_resource.py: pcc_freestanding_gc_external_lock_release
        Cons(Release(),  # freestanding_gc_root_registry.py: _continuation_root_spin_release
        Cons(Release(),  # freestanding_gc_root_registry.py: _scheduler_root_spin_release
        Cons(Release(),  # freestanding_gc_tracking.py: _tracked_shard_unlock
        Cons(Release(),  # freestanding_gc_tracking.py: pcc_gc_default_table_lock
        Cons(Release(),  # freestanding_gc_tracking.py: pcc_gc_default_table_unlock
        Cons(Release(),  # freestanding_linux_libc.py: _atexit_release
        Cons(Release(),  # freestanding_linux_libc.py: fork_c
        Cons(Release(),  # freestanding_linux_libc.py: pthread_atfork_c
        Cons(Release(),  # freestanding_linux_thread_data.py: pthread_rwlock_init
        Cons(Release(),  # freestanding_linux_thread_data.py: pthread_rwlock_unlock
        Cons(Release(),  # freestanding_memory_trace.py: _release
        Cons(Release(),  # freestanding_platform_env.py: _env_lock_release
        Cons(Release(),  # freestanding_shared_raw.py: _unlock
        Cons(Release(),  # freestanding_stdio.py: _registry_release
        Cons(Release(),  # freestanding_thread_kernel_pthread.py: _graph_wait_release
        Cons(Release(),  # freestanding_thread_kernel_pthread.py: _primitive_current
        Cons(Release(),  # freestanding_thread_kernel_pthread.py: pcc_container_lock_drain
        Cons(Release(),  # freestanding_thread_kernel_pthread.py: pcc_container_unlock
        Cons(Release(),  # freestanding_thread_kernel_pthread.py: pcc_container_unlock_pair
        Cons(Release(),  # freestanding_thread_kernel_pthread.py: pcc_thread_graph_lock_release
        Cons(Release(),  # freestanding_time_format.py: intern_zone
        Cons(Release(),  # freestanding_windows.py: _atexit_release
        Cons(Release(),  # freestanding_windows.py: fd_unlock
        Cons(Release(),  # freestanding_windows_process.py: unlock
        Cons(Release(),  # py_capi_critical_section_runtime.py: _release
        Cons(Release(),  # py_capi_critical_section_runtime.py: _take
        Cons(Release(),  # py_capi_thread_runtime.py: PyThread_release_lock
        Cons(Release(),  # py_capi_type_runtime.py: PyMutex_Unlock
        Cons(Release(),  # py_runtime_log.py: _write_lock_release
        Cons(Release(),  # py_str_accessors.py: _intern_unlock
        Cons(Release(),  # py_virtual_thread_runtime.py: _raw_queue_unlock
        Nil()))))))))))))))))))))))))))))))))))
    )


def counts_first() -> List[Order]:
    """Where a reference count above one is decremented."""
    return (
        Cons(Release(),  # freestanding_gc_root_operations.py: pcc_gc_release_nonterminal_tail
        Cons(Release(),  # py_obj.py: _pcc_gc_store_root_counted
        Cons(Release(),  # py_obj.py: pcc_gc_store_field_ptr
        Cons(Release(),  # py_obj.py: py_decref
        Nil()))))
    )


def counts_last() -> List[Order]:
    """Where a reference count is decremented, to zero as well."""
    return (
        Cons(AcqRel(),  # freestanding_thread_kernel_pthread.py: pcc_refcount_decref
        Nil())
    )


def counts_undone() -> List[Order]:
    """Where an increment is taken back by the thread that made it, which has another reference."""
    return (
        Cons(Relaxed(),  # py_obj.py: pcc_gc_root_copy_lease
        Nil())
    )
