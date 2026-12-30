"""Observe an isolated instance between the collector's final verdict and its free.

Exercise the production full and subset loops and the consumer of the header.
The model supplies exact slab provenance unless a test denies it. The allocator,
thread protocol and Python-level resurrection also have native comparisons.
"""
import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import load_functions
from tests.python.test_gc0_late_weakref_clear import COLLECTOR, LateWeakrefCollection


YOUNG = 131072  # pcc_gc_tracking_enter_flag_mode


def observe(model):
    model.global_store("pcc_gc_tracking_young_bit", YOUNG)
    model.global_store("pcc_gc_refcount_atomic", 1)
    model.ns.update(
        pcc_gc_granule_is_object_start=lambda obj: 1,
        _identity_head_acquire=lambda: 0,
    )
    load_functions(COLLECTOR.with_name("py_gc_backend.py"), {"_gc0_terminal_free_has_no_metadata"}, model.ns)
    notes = {}

    def note(obj):
        assert model.stopped and obj not in model.index and not model.edges[obj]
        assert model.load(obj, 0) == 0 and ("clear", obj) in model.events
        assert obj not in notes and obj not in model.disposed
        notes[obj] = model.load(obj, 12), model.ns["_gc0_terminal_free_has_no_metadata"](obj)

    model.ns["pcc_gc_note_object_freeing"] = note
    return notes


@pytest.mark.parametrize("scope", ("full", "subset"))
@pytest.mark.parametrize("flags", (0, YOUNG))
@pytest.mark.parametrize("tag", (
    abi.PY_TYPE_INSTANCE, abi.PY_TYPE_USER_CLASS_START, abi.PY_TYPE_CEXT_TAG_BASE - 1,
))
def test_only_a_detached_instance_is_terminal(scope, flags, tag):
    model = LateWeakrefCollection()
    notes = observe(model)
    dead = model.target(finalizable=True)
    live = model.target(finalizable=True, rooted=True)
    for obj in (dead, live):
        model.store(obj, 8, tag)
        model.store(obj, 12, flags | abi.PY_FLAG_GC_TRACKED)
    assert model.collect(scope, [dead, live]) == 1
    assert notes == {dead: (flags | abi.PY_FLAG_GC_DEALLOCATING, 1)}
    assert model.disposed == [dead] and live in model.index
    assert model.load(live, 12) == flags | abi.PY_FLAG_GC_TRACKED


@pytest.mark.parametrize("tag,flags", [
    (abi.PY_TYPE_GEN, 0), (abi.PY_TYPE_USER_CLASS_START - 1, 0),
    (abi.PY_TYPE_VALUEBOX, 0),
    *[(abi.PY_TYPE_INSTANCE, flag | YOUNG) for flag in (
        abi.PY_FLAG_FINALIZED, abi.PY_FLAG_WEAK_REFERENCED,
        abi.PY_FLAG_GC_MALLOC_ALLOC, abi.PY_FLAG_IMMORTAL, 1 << 29,
    )],
])
def test_foreign_or_special_objects_keep_their_header(tag, flags):
    model = LateWeakrefCollection()
    notes = observe(model)
    target = model.target(finalizable=True)
    model.store(target, 8, tag)
    model.store(target, 12, flags | abi.PY_FLAG_GC_TRACKED)
    assert model.collect("full", [target]) == 1
    assert notes == {target: (flags, 0)}


@pytest.mark.parametrize("tag,flags", ((abi.PY_TYPE_CEXT_TAG_BASE, 0), (abi.PY_TYPE_CEXT_TAG_BASE + 3, YOUNG)))
def test_an_extension_object_is_not_disposed_in_the_pause(tag, flags):
    # Its own deallocator is user code: the collector returns its hold once
    # the world runs again.
    model = LateWeakrefCollection()
    notes = observe(model)
    target = model.target(finalizable=True)
    model.store(target, 8, tag)
    model.store(target, 12, flags | abi.PY_FLAG_GC_TRACKED)
    assert model.collect("full", [target]) == 0
    assert notes == {} and model.disposed == []


@pytest.mark.parametrize("scope", ("full", "subset"))
def test_pinning_keeps_the_object_out_of_disposal(scope):
    model = LateWeakrefCollection()
    notes = observe(model)
    target = model.target(finalizable=True)
    flags = abi.PY_FLAG_GC_TRACKED | abi.PY_FLAG_GC_PINNED | YOUNG
    model.store(target, 12, flags)
    assert model.collect(scope, [target]) == 0
    assert not notes and target in model.index and model.edges[target] == [target]
    assert model.load(target, 12) == flags


@pytest.mark.parametrize("case", ("del", "identity", "foreign", "transition"))
def test_deallocation_and_metadata_admission_have_separate_guards(case):
    model = LateWeakrefCollection()
    notes = observe(model)
    target = model.target(finalizable=True)
    if case == "del":
        model.global_store("pcc_class_del_defined_count", 1)
    if case == "identity":
        model.ns["_identity_head_acquire"] = lambda: 1
    if case == "foreign":
        model.ns["pcc_gc_granule_is_object_start"] = lambda obj: 0
    if case == "transition":
        model.global_store("pcc_gc_foreign_lease_active", -1)
    assert model.collect("full", [target]) == 1
    assert notes == {target: (0 if case == "del" else abi.PY_FLAG_GC_DEALLOCATING, 0)}


@pytest.mark.parametrize("scope", ("full", "subset"))
@pytest.mark.parametrize("source", ("weakref", "finalizer"))
def test_user_code_window_and_resurrection(scope, source):
    model = LateWeakrefCollection()
    notes = observe(model)
    caller = model.target(finalizable=True)
    dead = model.target(finalizable=True)
    live = model.target(finalizable=True)

    def resurrect():
        assert not model.stopped and not notes
        model.refcounts[live] += 1

    if source == "finalizer":
        model.finalizers[caller] = resurrect
    else:
        model.ref(caller, 0x8100)
        model.callbacks[0x8100] = lambda wr: resurrect()
    assert model.collect(scope, [caller, dead, live]) == 2
    assert model.recomputes == 2
    assert notes[dead] == (0, 0) and notes[caller][1] == 0
    assert live in model.index and live not in notes
    assert model.load(live, 12) == abi.PY_FLAG_GC_TRACKED
