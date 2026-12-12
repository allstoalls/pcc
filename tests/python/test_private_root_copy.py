"""Private operand copies export owners without temporary address leases."""
import os
from pathlib import Path
import re
import subprocess

import pytest

from tests.owned_c_execution import compile_owned_c_with_runtime

ROOT = Path(__file__).resolve().parents[2]


def test_shared_valueclass_destination_keeps_locked_copy(tmp_path):
    from tests.python.test_shared_call_binding import _emit

    text = _emit('''import pcc
@pcc.valueclass
class Record:
    value: list
record = Record([])
def probe():
    global record
    local = Record([1])
    record = local
''')
    (tmp_path / "shared_destination.ll").write_text(text)
    copies = [line for line in text.splitlines()
              if "call " in line and "@pcc_gc_root_copy" in line
              and "value.copy.global" in line]
    assert copies
    assert all("@pcc_gc_root_copy(" in line for line in copies)


def test_private_and_shared_sources_select_distinct_copy_protocols(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "root_sources.py"
    output = tmp_path / "root_sources.ll"
    source.write_text('''shared = [1]
def local(value, key, consume):
    return consume(value[key])
def global_source(key, consume):
    return consume(shared[key])
''')
    compile_python(str(source), str(output), backend="self",
                   emit_llvm_only=True, ir_scaffold_mode="on")
    text = output.read_text()
    local = re.search(r"^define [^\n]*@user_root_sources_local\([^\n]*\{.*?^}", text, re.M | re.S)
    shared = re.search(r"^define [^\n]*@user_root_sources_global_source\([^\n]*\{.*?^}", text, re.M | re.S)
    assert local is not None and shared is not None
    assert "@pcc_gc_root_copy_local(" in local.group()
    assert "@pcc_gc_root_copy_borrowed(" not in local.group()
    assert "@pcc_gc_root_copy(" in shared.group()
    # The one collector's copies are status-only: neither function leases an
    # address for the raw-address consumer (item 2 (d) 4c).
    for body in (local.group(), shared.group()):
        assert "@pcc_gc_root_copy_lease(" not in body
        assert "@pcc_gc_root_copy_borrowed_lease(" not in body
        assert "@pcc_gc_foreign_lease_acquire(" not in body


PROGRAM = '''import gc
import weakref
events = []
shared = None
class Item:
    def __del__(self):
        events.append("drop")
        gc.collect()
class Key:
    def __index__(self):
        global shared
        shared = None
        gc.collect()
        return 0
class BadKey:
    def __index__(self):
        gc.collect()
        raise ValueError("index")
def identity(value):
    return value
def at(value, key, consume):
    return consume(value[key])
def at_global(key, consume):
    return consume(shared[key])
def main():
    global shared
    item = Item()
    reference = weakref.ref(item)
    value = [item]
    del item
    assert at(value, Key(), identity) is reference()
    shared = value
    assert at_global(Key(), identity) is reference()
    try:
        at(value, BadKey(), identity)
    except ValueError as error:
        assert str(error) == "index"
    else:
        raise AssertionError("missing exception")
    assert reference() is value[0]
    del value
    gc.collect()
    assert reference() is None
    assert events == ["drop"]
    print("PRIVATE_ROOT_CALLBACKS_OK")
main()
'''


def test_private_copy_native_callbacks_exceptions_and_finalizers(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "private_copy_callbacks.py"
    binary = tmp_path / "private_copy_callbacks"
    source.write_text(PROGRAM)
    python_program_compiler(str(source), str(binary), backend="self",
                            ir_scaffold_mode="on",
                            runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        run = subprocess.run(
            [str(binary)], capture_output=True, text=True, timeout=30,
            env=dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(backend)),
        )
        assert (run.returncode, run.stdout, run.stderr) == (
            0, "PRIVATE_ROOT_CALLBACKS_OK\n", "",
        ), backend


BORROWED_MOVEMENT_IR = r'''
@private_copy_borrowed_map = internal constant i32 -1
declare i64 @pcc_gc_root_copy_local(ptr, ptr, i64)

define i64 @test_private_copy_borrowed_movement() {
entry:
  %roots = alloca [3 x ptr]
  %owner = getelementptr [3 x ptr], ptr %roots, i64 0, i64 0
  %destination = getelementptr [3 x ptr], ptr %roots, i64 0, i64 1
  %unused = getelementptr [3 x ptr], ptr %roots, i64 0, i64 2
  %borrowed = alloca ptr
  store ptr null, ptr %owner
  store ptr null, ptr %destination
  store ptr null, ptr %unused
  store ptr null, ptr %borrowed
  call void @pcc_gc_frame_enter_lifo(ptr @handoff_map, ptr %roots)
  call void @pcc_gc_frame_enter_lifo(ptr @private_copy_borrowed_map, ptr %borrowed)
  %backend = call i64 @pcc_gc_backend()
  call void @handoff_new_young(ptr %owner, i64 %backend)
  %old = load ptr, ptr %owner
  %old_bits = ptrtoint ptr %old to i64
  store ptr %old, ptr %borrowed
  %moved = call ptr @lease_try_move(ptr %owner, i64 %backend)
  %moved_bits = ptrtoint ptr %moved to i64
  %nonnull = icmp ne ptr %moved, null
  %different = icmp ne i64 %moved_bits, %old_bits
  %did_move = and i1 %nonnull, %different
  call void @handoff_require(i1 %did_move)
  %healed_owner = call ptr @pcc_gc_load_ptr(ptr null, ptr %owner)
  %owner_ok = icmp eq ptr %healed_owner, %moved
  call void @handoff_require(i1 %owner_ok)
  ; The collector may eagerly rewrite this registered borrowed root. The
  ; production-body model separately forces the lazy forwarding branch.
  %refs_before = load i64, ptr %healed_owner
  %leases_before = call i64 @handoff_active_count()
  %status = call i64 @pcc_gc_root_copy_local(ptr %destination, ptr %borrowed, i64 1)
  %success = icmp eq i64 %status, 0
  call void @handoff_require(i1 %success)
  %alias_after = load ptr, ptr %borrowed
  %copied = load ptr, ptr %destination
  %alias_ok = icmp eq ptr %alias_after, %healed_owner
  %copy_ok = icmp eq ptr %copied, %healed_owner
  %pointers_ok = and i1 %alias_ok, %copy_ok
  call void @handoff_require(i1 %pointers_ok)
  %refs_after = load i64, ptr %copied
  %expected_refs = add i64 %refs_before, 1
  %refs_ok = icmp eq i64 %refs_after, %expected_refs
  call void @handoff_require(i1 %refs_ok)
  %leases_after = call i64 @handoff_active_count()
  %no_lease = icmp eq i64 %leases_before, %leases_after
  call void @handoff_require(i1 %no_lease)
  store ptr null, ptr %borrowed
  call void @pcc_gc_frame_leave_lifo(ptr %borrowed)
  call void @pcc_gc_store_root(ptr %destination, ptr null)
  call void @pcc_gc_store_root(ptr %owner, ptr null)
  call void @pcc_gc_frame_leave_lifo(ptr %roots)
  ret i64 0
}
'''
