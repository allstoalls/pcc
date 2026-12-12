"""A fresh owned root is published before any potentially parking operation."""

from pathlib import Path
import os
import subprocess
import sys

import pytest

from test_foreign_address_leases import _functions


ROOT = Path(__file__).resolve().parents[2]


def publication(backend, *, initialized=1, logging=0, acquire=2, release=0):
    state = {
        "pcc_gc_config_initialized": initialized,
        "pcc_gc_backend_selected": backend,
        "pcc_diagnostics_runtime_log_fast_state": logging,
    }
    slots = {100: 1000}
    events = []

    def lease(slot):
        events.append(("acquire", slot))
        # A contended acquisition may relocate an already published root.
        slots[slot] = 2000
        return acquire

    namespace = dict(
        ptr_is_null=lambda value: int(value == 0),
        global_addr=lambda name: name,
        load_i32=lambda base, offset: state[base],
        null=lambda: 0,
        load_ptr=lambda slot, offset: slots[slot],
        pcc_gc_foreign_lease_acquire=lease,
        pcc_gc_note_slot_write_barrier=lambda *args: events.append(("barrier", *args)),
        pcc_gc_foreign_lease_release=lambda *args: events.append(("release", *args)) or release,
    )
    _functions(ROOT / "pcc/runtime/py/py_obj.py", {"pcc_gc_publish_owned_root"}, namespace)
    return namespace["pcc_gc_publish_owned_root"], slots, events


def test_gc0_published_owner_needs_no_address_transaction():
    publish, slots, events = publication(0)
    assert publish(100) == 0
    assert slots == {100: 1000}
    assert events == []
    assert publish(0) == -1


def test_native_fresh_results_preserve_identity_exceptions_and_finalizers(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "publication.py"
    source.write_text('''import gc
import weakref

events = []
class Value:
    def __init__(self, value):
        self.value = value
    def __del__(self):
        events.append(self.value)

def make():
    return Value(73)

def fail():
    raise ValueError("original exception")

def invoke(callback):
    value = callback()
    gc.collect()
    return value

def main():
    value = invoke(make)
    alias = {"value": value}
    reference = weakref.ref(value)
    value = None
    gc.collect()
    assert reference() is alias["value"]
    assert alias["value"].value == 73 and events == []
    try:
        invoke(fail)
    except ValueError as error:
        assert str(error) == "original exception"
    else:
        raise AssertionError("exception was lost")
    alias.clear()
    gc.collect()
    assert reference() is None and events == [73]
    print("OWNED_ROOT_PUBLICATION_OK")
main()
''')
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=20)
    assert (reference.returncode, reference.stdout, reference.stderr) == (0, "OWNED_ROOT_PUBLICATION_OK\n", "")
    output = tmp_path / "publication.ll"
    compile_python(str(source), str(output), emit_llvm_only=True, backend="self")
    # One collector: a fresh result is published without an address lease (item 2 (d)).
    assert "call.slot.publish.lease" not in output.read_text()
    binary = tmp_path / "publication"
    compile_python(str(source), str(binary), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
            env=dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(backend)))
        assert (result.returncode, result.stdout, result.stderr) == (
            0, reference.stdout, "",
        ), backend
