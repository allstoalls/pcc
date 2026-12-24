"""Weakref creation publishes a reference only once it is complete.

``weakref.ref`` refuses types without a weak-reference list, so the
referent is never a strong owner of its reference: see the weakref.ref
library contract. A new reference is allocated, initialized and tracked
before its referent is marked weakly referenced and the reference joins a
weak-reference chain. Every failure before that point leaves the referent
untouched.
"""
from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)
from tests.python.runtime_body_model import load_functions


RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_weakref.py"
_TRACKED = 2


def _create(outcome, callback=0):
    referent, weak, none = 0x1000, 0x2000, 0x3000
    events = []
    words = {
        (referent, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET):
            abi.PY_TYPE_LIST if outcome == "unsupported" else abi.PY_TYPE_USER,
        (referent, abi.PYOBJECTHEADER_FLAGS_OFFSET): 0,
    }

    def store(ptr, offset, value):
        words[ptr, offset] = value
        if ptr == weak and offset in (16, 24):
            events.append(("store", offset, value))

    def alloc(size, tag, flags):
        events.append(("alloc", size, tag))
        return 0 if outcome == "oom" else weak

    def track(ref):
        assert words[ref, 16] == referent
        events.append(("track",))
        words[ref, abi.PYOBJECTHEADER_FLAGS_OFFSET] = 0 if outcome == "untracked" else _TRACKED

    def mark(op, ptr, offset, bits, order):
        assert (op, offset, order) == ("or", abi.PYOBJECTHEADER_FLAGS_OFFSET, "relaxed")
        words[ptr, offset] |= bits
        events.append(("mark", ptr, bits))

    def link(path):
        def run(ref):
            assert words[ref, abi.PYOBJECTHEADER_FLAGS_OFFSET] & _TRACKED
            events.append(("link", path))
        return run

    bindings = {name: getattr(abi, name) for name in dir(abi) if name.startswith("PY_TYPE_")}
    bindings.update(
        ptr_is_null=lambda value: value == 0, is_tagged_int=lambda value: value & 1,
        null=lambda: 0, ptr_eq=lambda a, b: a == b, ptr_add=lambda ptr, offset: ptr + offset,
        load_i32=lambda ptr, offset: int(outcome == "late")
        if ptr == "pcc_weakref_late_windows" else words[ptr, offset],
        store_ptr=store, store_i64=store, store_i32=store,
        _py_none=lambda: none, py_err_occurred=lambda: 0,
        pcc_capi_is_cext_type_tag=lambda tag: 0, py_class_takes_weakrefs=lambda cls: 1,
        _weakref_refuse=lambda _: events.append(("refuse",)),
        pcc_gc_alloc=alloc, py_gc_track=track, atomic_rmw_i32=mark,
        pcc_gc_load_ptr=lambda owner, slot: 0x5000,
        pcc_gc_store_ptr=lambda owner, slot, value: events.append(("barrier", slot - owner, value)),
        py_decref=lambda ref: events.append(("decref", ref)),
        py_exc_new=lambda kind, message: ("exception", kind),
        py_raise_owned=lambda exc: events.append(("raise", exc[1])),
        cstr=lambda text: text, global_addr=lambda key: key,
        _link_main=link("main"), _link_late=link("late"),
        pcc_diagnostics_runtime_log_event_code=lambda *_: None,
    )
    load_functions(RUNTIME, {"_weakref_target_refused", "_weakref_create", "_basic_ref_find", "py_weakref_new"},
                   bindings, local_helpers=False)
    out = bindings["py_weakref_new"](referent, none if callback == "none" else callback)
    return out, events, words[referent, abi.PYOBJECTHEADER_FLAGS_OFFSET]


@pytest.mark.parametrize("outcome", ("unsupported", "oom", "untracked", "main", "late"))
def test_weakref_is_linked_only_after_allocation_and_tracking(outcome):
    out, events, referent_flags = _create(outcome)
    if outcome == "unsupported":
        assert (out, events, referent_flags) == (0, [("refuse",)], 0)
        return
    allocation = [("alloc", 64, abi.PY_TYPE_WEAKREF)]
    if outcome == "oom":
        assert (out, events, referent_flags) == (0, allocation, 0)
        return
    initialized = allocation + [("store", 16, 0x1000), ("store", 24, 0), ("track",)]
    if outcome == "untracked":
        # A private, untracked reference is released, never linked, and the
        # referent is not marked: its deallocator skips invalidation.
        assert out == 0 and referent_flags == 0
        assert events == initialized + [("decref", 0x2000), ("raise", 19)]
        return
    assert out == 0x2000
    assert referent_flags == abi.PY_FLAG_WEAK_REFERENCED
    assert events == initialized + [
        ("mark", 0x1000, abi.PY_FLAG_WEAK_REFERENCED), ("link", outcome),
    ]


@pytest.mark.parametrize("callback", ("none", 0x4000))
def test_weakref_callback_is_a_strong_edge_through_the_store_barrier(callback):
    out, events, _ = _create("main", callback)
    assert out == 0x2000
    barrier = [event for event in events if event[0] == "barrier"]
    if callback == "none":
        # ``weakref.ref(obj, None)`` keeps no callback.
        assert barrier == []
    else:
        assert barrier == [("barrier", 24, 0x4000)]
        assert events.index(barrier[0]) < events.index(("track",))


PROGRAM = """
import gc
import weakref

class Item:
    def __init__(self, value):
        self.value = value

def try_weakref(value):
    try:
        weakref.ref(value)
    except TypeError:
        return True
    return False

def main():
    gc.disable()
    target = Item(19)
    untouched = Item(23)
    views = []
    for index in range(2):
        views.append(weakref.ref(target))
        gc.collect()
        assert views[index]() is target and views[index]().value == 19
        assert untouched.value == 23
    assert try_weakref([])
    print("GC_FIRST_WEAKREF_IDENTITY_OK")

main()
"""
EXPECTED = "GC_FIRST_WEAKREF_IDENTITY_OK\n"


def test_first_weakref_identity_cpython(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
def test_first_weakref_identity_native(python_program_compiler, request, tmp_path,
                                      explicit_owned_runtime, capfd):
    compiler = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path, python_program_compiler,
                         compiler, explicit_owned_runtime, capfd)
