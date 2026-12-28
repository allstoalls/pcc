"""The runtime's list functions, run unchanged over a memory model.

Raw memory and GC operations are deterministic host models; these tests are not
native execution, relocation, concurrency or resource-limit evidence.
"""
from __future__ import annotations

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.owned_runtime_model import Obj, Ptr, ROOT, Runtime
from tests.python.runtime_body_model import load_functions

LIST_SOURCE = ROOT / 'pcc/runtime/py/py_list.py'
LIST_ENTRY = LIST_SOURCE.with_name('py_list_native_entry.py')
LIST_FUNCTIONS = {"py_list_new", "py_list_append", "py_list_get", "py_list_set",
                  "py_list_setitem", "py_list_len"}


class ActualLists:
    """Run real list control flow over the existing nonmoving memory model.

    No list capacity/length/get/set/append semantics are reimplemented here.
    GC plans record the actual stores but do not emulate a moving collector.
    Four elements are reserved, so no payload growth is needed.
    """
    def __init__(self, runtime, backend=0, threads=0):
        self.runtime = runtime
        self.backend, self.threads = backend, threads
        self.lists = []
        self.stores = []
        self.lock_depth = 0
        ns = runtime.ns
        ns.update({
            'pcc_gc_backend': lambda: self.backend,
            'pcc_threads_enabled': lambda: self.threads,
            'pcc_gc_alloc': self.allocate,
            'pcc_gc_pointer_is_managed': lambda p: int(isinstance(p, (Ptr, Obj))),
            'pcc_gc_note_slot_write_barrier': lambda *args: None,
            'pcc_gc_publish_initialized': lambda *args: None,
            'py_gc_track': lambda *args: None,
            'pcc_gc_store_ptr': self.store,
            'pcc_gc_store_ptr_plan_init': lambda *args: None,
            'pcc_gc_store_ptr_plan_finish': lambda *args: None,
            'pcc_gc_store_ptr_plan_commit_locked': self.commit,
            'pcc_gc_retain_plan_prepare_locked': lambda plan, value: value,
            'pcc_gc_retain_plan_finish': lambda *args: None,
            'pcc_py_gc_minor_graph_lock': self.lock,
            'pcc_py_gc_minor_graph_unlock': self.unlock,
            'pcc_platform_abort': lambda: pytest.fail('unexpected GC abort'),
            '_pcc_debug_bad_incref': lambda *args: pytest.fail('invalid list'),
        })
        runtime.global_store('pcc_gc_config_initialized', 1)
        runtime.global_store('pcc_gc_list_container_mode', int(bool(threads)))
        ns.update(pcc_container_lock=lambda owner: self.lock(),
                  pcc_container_unlock=lambda owner: self.unlock(),
                  atomic_load_i64=lambda base, offset, order: runtime.read(base, offset))
        load_functions(LIST_SOURCE.with_name('freestanding_thread_kernel_pthread.py'),
                       {'pcc_gc_native_frame_bind_map', 'pcc_gc_native_frame_unbind_map'}, ns)
        load_functions(LIST_SOURCE, {'_native_body_' + name for name in LIST_FUNCTIONS}, ns)
        load_functions(LIST_ENTRY, LIST_FUNCTIONS | {'pcc_list_native_prepare_root'}, ns)
        ns['_prepare_moving_root'] = ns['pcc_list_native_prepare_root']

    def allocate(self, size, tag, flags):
        expected = abi.PYLISTOBJECT_SIZE + (4 * abi.C_POINTER_SIZE if self.threads else 0)
        assert size == expected and tag == abi.PY_TYPE_LIST
        value = self.runtime.alloc(size)
        self.runtime.write(value, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, tag)
        self.runtime.write(value, abi.PYOBJECTHEADER_FLAGS_OFFSET, flags)
        self.lists.append(value)
        return value

    def lock(self):
        self.lock_depth += 1

    def unlock(self):
        assert self.lock_depth > 0
        self.lock_depth -= 1

    def store(self, owner, slot, value):
        self.stores.append((owner, slot.offset, value))
        self.runtime.write(slot, 0, value)

    def commit(self, plan, owner, slot, value):
        assert self.lock_depth > 0
        self.store(owner, slot, value)
        return 1

    def items(self, state):
        count = self.runtime.read(state, abi.PYLISTOBJECT_LENGTH_OFFSET)
        data = self.runtime.read(state, abi.PYLISTOBJECT_ITEMS_OFFSET)
        return [self.runtime.read(data, 8 * i) for i in range(count)]

    def assert_released(self):
        assert self.lock_depth == 0
        assert not self.runtime.frames and not self.runtime.leases
        assert not self.runtime.handles


@pytest.mark.parametrize('backend', (0,))
@pytest.mark.parametrize('threads', (0, 1))
def test_list_capacity_is_not_length_and_internal_access_is_nonraising(backend, threads):
    runtime = Runtime()
    lists = ActualLists(runtime, backend, threads)
    ns = runtime.ns
    state = ns['py_list_new'](4)
    assert ns['py_list_len'](state) == 0
    assert runtime.read(state, abi.PYLISTOBJECT_CAPACITY_OFFSET) == 4
    for index in range(4):
        assert ns['py_list_set'](state, index, runtime.true) is None
        assert ns['py_list_get'](state, index) is None
    assert runtime.error is None and ns['py_list_len'](state) == 0
    values = [runtime.string('name'), runtime.false, runtime.true, runtime.none]
    for value in values:
        ns['py_list_append'](state, value)
        assert runtime.error is None
    assert lists.items(state) == values
    assert ns['py_list_len'](state) == 4
    assert ns['py_list_get'](state, -1) is runtime.none
    assert ns['py_list_setitem'](state, 3, runtime.false) == 0
    assert ns['py_list_get'](state, 3) is runtime.false
    lists.assert_released()


@pytest.mark.parametrize('threads', (0, 1))
def test_list_membership_frames_only_the_first_pending_comparison(threads):
    runtime = Runtime()
    lists = ActualLists(runtime, threads=threads)
    ns = runtime.ns
    load_functions(LIST_SOURCE, {'pcc_list_contains_plain', '_native_body_py_list_contains'}, ns)
    load_functions(LIST_ENTRY, {'py_list_contains'}, ns)
    state = ns['py_list_new'](4)
    for value in (-2, 5):
        ns['py_list_append'](state, value)
    contains = ns['py_list_contains']
    # No frame hooks are installed yet. Both paths must release the lock.
    assert contains(state, 5) == 1
    assert contains(state, -3) == 0
    lists.assert_released()

    probe = Obj('probe')
    ns['py_list_append'](state, probe)
    reads = []
    comparisons = []

    def load(owner, slot):
        value = runtime.read(slot, 0)
        if owner is state:
            assert lists.lock_depth == 1
            reads.append(value)
        return value

    def compare(candidate, query):
        assert lists.lock_depth == 0 and len(runtime.frames) == 1
        assert [runtime.read(slot, 0) for slot in runtime.handles.values()] == [probe]
        comparisons.append((candidate, query))
        assert contains(state, -2) == 1
        ns['py_list_append'](state, query)
        return 0

    ns.update(
        pcc_thread_no_park_enter=lambda: None,
        pcc_thread_no_park_exit=lambda: None,
        pcc_gc_native_frame_enter=lambda frame, ranges, count: runtime.frames.append(frame),
        pcc_gc_native_frame_leave=runtime.frames.remove,
        pcc_gc_native_root_bind_range=lambda slot, count: runtime.register(slot),
        pcc_gc_native_root_unbind=runtime.handles.pop,
        pcc_gc_load_ptr=load,
        py_obj_eq=compare,
    )
    assert contains(state, 7) == 1
    assert comparisons == [(probe, 7)]
    # The scan observes the probe, then the protected comparison reloads
    # it. A nested hit and the newly appended item are the only other reads.
    assert reads == [-2, 5, probe, probe, -2, 7]
    lists.assert_released()
