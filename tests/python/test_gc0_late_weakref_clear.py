"""GC0 silently clears finalizer-created weakrefs before clearing any fields.

Reference: CPython v3.15.3 Python/gc.c clear_weakrefs and the second weakref
clear after handle_resurrected_objects, before delete_garbage (PEP 442).
Production collector, recompute, subset, finalizer and weakref bodies run via
runtime_body_model. Graph slot operations and allocation/deallocation are
primitives here; this model does not replace native lifecycle comparisons.
"""
from __future__ import annotations

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import (
    gc_state_initial_values,
    load_functions,
)
from tests.python.test_gc0_weakref_batch import SOURCE, WeakBatch


COLLECTOR = SOURCE.with_name("freestanding_gc_backend0_collector.py")
REACHABLE = 1
SUBSET = 4
FINALIZED_ZERO = 8
WEAK_CANDIDATE = 16


class LateWeakrefCollection(WeakBatch):
    def __init__(self):
        super().__init__()
        self.stopped = False
        self.table_depth = 0
        self.global_slots = {}
        self.initial_globals = gc_state_initial_values()
        self.index = {}
        self.nodes = {}
        self.edges = {}
        self.empty_nodes = set()
        self.finalizers = {}
        self.cleared = []
        self.disposed = []
        self.late_dead = []
        self.recomputes = 0
        self.silent_passes = []
        self.global_store("pcc_gc_backend_selected", 0)
        # The graph supplies ordinary tracked nodes, not flag-mode discovery.
        self.global_store("pcc_gc_tracking_flag_mode", 0)
        # Inherit WeakBatch's list-only registry in this model's globals.
        self.global_store("pcc_weak_target_dir_disabled", 1)
        self.ns.update(
            i64=int,
            global_addr=self.global_addr,
            global_load_ptr=self.global_load,
            global_store_ptr=self.global_store,
            atomic_load_i32=lambda base, offset, order: self.load(base, offset),
            abi_constant=lambda name: getattr(
                abi, "PY_TYPE_" + name.removeprefix("object.type.").upper()
            ),
            pcc_stop_the_world=self.stop,
            pcc_thread_owns_stopped_world=lambda: int(self.stopped),
            pcc_resume_world=self.resume,
            pcc_thread_safepoint=lambda: pytest.fail("unexpected STW retry"),
            pcc_platform_monotonic_us=lambda: 1,
            pcc_gc_record_collection_stw_pause=lambda start, end: None,
            pcc_gc_reclaim_retired_index_tables=lambda: 0,
            pcc_gc_default_table_lock=self.lock_table,
            pcc_gc_default_table_unlock=self.unlock_table,
            _tracked_table_owned_by_current=lambda: int(self.table_depth > 0),
            pcc_gc_tracked_count_flush=lambda: None,
            pcc_gc_tracked_materialize=lambda: 0,
            py_user_del_pending=lambda obj: int(obj in self.finalizers and not self.load(obj, 12) & 4),
            pcc_capi_cext_finalize_pending=lambda obj: 0,
            pcc_gc_backend0_cext_edge_mode=lambda enabled: 0,  # no extension values in this model
            pcc_thread_world_release_held=self.release_for_user_code,
            pcc_thread_world_reacquire_held=self.reacquire_after_user_code,
            pcc_gc_tracked_dematerialize=lambda owned: None,
            py_gc_index_find=lambda obj: self.index.get(obj, 0),
            py_gc_index_remove=lambda obj: self.index.pop(obj),
            pcc_gc_default_unlink_tracked_node=self.unlink_node,
            pcc_gc_backend0_visit_subtract=self.subtract,
            pcc_gc_backend0_mark_reachable=self.mark,
            pcc_gc_backend0_clear_referents=self.clear_referents,
            pcc_gc_visit_native_root_frames=lambda kind, flags: 0,
            pcc_capi_is_cext_type_tag=lambda tag: 0,
            py_user_del_dispatch=self.finalize,
            pcc_gc_note_object_freeing=lambda obj: None,
            _dealloc_unreachable=self.disposed.append,
        )
        load_functions(COLLECTOR.with_name("freestanding_gc_sweep_slots.py"), {
            "pcc_gc_backend0_direct_dispose_tag",
        }, self.ns, local_helpers=False)
        load_functions(COLLECTOR.with_name("freestanding_gc_tracking.py"), {
            "pcc_gc_default_table_release_held", "pcc_gc_default_table_reacquire_held",
        }, self.ns, local_helpers=False)
        load_functions(SOURCE, {"py_weakref_queue_gc0_batch", "py_weakref_run_queued_callbacks"}, self.ns)
        load_functions(
            COLLECTOR,
            {"_collect", "_recompute_reachability", "_recheck_batch",
             "pcc_gc_backend0_is_weak_candidate"},
            self.ns,
        )
        actual_recompute = self.ns["_recompute_reachability"]
        actual_recheck = self.ns["_recheck_batch"]
        actual_clear = self.ns["py_weakref_clear_gc0_candidates"]

        def recompute():
            self.recomputes += 1
            self.events.append(("recompute", self.recomputes))
            actual_recompute()

        def recheck(unreachable, count):
            self.recomputes += 1
            self.events.append(("recompute", self.recomputes))
            actual_recheck(unreachable, count)

        def silent_clear():
            assert self.stopped
            candidates = {
                obj for obj in self.index
                if self.ns["pcc_gc_backend0_is_weak_candidate"](obj)
            }
            def effects():
                # Returning a late ref to the ordinary list relinks it; that
                # list link is the only state this pass may write.
                return (self.next, self.malloc_calls, len(self.calls),
                        [event for event in self.events if event[0] != "link"])
            before = effects()
            result = actual_clear()
            assert effects() == before
            self.silent_passes.append((self.recomputes, candidates, result))
            self.events.append(("silent_clear", self.recomputes))
            return result

        self.ns["_recompute_reachability"] = recompute
        self.ns["_recheck_batch"] = recheck
        self.ns["py_weakref_clear_gc0_candidates"] = silent_clear

    def load(self, base, offset=0):
        assert base not in getattr(self, "empty_nodes", ()) or offset == 0, (
            "dereferenced an invalidated snapshot node", base, offset,
        )
        return super().load(base, offset)

    def global_addr(self, name):
        if name not in self.global_slots:
            self.global_slots[name] = self.stack_alloc(8)
            self.store(self.global_slots[name], 0, self.initial_globals.get(name, 0))
        return self.global_slots[name]

    def global_load(self, name):
        if name == "py_None":
            return self.none
        if name in self.heads:
            return self.heads[name]
        return self.load(self.global_addr(name))

    def global_store(self, name, value):
        if name in self.heads:
            super().global_store(name, value)
        else:
            self.store(self.global_addr(name), 0, value)

    def stop(self):
        assert not self.stopped
        self.stopped = True
        return 0

    def lock_table(self):
        assert self.stopped
        self.table_depth += 1
        self.global_store("pcc_gc_table_lock_depth", self.table_depth)

    def unlock_table(self):
        assert self.stopped and self.table_depth > 0
        self.table_depth -= 1
        self.global_store("pcc_gc_table_lock_depth", self.table_depth)

    def release_for_user_code(self):
        assert self.table_depth == 0
        if not self.stopped:
            return 0
        self.stopped = False
        return 1

    def reacquire_after_user_code(self, depth):
        if depth == 0:
            assert not self.stopped
            return
        assert depth == 1
        self.stop()

    def resume(self):
        assert self.stopped
        assert self.global_load("py_gc_collecting") == 0
        assert self.table_depth == 0
        self.stopped = False
        return 0

    def add_node(self, obj, edges):
        assert obj not in self.index
        # Production tracking obtains a 40-byte heap node from its pool or
        # malloc, and the collector frees it after unlinking the dead object.
        node = self.malloc(40)
        self.index[obj] = self.nodes[obj] = node
        self.edges[obj] = list(edges)
        self.store(node, 0, obj)
        previous = 0
        cursor = self.global_load("py_gc_head")
        while cursor:
            previous = cursor
            cursor = self.load(cursor, 32)
        self.store(node, 24, previous)
        if previous:
            self.store(previous, 32, node)
        else:
            self.global_store("py_gc_head", node)
        self.global_store("py_gc_tracked_count", len(self.index))
        return node

    def target(self, *, finalizable=False, rooted=False):
        tag = abi.PY_TYPE_INSTANCE if finalizable else abi.PY_TYPE_LIST
        obj = self.allocate_object(48, tag, 2)
        self.refcounts[obj] = 2 if rooted else 1
        self.add_node(obj, [obj])
        return obj

    def track(self, wr):
        super().track(wr)
        if not self.fail_tracking:
            # The callback is not a tracked target in this graph. The weak
            # target slot never contributes a strong edge to reachability.
            self.add_node(wr, [])

    def in_scope(self, node):
        return not self.global_load("pcc_gc_backend0_subset_active") or (
            self.load(node, 16) & SUBSET
        )

    def subtract(self, obj):
        for child in self.edges[obj]:
            node = self.index.get(child, 0)
            if node and self.in_scope(node):
                self.store(node, 8, self.load(node, 8) - 1)

    def mark(self, obj):
        node = self.index.get(obj, 0)
        if not node or not self.in_scope(node) or self.load(node, 16) & REACHABLE:
            return
        self.store(node, 16, self.load(node, 16) | REACHABLE)
        for child in self.edges[obj]:
            self.mark(child)

    def call(self, callback, args, kwargs):
        assert not self.stopped and self.table_depth == 0
        return super().call(callback, args, kwargs)

    def finalize(self, obj):
        if obj in self.finalizers and not self.load(obj, 12) & 4:
            assert not self.stopped and self.table_depth == 0
            self.store(obj, 12, self.load(obj, 12) | 4)
            self.events.append(("finalizer", obj))
            self.finalizers[obj]()

    def unlink_node(self, node):
        previous, following = self.load(node, 24), self.load(node, 32)
        if previous:
            self.store(previous, 32, following)
        else:
            self.global_store("py_gc_head", following)
        if following:
            self.store(following, 24, previous)

    def remove_target_during_finalizer(self, obj):
        node = self.index.pop(obj)
        self.unlink_node(node)
        self.store(node, 0, 0)
        self.empty_nodes.add(node)
        # Untracking removes the node, not the actual collector hold.
        # The original self-edge is removed here; its one reference ends
        # while the collector still owns the separate acquired hold.
        assert self.edges[obj] == [obj] and self.refcounts[obj] == 2
        self.refcounts[obj] -= 1
        self.edges[obj] = []

    def clear_referents(self, obj):
        assert self.stopped
        assert all(self.load(wr, 16) == 0 for wr in self.late_dead), (
            "a late weakref survived until field clearing", obj,
        )
        assert self.load(self.nodes[obj], 16) & (FINALIZED_ZERO | WEAK_CANDIDATE) == 0
        self.events.append(("clear", obj))
        self.cleared.append(obj)
        for child in self.edges[obj]:
            self.refcounts[child] -= 1
            assert self.refcounts[child] >= 0
        self.edges[obj] = []

    def late_ref(self, target):
        callback = 0x8000
        self.callbacks[callback] = lambda wr: pytest.fail("late weakref callback ran")
        wr = self.ns["py_weakref_new"](target, callback)
        # Created inside the collection's weak window: its late clear decides.
        assert wr and self.late == wr
        return wr

    def collect(self, scope, candidates):
        if scope == "full":
            result = self.ns["_collect"](0, 0)
        else:
            pairs = self.stack_alloc(len(candidates) * 16)
            for index, obj in enumerate(candidates):
                self.store(pairs, index * 16, self.index[obj])
                self.store(pairs, index * 16 + 8, obj)
            result = self.ns["_collect"](pairs, len(candidates))
        assert not self.stopped
        assert self.global_load("py_gc_collecting") == 0
        assert self.global_load("pcc_gc_backend0_subset_active") == 0
        assert self.global_load("pcc_gc_backend0_subset_pairs") == 0
        for node in self.index.values():
            assert self.load(node, 16) & (SUBSET | FINALIZED_ZERO | WEAK_CANDIDATE) == 0
        return result


@pytest.mark.parametrize("scope", ("full", "subset"))
@pytest.mark.parametrize("creator", ("finalizer", "weak_callback"))
def test_late_links_clear_as_one_silent_cut_before_any_field_clear(scope, creator):
    model = LateWeakrefCollection()
    first = model.target(finalizable=creator == "finalizer")
    second = model.target()
    resurrected = model.target()
    outside = model.target(rooted=scope == "full")
    original = [first, second, resurrected]
    early = [model.ref(first, 0x8100), model.ref(second, 0x8200)]
    preserved = []
    new_targets = []

    def create_late_refs():
        assert all(model.load(wr, 16) == 0 for wr in early)
        assert model.cleared == [] and model.recomputes == 1
        model.refcounts[resurrected] += 1
        new = model.target()  # Unreachable, but absent from the disposal snapshot.
        new_targets.append(new)
        model.late_dead.extend(model.late_ref(obj) for obj in (first, second))
        preserved.extend((model.late_ref(obj), obj)
                         for obj in (resurrected, outside, new))

    def early_callback(wr):
        assert all(model.load(ref, 16) == 0 for ref in early)
        assert model.cleared == []
        model.events.append(("early", wr))
        if creator == "weak_callback" and wr == early[0]:
            create_late_refs()

    model.callbacks[0x8100] = model.callbacks[0x8200] = early_callback
    if creator == "finalizer":
        model.finalizers[first] = create_late_refs

    assert model.collect(scope, original) == 2
    assert model.calls == list(reversed(early))
    assert model.recomputes == 2
    # The early pass clears refs with callbacks itself; the one late clear
    # runs after the post-finalizer recompute.
    assert model.silent_passes == [(2, {first, second}, 2)]
    assert model.cleared == model.disposed == [first, second]
    assert all(model.load(wr, 16) == target for wr, target in preserved)
    assert all(model.load(wr, 16) == 0 for wr in early + model.late_dead)
    assert new_targets[0] in model.index and resurrected in model.index
    late_clear = model.events.index(("silent_clear", 2))
    assert all(late_clear < model.events.index(("clear", obj)) for obj in (first, second))
    if creator == "finalizer":
        assert all(model.events.index(("early", wr)) < model.events.index(("finalizer", first))
                   for wr in early)


@pytest.mark.parametrize("scope", ("full", "subset"))
def test_finalizer_only_zero_count_remains_in_silent_cut_and_flags_are_cleared(scope):
    model = LateWeakrefCollection()
    target = model.target(finalizable=True)

    def finalize_to_zero():
        model.late_dead.append(model.late_ref(target))
        model.edges[target] = []
        model.refcounts[target] = 0

    model.finalizers[target] = finalize_to_zero
    assert model.collect(scope, [target]) == 1
    assert model.calls == []
    assert model.recomputes == 2
    assert model.silent_passes == [(2, {target}, 1)]
    assert model.cleared == model.disposed == [target]


@pytest.mark.parametrize("scope", ("full", "subset"))
def test_finalizer_invalidated_original_node_is_not_rearmed_or_dereferenced(scope):
    model = LateWeakrefCollection()
    first = model.target(finalizable=True)
    removed = model.target()

    def invalidate_original():
        model.remove_target_during_finalizer(removed)
        model.late_dead.append(model.late_ref(first))

    model.finalizers[first] = invalidate_original
    assert model.collect(scope, [first, removed]) == 1
    assert model.calls == []
    assert model.silent_passes == [(2, {first}, 1)]
    assert model.cleared == model.disposed == [first]
    assert model.load(model.nodes[removed], 0) == 0
    assert model.refcounts.get(removed, 0) == 0   # released the dropped hold


@pytest.mark.parametrize("scope", ("full", "subset"))
def test_an_object_stored_in_new_garbage_is_not_freed_before_it(scope):
    """The keeper is no member of the batch, so its reference is an owner.

    Rechecking every node found both unreachable and freed the target alone:
    the keeper, collected later, still referred to it.
    """
    model = LateWeakrefCollection()
    target = model.target(finalizable=True)
    keeper = model.target(rooted=True)

    def store_in_keeper():
        model.edges[keeper].append(target)
        model.refcounts[target] += 1
        model.refcounts[keeper] -= 1  # its last outside owner

    model.finalizers[target] = store_in_keeper
    assert model.collect(scope, [target, keeper]) == 0
    assert model.cleared == model.disposed == []
    assert model.edges[keeper] == [keeper, target]
    # Now both are in one batch and leave together.
    assert model.collect(scope, [target, keeper]) == 2
    assert sorted(model.disposed) == sorted([target, keeper])


@pytest.mark.parametrize("scope", ("full", "subset"))
def test_no_user_callback_or_finalizer_keeps_one_recompute_and_one_weakref_pass(scope):
    model = LateWeakrefCollection()
    target = model.target()
    silent = model.ref(target)
    assert model.collect(scope, [target]) == 1
    assert model.calls == []
    assert model.recomputes == 1
    assert model.silent_passes == [(1, {target}, 1)]
    assert model.load(silent, 16) == 0
    assert model.cleared == model.disposed == [target]


@pytest.mark.parametrize(("old", "young"), [(128, 0), (128, 8), (2048, 8)])
def test_acquired_young_view_sizes_verdict_allocation(old, young):
    model = LateWeakrefCollection()
    model.global_store("pcc_gc_tracking_flag_mode", 1)
    model.global_store("py_gc_tracked_count", old + young)
    sizes = []
    model.ns.update(
        pcc_gc_tracked_materialize=lambda: young,
        pcc_gc_tracked_count_flush=lambda: None,
        malloc=lambda size: sizes.append(size) or 0,
    )
    assert model.ns["_collect"](0, 0) == 0
    assert sizes == ([young * 8] if young else [])


def test_late_finalizer_retry_exhaustion_retains_fields_and_callback_free_weak_targets():
    model=LateWeakrefCollection()
    first=model.target(finalizable=True)
    child=model.target()
    installer=model.target(finalizable=True)
    model.edges[first].append(child)
    model.refcounts[child]+=1
    late=[]
    attempts=[]
    def install():
        # A callback-free reference created during the unlocked first
        # window must survive the eventual conservative mark of its target.
        model.finalizers[first]=lambda: None
        late.extend(model.ns["py_weakref_new"](obj,0) for obj in (first,child))
        assert all(late)
    model.finalizers[installer]=install
    def disappears_when_resumed(obj):
        if obj==first and obj in model.finalizers:
            # Model an adversarial class change in the unlocked window:
            # the predicate saw a finalizer, but there is none at dispatch.
            assert not model.stopped and model.table_depth==0
            attempts.append(obj)
            return
        model.finalize(obj)
    model.ns["py_user_del_dispatch"]=disappears_when_resumed

    assert model.collect("subset",[first,child,installer])==1
    assert attempts==[first]*3
    assert model.disposed==model.cleared==[installer]
    assert model.edges[first]==[first,child] and model.edges[child]==[child]
    assert [model.load(wr,16) for wr in late]==[first,child]
    assert first in model.index and child in model.index
    assert model.silent_passes[-1][1]=={installer}
    # Stop adversarial mutation, so the next collection finalizes first
    # and clears both callback-free weakrefs before either referent.
    model.ns["py_user_del_dispatch"]=model.finalize
    model.late_dead=late
    assert model.collect("subset",[first,child])==2
    assert model.cleared[-2:]==model.disposed[-2:]==[first,child]
    assert all(model.load(wr,16)==0 for wr in late)
    assert model.events.count(("finalizer",first))==1
