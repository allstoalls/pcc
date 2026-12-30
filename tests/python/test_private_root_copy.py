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
    run = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=30,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (run.returncode, run.stdout, run.stderr) == (
        0, "PRIVATE_ROOT_CALLBACKS_OK\n", "",
    )
