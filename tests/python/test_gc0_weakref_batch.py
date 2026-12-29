"""GC0 weakref callbacks use the fixed candidate batch and counted holds.

Actual weakref constructor, unlink, callback and GC0 batch bodies execute over
raw-memory/allocator primitives. The caller supplies its candidate predicate;
native lifecycle comparison separately verifies the complete collector.
Specification: docs/project-intent.md, weakrefs/finalizers/resurrection.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import load_functions


SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_weakref.py"


class WeakBatch:
    def __init__(self, backend=0):
        self.backend = backend
        self.words = {
            0xE018: backend,  # frozen collector
            0xE020: 0,
            # This legacy-list model runs with the target directory retired
            # (pcc_weak_target_dir_disabled): invalidation walks the lists.
            # directory_model() enables it over model memory.
            0xE028: 1,
        }
        self.lock_depth = 0
        self.lock_acquisitions = 0
        self.target_reads = 0  # loads of a weakref's target field
        # py_weakref_head and an open weak window's py_weakref_late_head.
        self.heads = {"py_weakref_head": 0, "py_weakref_late_head": 0}
        self.none = 0xF000
        self.next = 0x10000
        # Stack scratch is not a heap allocation or an owner. Keep its
        # address stream disjoint so silent-pass heap invariants stay strict.
        self.stack_next = 0x100000000
        self.stack_sizes = []
        self.candidates = set()
        self.callbacks = {}
        self.refcounts = {}
        self.tuples = {}
        self.events = []
        self.allocated = []  # Raw malloc allocations, not managed objects.
        self.raw_freed = []
        self.managed_allocated = []
        self.managed_freed = []
        self.tuple_allocated = []
        self.freed = []  # Both domains, also used by the stale-read poison.
        self.poison_freed = False
        self.sizes = {}
        self.malloc_calls = 0
        self.fail_at = 0
        self.fail_tracking = False
        self.tracked = []
        self.errors = []
        self.calls = []
        self.stopped = True
        ns = {name: getattr(abi, name) for name in dir(abi) if name.startswith("PY")}
        ns.update(
            load_i32=self.load, load_i64=self.load, load_ptr=self.load,
            atomic_load_i32=lambda base, offset, _: self.load(base, offset),
            atomic_store_i32=lambda base, offset, value, _: self.store(base, offset, value),
            atomic_rmw_i32=self.atomic_rmw,
            atomic_load_i64=lambda base, offset, _: self.load(base, offset),
            atomic_cas_i64=self.atomic_cas,
            pcc_py_gc_minor_graph_lock=self.graph_lock,
            pcc_py_gc_minor_graph_unlock=self.graph_unlock,
            store_i32=self.store, store_i64=self.store, store_ptr=self.store,
            global_load_ptr=lambda name: self.none if name == "py_None" else self.heads[name],
            global_store_ptr=self.global_store,
            global_addr=self.window_addr,
            ptr_is_null=lambda value: int(value == 0), is_tagged_int=lambda value: value & 1,
            ptr_eq=lambda left, right: int(left == right), ptr_add=lambda base, offset: base + offset,
            null=lambda: 0, cstr=lambda text: text,
            malloc=self.malloc, free=self.free,
            stack_alloc=self.stack_alloc,
            pcc_gc_backend=lambda: self.backend,
            pcc_thread_owns_stopped_world=lambda: int(self.stopped),
            pcc_gc_backend0_is_weak_candidate=lambda obj: int(obj in self.candidates),
            pcc_platform_abort=lambda: (_ for _ in ()).throw(RuntimeError("abort")),
            pcc_gc_note_relocation_read=lambda obj: obj,
            pcc_gc_load_ptr=lambda owner, slot: self.load(slot),
            pcc_gc_store_ptr=self.store_owned,
            pcc_gc_alloc=self.allocate_object,
            pcc_gc_publish_initialized=lambda obj: self.events.append(("publish", obj)),
            pcc_gc_free_object_memory=self.free_object,
            pcc_diagnostics_runtime_log_event_code=lambda *args: None,
            py_incref=self.incref, py_decref=self.decref,
            py_gc_track=self.track,
            py_tuple_new=self.tuple_new, py_tuple_set_item=self.tuple_set,
            py_obj_call=self.call,
            py_clear_exception=lambda: self.events.append(("clear_error",)),
            # This batch model has no pending caller exception. The dedicated
            # callback-boundary model exercises preservation and nested errors.
            py_current_exception=lambda: 0,
            py_exc_new=lambda code, message: (code, message),
            py_raise_owned=self.errors.append,
        )
        names = {"_py_none", "_unlink", "py_weakref_new", "py_dealloc_weakref",
                 "_weakref_run_callback", "py_weakref_invalidate_gc0_candidates",
                 "py_weakref_clear_gc0_candidates", "py_weakref_clear_gc0_candidates_open", "py_weakref_refs_of",
                 "py_weakref_invalidate", "py_weakref_call", "py_weakref_callback", "_incref_unless_dying"}
        # Model targets are bare addresses without a type header.
        ns["_weakref_target_refused"] = lambda target: 0
        load_functions(SOURCE.with_name("freestanding_gc_root_operations.py"), {"pcc_gc_take_slot"}, ns)
        load_functions(SOURCE, names, ns)
        self.ns = ns

    def load(self, base, offset=0):
        assert not self.poison_freed or not any(
            address <= base + offset < address + self.sizes.get(address, 56)
            for address in self.freed if address in self.refcounts
        ), (
            "read from freed weakref", base, offset,
        )
        if offset == 0 and base in self.refcounts:
            return self.refcounts[base]
        if offset == 16 and self.words.get(base + 8) == abi.PY_TYPE_WEAKREF:
            self.target_reads += 1
        return self.words.get(base + offset, 0)

    def atomic_rmw(self, op, base, offset, value, order):
        old = self.load(base, offset)
        self.store(base, offset, {"or": old | value, "and": old & value}[op])
        return old

    def graph_lock(self):
        self.lock_depth += 1
        self.lock_acquisitions += 1

    def graph_unlock(self):
        assert self.lock_depth > 0
        self.lock_depth -= 1

    def store(self, base, offset, value):
        self.words[base + offset] = value
        if offset == 0 and base in self.refcounts:
            self.refcounts[base] = value

    @property
    def head(self):
        return self.heads["py_weakref_head"]

    @head.setter
    def head(self, value):
        self.heads["py_weakref_head"] = value

    @property
    def late(self):
        return self.heads["py_weakref_late_head"]

    def window_addr(self, name):
        return {
            "pcc_weakref_late_windows": 0xE000,
            "pcc_weakref_layer_snapshot_active": 0xE008,
            "pcc_weakref_layer_snapshot_dirty": 0xE010,
            "pcc_gc_backend_selected": 0xE018,
            "pcc_gc_nonmoving_count_free": 0xE020,
            "pcc_weak_target_dir_disabled": 0xE028,
            "pcc_weak_reverse_cap": 0xE030,
            "pcc_weak_target_slots": 0xE038,
            "pcc_weak_target_cap": 0xE040,
            "pcc_weak_reverse_slots": 0xE058,
            "pcc_weak_reverse_count": 0xE060,
            "pcc_weak_reverse_used": 0xE068,
            "pcc_weak_target_count": 0xE070,
            "pcc_weak_target_used": 0xE078,
            # 0, as while more than one thread can count references.
            "pcc_gc_refcount_fast": 0xE080,
        }[name]

    @property
    def windows(self):
        return self.words.get(0xE000, 0)

    def global_store(self, name, value):
        assert name in self.heads
        self.heads[name] = value
        if name == "py_weakref_head":
            self.events.append(("link", value))

    def malloc(self, size):
        self.malloc_calls += 1
        if self.malloc_calls == self.fail_at:
            return 0
        address = self.next
        self.next += size + 16
        self.allocated.append(address)
        return address

    def stack_alloc(self, size):
        address = self.stack_next
        self.stack_next += size + 16
        self.stack_sizes.append(size)
        return address

    def free(self, address):
        assert address in self.allocated
        assert address not in self.freed
        self.raw_freed.append(address)
        self.freed.append(address)

    def allocate_object(self, size, tag, flags):
        address = self.next
        self.next += size + 16
        self.sizes[address] = size  # the poison window of a freed object
        self.managed_allocated.append(address)
        self.refcounts[address] = 1
        self.words[address + 8] = tag
        self.words[address + 12] = flags
        return address

    def free_object(self, address):
        assert address in self.managed_allocated
        assert address not in self.freed
        self.managed_freed.append(address)
        self.freed.append(address)

    def atomic_cas(self, base, offset, expected, value, success, failure):
        old = self.load(base, offset)
        if old == expected:
            self.refcounts[base] = value
        return old

    def incref(self, obj):
        if obj == 0 or obj == self.none or obj & 1:
            return
        self.refcounts[obj] = self.refcounts.get(obj, 1) + 1
        self.events.append(("retain", obj))

    def decref(self, obj):
        if obj == 0 or obj == self.none or obj & 1:
            return
        self.refcounts[obj] = self.refcounts.get(obj, 1) - 1
        self.events.append(("release", obj))
        assert self.refcounts[obj] >= 0
        if self.refcounts[obj] == 0:
            if obj in self.tuples:
                self.decref(self.tuples.pop(obj))
                self.free_object(obj)
            elif self.load(obj, 8) == abi.PY_TYPE_WEAKREF:
                self.ns["py_dealloc_weakref"](obj)

    def store_owned(self, owner, slot, value):
        self.incref(value)
        self.store(slot, 0, value)

    def tuple_new(self, length):
        assert length == 1
        address = self.allocate_object(32, abi.PY_TYPE_TUPLE, 0)
        self.tuple_allocated.append(address)
        self.tuples[address] = 0
        return address

    def tuple_set(self, args, index, value):
        assert index == 0
        self.incref(value)
        self.tuples[args] = value

    def call(self, callback, args, kwargs):
        # A callback is user code: never under the graph lock.
        assert self.lock_depth == 0
        wr = self.tuples[args]
        assert self.refcounts[wr] >= 2  # pending hold plus argument tuple
        assert wr not in self.freed
        self.calls.append(wr)
        self.callbacks.get(callback, lambda value: None)(wr)
        return self.none

    def track(self, wr):
        assert self.head != wr and self.load(wr, 32) == self.load(wr, 40) == 0
        self.tracked.append(wr)
        self.events.append(("track", wr))
        if not self.fail_tracking:
            self.store(wr, 12, self.load(wr, 12) | 2)

    def ref(self, target, callback=0, *, candidate=False, count=1, dying=False,
            late=False):
        """A weakref on the ordinary list, or on an open window's late list."""
        wr = self.allocate_object(56, abi.PY_TYPE_WEAKREF, 524288 if dying else 0)
        self.refcounts[wr] = count
        if target and not target & 1:
            # As py_weakref_new: a target with a weakref carries the bit.
            self.words[target + 12] = (
                self.words.get(target + 12, 0) | abi.PY_FLAG_WEAK_REFERENCED
            )
        self.store(wr, 16, target)
        self.store(wr, 24, callback)
        self.store(wr, 32, 0)
        self.store(wr, 48, -1)
        name = "py_weakref_late_head" if late else "py_weakref_head"
        head = self.heads[name]
        self.store(wr, 40, head)
        if head:
            self.store(head, 32, wr)
        self.heads[name] = wr
        if candidate:
            self.candidates.add(wr)
        return wr

    def batch(self):
        return self.ns["py_weakref_invalidate_gc0_candidates"]()


def test_all_candidate_targets_clear_before_callback_and_dead_weakref_is_silent():
    model = WeakBatch()
    targets = (0x2000, 0x3000)
    model.candidates.update(targets)
    dead = model.ref(targets[0], 0x8000, candidate=True)
    live_a = model.ref(targets[0], 0x8100)
    live_b = model.ref(targets[1], 0x8200)
    refs = (dead, live_a, live_b)
    def observe(wr):
        assert all(model.load(item, 16) == 0 for item in refs)
        # A cycle keeps the callback attributes even after losing its targets.
        assert [model.load(item, 24) for item in refs] == [0x8000, 0x8100, 0x8200]
    model.callbacks[0x8100] = model.callbacks[0x8200] = observe
    assert model.batch() == 2
    assert model.calls == [live_b, live_a]
    assert model.refcounts[dead] == model.refcounts[live_a] == model.refcounts[live_b] == 1
    assert not any(event == ("retain", dead) for event in model.events)
    assert model.batch() == 0 and model.calls == [live_b, live_a]


def test_counted_queue_holds_survive_callbacks_dropping_refs_and_mutating_chain():
    model = WeakBatch()
    target = 0x2000
    model.candidates.add(target)
    later = model.ref(target, 0x8000)
    first = model.ref(target, 0x8100)
    def drop_owners(wr):
        model.decref(later)
        model.decref(first)
        assert later not in model.freed and first not in model.freed
        model.head = 0
    model.callbacks[0x8100] = drop_owners
    assert model.batch() == 2
    assert model.calls == [first, later]
    assert model.refcounts[first] == model.refcounts[later] == 0
    assert first in model.freed and later in model.freed


@pytest.mark.parametrize('failure', [1, 2])
def test_queue_oom_rolls_back_every_hold_before_any_target_clear(failure):
    model = WeakBatch()
    target = 0x2000
    model.candidates.add(target)
    refs = [model.ref(target, 0x8000), model.ref(target, 0x8100)]
    model.fail_at = failure
    with pytest.raises(RuntimeError, match='abort'):
        model.batch()
    assert all(model.load(wr, 16) == target and model.refcounts[wr] == 1 for wr in refs)
    assert model.calls == []
    assert model.freed == model.allocated


def test_dead_and_callback_free_refs_clear_without_callback_holds():
    model = WeakBatch()
    target = 0x2000
    model.candidates.add(target)
    refs = [model.ref(target), model.ref(target, 0x8000, count=0),
            model.ref(target, 0x8100, dying=True)]
    plain, dead, dying = refs
    assert model.batch() == 0
    assert model.load(dead, 16) == model.load(dying, 16) == 0
    # CPython 3.15 keeps a callback-free ref's target through finalizers:
    # the early pass moves it to the open window's late list.
    assert model.load(plain, 16) == target
    assert model.late == plain and model.windows == 1
    assert model.ns["py_weakref_clear_gc0_candidates"]() == 1
    assert model.load(plain, 16) == 0 and model.late == 0 and model.windows == 0
    assert model.allocated == [] and model.calls == []


def test_gc0_batch_requires_stopped_world_before_touching_refs():
    model = WeakBatch()
    model.stopped = False
    with pytest.raises(RuntimeError, match='abort'):
        model.batch()
    assert model.allocated == []


def test_constructor_tracks_gc0_callback_owner_before_weak_chain_publication():
    model = WeakBatch()
    model.refcounts[0x8000] = 1
    result = model.ns['py_weakref_new'](0x2000, 0x8000)
    assert result != 0 and model.head == result and model.tracked == [result]
    assert model.events.index(('track', result)) < model.events.index(('link', result))
    assert model.load(result, 24) == 0x8000 and model.refcounts[0x8000] == 2


def test_constructor_tracking_failure_frees_private_ref_and_callback_hold():
    model = WeakBatch()
    previous = model.ref(0x3000)
    model.refcounts[0x8000] = 1
    model.fail_tracking = True
    assert model.ns['py_weakref_new'](0x2000, 0x8000) == 0
    failed = model.tracked[0]
    assert model.head == previous and failed in model.freed
    assert model.refcounts[0x8000] == 1
    assert model.errors == [(19, 'weak reference tracking failed')]
    assert ('link', failed) not in model.events


def test_terminal_target_clears_all_refs_before_callback_without_a_cycle():
    model = WeakBatch()
    model.stopped = False  # Immediate deallocation does not require a GC stop.
    target = 0x2000
    unrelated_target = 0x3000
    older = model.ref(target, 0x8000)
    silent = model.ref(target)
    unrelated = model.ref(unrelated_target, 0x8200)
    newer = model.ref(target, 0x8100)

    def observe(wr):
        assert all(model.ns["py_weakref_call"](ref) == model.none
                   for ref in (older, silent, newer))
        assert model.ns["py_weakref_callback"](older) == model.none
        assert model.ns["py_weakref_callback"](newer) == model.none
        assert model.load(unrelated, 24) == 0x8200
        assert model.load(unrelated, 16) == unrelated_target

    model.callbacks[0x8000] = model.callbacks[0x8100] = observe
    model.ns["py_weakref_invalidate"](target)
    assert model.calls == [newer, older]
    assert not model.candidates  # Immediate terminal death, not GC0's batch.
    refs = (older, silent, unrelated, newer)
    assert all(model.refcounts[ref] == 1 and ref not in model.freed for ref in refs)
    assert model.raw_freed == model.allocated[::-1]
    assert len(model.allocated) == len(model.tuple_allocated) == 2
    assert model.managed_allocated == [*refs, *model.tuple_allocated]
    assert model.managed_freed == model.tuple_allocated
    assert not model.tuples
    assert model.freed == [*model.tuple_allocated, *model.allocated[::-1]]
    events_before = list(model.events)
    freed_before = list(model.freed)
    model.ns["py_weakref_invalidate"](target)
    assert model.calls == [newer, older]
    assert model.events == events_before and model.freed == freed_before


def test_terminal_callback_can_drop_the_next_ref_and_replace_the_chain():
    model = WeakBatch()
    model.poison_freed = True
    target = 0x2000
    older = model.ref(target, 0x8000)
    newer = model.ref(target, 0x8100)
    replacement = []

    def drop_refs(wr):
        model.decref(older)
        model.decref(newer)
        assert older not in model.freed and newer not in model.freed
        replacement.append(model.ref(0x3000, 0x8200))
        # Reentrancy cannot deliver either callback again.
        model.ns["py_weakref_invalidate"](target)

    model.callbacks[0x8100] = drop_refs
    model.callbacks[0x8000] = lambda wr: model.events.append(("last callback", wr))
    model.ns["py_weakref_invalidate"](target)
    assert model.calls == [newer, older]
    # The queued pair owns its callable and weakref across every callback,
    # even when the first one drops both external weakref owners.
    last_call = model.events.index(("last callback", older))
    releases = [event[1] for event in model.events[last_call + 1:]
                if event[0] == "release" and event[1] in (0x8000, 0x8100)]
    assert releases == [0x8000, 0x8100]
    assert model.freed.index(older) < model.freed.index(newer)
    assert model.refcounts[older] == model.refcounts[newer] == 0
    assert older in model.freed and newer in model.freed
    assert model.head == replacement[0]
    assert model.load(replacement[0], 16) == 0x3000


@pytest.mark.parametrize("callback", (0, 0x8200))
def test_terminal_callback_can_free_the_next_unrelated_ref(callback):
    model = WeakBatch()
    model.poison_freed = True
    target = 0x2000
    older = model.ref(target, 0x8000)
    unrelated = model.ref(0x3000, callback)
    newer = model.ref(target, 0x8100)

    def drop_unrelated(wr):
        model.decref(unrelated)
        assert unrelated in model.freed

    model.callbacks[0x8100] = drop_unrelated
    model.ns["py_weakref_invalidate"](target)
    assert model.calls == [newer, older]
    assert model.load(newer, 40) == older
    assert model.refcounts[older] == model.refcounts[newer] == 1


@pytest.mark.parametrize("failure", (1, 2))
def test_terminal_queue_oom_preserves_targets_and_rolls_back_holds(failure):
    model = WeakBatch()
    target = 0x2000
    refs = [model.ref(target, 0x8000), model.ref(target, 0x8100)]
    model.fail_at = failure
    with pytest.raises(RuntimeError, match="abort"):
        model.ns["py_weakref_invalidate"](target)
    assert all(model.load(ref, 16) == target and model.refcounts[ref] == 1
               for ref in refs)
    assert [model.load(ref, 24) for ref in refs] == [0x8000, 0x8100]
    assert model.calls == [] and model.freed == model.allocated


def test_terminal_target_clears_silent_and_dying_refs_without_holding_them():
    model = WeakBatch()
    target = 0x2000
    refs = [model.ref(target), model.ref(target, 0x8000, count=0),
            model.ref(target, 0x8100, dying=True)]
    model.ns["py_weakref_invalidate"](target)
    assert all(model.load(ref, 16) == 0 for ref in refs)
    assert model.calls == [] and model.allocated == []


@pytest.mark.parametrize("target", (0, 1))
def test_terminal_null_and_tagged_targets_leave_the_chain_untouched(target):
    model = WeakBatch()
    ref = model.ref(0x2000, 0x8000)
    model.ns["py_weakref_invalidate"](target)
    assert model.load(ref, 16) == 0x2000
    assert model.calls == [] and model.allocated == []


def test_gc0_silent_clear_never_queues_or_retains_callback_owners():
    """The late clear settles only the late list, silently, with no holds."""
    model = WeakBatch()
    target = 0x2000
    model.candidates.add(target)
    model.words[0xE000] = 1  # One open weak window.
    refs = [model.ref(target, 0x8000, late=True), model.ref(target, late=True),
            model.ref(target, 0x8100, candidate=True, late=True),
            model.ref(target, 0x8200, count=0, late=True),
            model.ref(target, 0x8300, dying=True, late=True)]
    untouched = [model.ref(0x3000, 0x8400, late=True), model.ref(0, late=True),
                 model.ref(1, late=True)]
    ordinary = model.ref(target, 0x8500)
    counts_before = dict(model.refcounts)
    next_before = model.next
    stack_before = len(model.stack_sizes)
    # A callback queue allocation would fail. This phase must not attempt one.
    model.fail_at = 1
    assert model.ns["py_weakref_clear_gc0_candidates"]() == len(refs)
    assert [model.load(wr, 16) for wr in refs] == [0] * len(refs)
    assert [model.load(wr, 16) for wr in untouched] == [0x3000, 0, 1]
    # A ref on the ordinary list is not this pass's: the early pass decided it.
    assert model.load(ordinary, 16) == target
    assert model.late == 0 and model.windows == 0
    chain, wr = [], model.head
    while wr:
        chain.append(wr)
        wr = model.load(wr, 40)
    assert sorted(chain) == sorted(refs + untouched + [ordinary])
    assert model.refcounts == counts_before
    assert model.calls == model.allocated == model.freed == []
    assert not any(event[0] in ("retain", "release", "track") for event in model.events)
    assert model.malloc_calls == 0
    assert model.next == next_before
    assert model.stack_sizes[stack_before:] == [8]
    assert model.ns["py_weakref_clear_gc0_candidates"]() == 0


def test_gc0_silent_clear_requires_stopped_world_before_any_mutation():
    model = WeakBatch()
    model.stopped = False
    model.candidates.add(0x2000)
    model.ref(0x2000, 0x8000)
    before = dict(model.words)
    with pytest.raises(RuntimeError, match="abort"):
        model.ns["py_weakref_clear_gc0_candidates"]()
    assert model.words == before
    assert model.calls == model.events == model.allocated == []


def test_target_directory_oom_retires_only_raw_records_and_keeps_legacy_links():
    """Execute the production failure path with an already indexed weakref."""
    model = WeakBatch()
    model.words[0xE020] = 1
    model.words[0xE028] = 0  # the directory is active until the failure
    target = model.allocate_object(64, abi.PY_TYPE_LIST, 0)
    old = model.ref(target)
    old_entry = model.malloc(32)
    targets = model.malloc(16)
    reverse = model.malloc(16)
    model.store(old_entry, 0, old)
    model.store(old_entry, 8, target)
    model.store(targets, 0, target)
    model.store(targets, 8, old_entry)
    model.store(reverse, 0, old)
    model.store(reverse, 8, old_entry)
    addresses = {
        "pcc_weak_target_dir_disabled": 0xE028,
        "pcc_weak_reverse_cap": 0xE030,
        "pcc_weak_target_slots": 0xE038,
        "pcc_weak_target_cap": 0xE040,
    }
    model.words[0xE030] = 1
    model.heads["pcc_weak_target_slots"] = targets
    model.heads["pcc_weak_reverse_slots"] = reverse
    model.ns["global_addr"] = (
        lambda name: addresses[name] if name in addresses else model.window_addr(name)
    )
    model.ns["pcc_gc_index_py_find"] = lambda _, cap, key, tagged: old_entry if key == target else 0
    locks = []
    model.ns["pcc_py_gc_minor_graph_lock"] = lambda: locks.append("locked")
    model.ns["pcc_py_gc_minor_graph_unlock"] = lambda: locks.pop()
    model.fail_at = model.malloc_calls + 1

    new = model.ns["py_weakref_new"](target, 0x8000)

    assert model.words[0xE028] == 1
    assert set(model.raw_freed) == {old_entry, targets, reverse}
    assert model.heads["pcc_weak_target_slots"] == model.heads["pcc_weak_reverse_slots"] == 0
    assert model.head == new and model.load(new, 40) == old and model.load(old, 32) == new
    assert model.load(new, 16) == model.load(old, 16) == target
    assert not locks
    model.decref(new)
    assert model.head == old and model.load(old, 32) == 0
    assert model.managed_freed == [new]


class ModelIndex:
    """pcc_gc_index_py_* over model memory: row i of a table is at base + 16*i.

    Rows hold the key and the value words the production code reads and
    rewrites in place (``_target_directory_set_head_locked``). A duplicate
    insert returns 0 without replacing, as the runtime table does.
    """

    def __init__(self, model, cells):
        self.model = model
        self.cells = cells  # slots-cell address -> heads name of its table
        self.keys = {}  # table base -> keys by row, None once removed

    def _base(self, cell):
        return self.model.heads[self.cells[cell]]

    def _row(self, base, key):
        keys = self.keys.setdefault(base, [])
        return keys.index(key) if key in keys else -1

    def find(self, cell, cap_cell, key, reject_tagged):
        base = self._base(cell)
        row = self._row(base, key)
        return 0 if row < 0 else self.model.words.get(base + 16 * row + 8, 0)

    def find_slot(self, base, cap, key):
        return self._row(base, key)

    def insert(self, cell, cap_cell, count_cell, used_cell, key, value, *flags):
        base = self._base(cell)
        if self._row(base, key) >= 0:
            return 0
        keys = self.keys.setdefault(base, [])
        keys.append(key)
        self.model.words[base + 16 * (len(keys) - 1)] = key
        self.model.words[base + 16 * (len(keys) - 1) + 8] = value
        return 1

    def remove(self, cell, cap_cell, count_cell, used_cell, key, reject_tagged):
        base = self._base(cell)
        row = self._row(base, key)
        if row < 0:
            return 0
        self.keys[base][row] = None
        self.model.words[base + 16 * row] = 0
        return self.model.words.pop(base + 16 * row + 8, 0)

    def live(self, name):
        base = self.model.heads[name]
        return {
            key: self.model.words[base + 16 * row + 8]
            for row, key in enumerate(self.keys.get(base, [])) if key is not None
        }


def directory_model():
    """A WeakBatch whose target directory is active over model memory."""
    model = WeakBatch()
    model.stopped = False
    model.words[0xE028] = 0
    for name in ("pcc_weak_target", "pcc_weak_reverse"):
        model.heads[name + "_slots"] = model.malloc(16 * 64)
        # Retirement scans the real slots and capacity, bypassing ModelIndex.
        model.words[model.window_addr(name + "_cap")] = 64
    index = ModelIndex(model, {0xE038: "pcc_weak_target_slots",
                               0xE058: "pcc_weak_reverse_slots"})
    model.ns.update(
        pcc_gc_index_py_find=index.find,
        pcc_gc_index_py_find_slot=index.find_slot,
        pcc_gc_index_py_insert=index.insert,
        pcc_gc_index_py_remove=index.remove,
    )
    model.index = index
    model.tables = set(model.allocated)
    return model


def target_object(model):
    return model.allocate_object(64, abi.PY_TYPE_LIST, 0)


def chain(model, target):
    """The directory records of ``target``, head first, as their refs."""
    refs = []
    entry = model.index.live("pcc_weak_target_slots").get(target, 0)
    while entry:
        refs.append(model.words[entry])
        entry = model.words.get(entry + 24, 0)
    return refs


def assert_directory_exact(model):
    """Every indexed ref is on the ordinary list with a target, and back."""
    main = []
    wr = model.head
    while wr:
        if model.words.get(wr + 16, 0):
            main.append(wr)
        wr = model.words.get(wr + 40, 0)
    reverse = model.index.live("pcc_weak_reverse_slots")
    assert sorted(reverse) == sorted(main)
    for wr, entry in reverse.items():
        assert model.words[entry] == wr
        assert wr in chain(model, model.words[entry + 8])
    entries = set(reverse.values())
    raw = set(model.allocated) - set(model.raw_freed) - model.tables
    assert raw == entries  # no directory record leaks or is freed twice


def test_constructor_indexes_the_ref_and_sets_the_target_bit():
    """#16: the bit and the record exist before the ref can be observed."""
    model = directory_model()
    target = target_object(model)
    first = model.ns["py_weakref_new"](target, 0)
    second = model.ns["py_weakref_new"](target, 0x8000)
    assert model.words[target + 12] & abi.PY_FLAG_WEAK_REFERENCED
    assert chain(model, target) == [first, second]  # the shared ref without a callback leads
    assert model.ns["py_weakref_new"](target, 0) == first
    assert model.lock_depth == 0
    assert_directory_exact(model)


def test_directory_invalidation_visits_only_the_dying_targets_refs():
    """#16: a death clears its own refs without walking unrelated ones."""
    model = directory_model()
    target = target_object(model)
    unrelated = [target_object(model) for _ in range(40)]
    older = model.ns["py_weakref_new"](target, 0x8000)
    others = [model.ns["py_weakref_new"](obj, 0x8200) for obj in unrelated]
    silent = model.ns["py_weakref_new"](target, 0)
    newer = model.ns["py_weakref_new"](target, 0x8100)

    def observe(wr):
        assert all(model.ns["py_weakref_call"](ref) == model.none
                   for ref in (older, silent, newer))
        assert model.ns["py_weakref_callback"](older) == model.none
        assert model.ns["py_weakref_callback"](newer) == model.none
        assert all(model.load(ref, 16) == obj for ref, obj in zip(others, unrelated))

    model.callbacks[0x8000] = model.callbacks[0x8100] = observe
    model.target_reads = 0
    model.ns["py_weakref_invalidate"](target)
    assert model.calls == [newer, older]
    assert model.refcounts[0x8000] == model.refcounts[0x8100] == 1
    # One read per own ref to hold callbacks and one to clear, plus the
    # callbacks' own checks; none of the 40 unrelated refs is examined
    # outside them.
    assert model.target_reads == 2 * 3 + 2 * (3 + 40)
    assert chain(model, target) == []
    assert all(chain(model, obj) == [ref] for ref, obj in zip(others, unrelated))
    assert_directory_exact(model)
    calls = list(model.calls)
    model.ns["py_weakref_invalidate"](target)
    assert model.calls == calls


def test_unmarked_death_skips_the_lists_and_the_graph_lock():
    """#16: an object never weakly referenced has nothing to clear."""
    model = directory_model()
    marked = target_object(model)
    plain = target_object(model)
    ref = model.ns["py_weakref_new"](marked, 0x8000)
    model.target_reads = 0
    acquisitions = model.lock_acquisitions
    model.ns["py_weakref_invalidate"](plain)
    assert (model.target_reads, model.lock_acquisitions) == (0, acquisitions)
    assert model.load(ref, 16) == marked and model.calls == []


def test_directory_stays_exact_through_callback_reentry_and_ref_deaths():
    model = directory_model()
    model.poison_freed = True
    target = target_object(model)
    other = target_object(model)
    older = model.ns["py_weakref_new"](target, 0x8000)
    newer = model.ns["py_weakref_new"](target, 0x8100)
    created = []

    def reenter(wr):
        model.decref(older)
        created.append(model.ns["py_weakref_new"](other, 0x8200))
        model.ns["py_weakref_invalidate"](target)  # delivers nothing twice

    model.callbacks[0x8100] = reenter
    model.ns["py_weakref_invalidate"](target)
    assert model.calls == [newer, older]
    model.decref(newer)
    assert older in model.freed and newer in model.freed
    assert chain(model, other) == created
    assert_directory_exact(model)
    model.ns["py_weakref_invalidate"](other)
    assert model.calls == [newer, older, created[0]]
    assert_directory_exact(model)


def test_batch_and_late_clear_leave_only_records_a_later_death_retires():
    """A callback ref cleared by the early pass keeps a stale record."""
    model = directory_model()
    model.stopped = True
    target = target_object(model)
    callback_ref = model.ns["py_weakref_new"](target, 0x8000)
    silent = model.ns["py_weakref_new"](target, 0)
    model.candidates.add(target)
    assert model.batch() == 1
    assert model.load(callback_ref, 16) == 0
    assert model.late == silent and chain(model, target) == [callback_ref]
    assert model.ns["py_weakref_clear_gc0_candidates"]() == 1
    assert model.load(silent, 16) == 0 and model.late == 0
    model.stopped = False
    model.ns["py_weakref_invalidate"](target)
    assert chain(model, target) == []
    assert model.index.live("pcc_weak_reverse_slots") == {}
    assert_directory_exact(model)


@pytest.mark.parametrize("directory", [False, True])
@pytest.mark.parametrize("during", [False, True])
def test_finalizer_refs_precede_older_callbacks_across_the_weak_window(directory, during):
    """The live target is unrelated to the cycle whose finalizer creates refs."""
    model = directory_model() if directory else WeakBatch()
    target = target_object(model)
    proxy = target_object(model)
    shown = []
    model.ns["py_list_append"] = lambda out, ref: shown.append(ref)
    model.ns["py_weakref_is_proxy"] = lambda owner: int(owner == proxy)
    new = model.ns["py_weakref_new"]
    old = new(target, 0x8000)
    plain = new(target, 0)
    model.stopped = True
    assert model.batch() == 0
    model.stopped = False
    first = new(target, 0x8100)
    proxy_ref = model.ns["_weakref_create"](target, 0, proxy)
    second = new(target, 0x8200)

    def check_visible():
        counts = dict(model.refcounts)
        shown.clear()
        assert model.ns["py_weakref_refs_of"](target, 0xA000) == 5
        assert shown == [plain, proxy, second, first, old]
        assert model.refcounts == counts

    check_visible()
    if during:
        model.ns["py_weakref_invalidate"](target)
    model.stopped = True
    assert model.ns["py_weakref_clear_gc0_candidates"]() == 0
    assert model.late == model.windows == model.lock_depth == 0
    model.stopped = False
    if not during:
        check_visible()
        if directory:
            assert_directory_exact(model)
            assert chain(model, target) == [plain, proxy_ref, second, first, old]
        model.ns["py_weakref_invalidate"](target)
    assert model.calls == [second, first, old]
    assert all(model.load(ref, 16) == 0 for ref in (plain, proxy_ref, second, first, old))
    if directory:
        assert_directory_exact(model)


@pytest.mark.parametrize("directory", [False, True])
def test_callback_free_subclasses_keep_their_order_through_resurrection(directory):
    model = directory_model() if directory else WeakBatch()
    load_functions(SOURCE, {"py_weakref_queue_gc0_batch"}, model.ns)
    target = target_object(model)
    shown = []
    model.ns["py_list_append"] = lambda out, ref: shown.append(ref)
    model.ns["py_weakref_is_proxy"] = lambda owner: 0

    def subclass_ref():
        owner = target_object(model)
        model.ns["_weakref_create"](target, 0, owner)
        return owner

    old = subclass_ref()
    recent = subclass_ref()
    nodes = model.stack_alloc(8)
    node = model.stack_alloc(8)
    model.store(nodes, 0, node)
    model.store(node, 0, target)
    model.stopped = True
    model.candidates.add(target)
    assert model.ns["py_weakref_queue_gc0_batch"](model.stack_alloc(16), nodes, 1) == 0
    model.stopped = False
    assert model.ns["py_weakref_refs_of"](target, 0xA000) == 2
    assert shown == [recent, old]
    late = subclass_ref()
    model.candidates.clear()
    model.stopped = True
    assert model.ns["py_weakref_clear_gc0_candidates"]() == 0
    model.stopped = False
    shown.clear()
    assert model.ns["py_weakref_refs_of"](target, 0xA000) == 3
    assert shown == [late, recent, old]
    assert model.calls == []
    if directory:
        assert_directory_exact(model)


def test_directory_retirement_during_late_restore_keeps_the_whole_chain_ordered():
    model = directory_model()
    target = target_object(model)
    new = model.ns["py_weakref_new"]
    old = new(target, 0x8000)
    model.stopped = True
    assert model.batch() == 0
    model.stopped = False
    first = new(target, 0x8100)
    second = new(target, 0x8200)
    model.stopped = True
    model.fail_at = model.malloc_calls + 2
    assert model.ns["py_weakref_clear_gc0_candidates"]() == 0
    assert model.ns["_target_directory_available"]() == 0
    assert sorted(model.allocated) == sorted(model.raw_freed)
    assert model.load(old, 32) == first and model.load(first, 32) == second
    model.stopped = False
    model.ns["py_weakref_invalidate"](target)
    assert model.calls == [second, first, old]


def _batch_scenario(model):
    """Three batch targets, a batch member without refs, 30 unrelated refs."""
    new = model.ns["py_weakref_new"]
    targets = [target_object(model) for _ in range(3)]
    unrelated = [target_object(model) for _ in range(30)]
    plain = target_object(model)
    refs = {
        "callback0": new(targets[0], 0x8000),
        "silent0": new(targets[0], 0),
        "callback1": new(targets[1], 0x8100),
        "in_batch": new(targets[1], 0x8200),
        "silent2": new(targets[2], 0),
    }
    others = [new(obj, 0x8300) for obj in unrelated]
    model.candidates.update(targets + [plain, refs["in_batch"]])
    nodes = model.stack_alloc(8 * 5)
    for index, obj in enumerate(targets + [plain]):
        node = model.stack_alloc(16)
        model.store(node, 0, obj)
        model.store(nodes, 8 * index, node)
    model.store(nodes, 8 * 4, 0)  # a detached batch slot
    return targets, refs, others, nodes


def _late_refs(model):
    refs, wr = set(), model.late
    while wr:
        refs.add(wr)
        wr = model.words.get(wr + 40, 0)
    return refs


def _run_early_pass(batch):
    model = directory_model() if batch != "disabled" else WeakBatch()
    if batch == "disabled":
        model.words[0xE028] = 0  # index the scenario's refs, then retire it
        model.heads["pcc_weak_target_slots"] = model.malloc(16 * 64)
        model.heads["pcc_weak_reverse_slots"] = model.malloc(16 * 64)
        index = ModelIndex(model, {0xE038: "pcc_weak_target_slots",
                                   0xE058: "pcc_weak_reverse_slots"})
        model.ns.update(pcc_gc_index_py_find=index.find,
                        pcc_gc_index_py_find_slot=index.find_slot,
                        pcc_gc_index_py_insert=index.insert,
                        pcc_gc_index_py_remove=index.remove)
    load_functions(SOURCE, {"py_weakref_queue_gc0_batch"}, model.ns)
    targets, refs, others, nodes = _batch_scenario(model)
    if batch == "disabled":
        model.words[0xE028] = 1
    model.stopped = True
    pending = model.stack_alloc(16)
    model.store(pending, 0, 0)
    model.store(pending, 8, 0)
    model.target_reads = 0
    if batch == "list":
        queued = model.ns["py_weakref_queue_gc0_candidates"](pending)
    else:
        queued = model.ns["py_weakref_queue_gc0_batch"](pending, nodes, 5)
    reads = model.target_reads
    model.ns["py_weakref_run_queued_callbacks"](pending, 1)
    cleared = {name for name, wr in refs.items() if model.load(wr, 16) == 0}
    late = {name for name, wr in refs.items() if wr in _late_refs(model)}
    assert all(model.load(ref, 16) != 0 for ref in others)
    return model, refs, queued, reads, cleared, late


def test_batch_early_pass_treats_each_ref_as_the_full_list_pass():
    """CPython handle_weakrefs: each unreachable object's own weaklist.

    The batch pass reaches the refs of marked batch members through the
    directory and gives each the full-list pass's treatment: callback refs
    of live owners are held and cleared, a ref inside the batch is cleared
    without a callback, callback-free refs move to the late list.
    """
    full = _run_early_pass("list")
    batch = _run_early_pass("batch")
    for model, refs, queued, reads, cleared, late in (full, batch):
        assert queued == 2
        assert cleared == {"callback0", "callback1", "in_batch"}
        assert late == {"silent0", "silent2"}
        assert set(model.calls) == {refs["callback0"], refs["callback1"]}
        assert model.windows == 1  # the late clear closes it
    # Full list: global newest-first order; batch: per object, batch order.
    assert full[0].calls == [full[1]["callback1"], full[1]["callback0"]]
    assert batch[0].calls == [batch[1]["callback0"], batch[1]["callback1"]]
    # The batch pass reads its five refs' targets in each of its two passes
    # and never one of the 30 unrelated refs; the list pass reads them all.
    assert batch[3] <= 2 * 5 < 35 <= full[3]
    # As after the full-list pass, the cleared callback refs keep stale
    # records until their targets die; the late clear and the deaths leave
    # the directory exact.
    model, refs = batch[0], batch[1]
    records = model.index.live("pcc_weak_reverse_slots")
    stale = {wr for wr in records if model.load(wr, 16) == 0}
    assert stale == {refs["callback0"], refs["callback1"], refs["in_batch"]}
    dying = {model.words[records[wr] + 8] for wr in stale}
    model.ns["py_weakref_clear_gc0_candidates"]()
    model.stopped = False
    for target in dying:
        model.ns["py_weakref_invalidate"](target)
    assert_directory_exact(model)


def test_batch_early_pass_without_the_directory_is_the_full_list_pass():
    full = _run_early_pass("list")
    retired = _run_early_pass("disabled")
    assert retired[2:3] + retired[4:] == full[2:3] + full[4:]
    assert retired[3] >= 35


def test_raw_clear_silent_pass_keeps_late_window_until_final_cut():
    model=WeakBatch()
    first,other=0x2000,0x3000
    model.candidates.add(first)
    model.words[0xE000]=1
    a=model.ref(first,0x8000,late=True)
    b=model.ref(other,0x8100,late=True)
    head=model.late
    before=(model.next,dict(model.refcounts),model.malloc_calls)
    assert model.ns["py_weakref_clear_gc0_candidates_open"]()==1
    assert model.late==head and model.windows==1
    assert model.load(a,16)==0 and model.load(b,16)==other
    assert (model.next,dict(model.refcounts),model.malloc_calls)==before
    # A ref created by an unlocked extension clear belongs to the same late
    # window; a later rearm decides it against the fresh graph.
    c=model.ref(other,0x8200,late=True)
    model.candidates.add(other)
    assert model.ns["py_weakref_clear_gc0_candidates_open"]()==2
    assert model.windows==1 and model.load(b,16)==model.load(c,16)==0
    assert model.calls==[]
    assert model.ns["py_weakref_clear_gc0_candidates"]()==0
    assert model.late==0 and model.windows==0
