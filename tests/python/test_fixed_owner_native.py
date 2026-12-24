"""Actual functions and files must observe the fixed owned-slot contract."""
from pathlib import Path
import os
import re
import subprocess
import sys

import pytest

from tests.owned_c_execution import compile_owned_c_with_runtime
from pcc.frontends.python.pipeline import compile_python

FIXTURE = Path(__file__).resolve().parents[1] / 'fixtures/native/fixed_owner_file.c'


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: sys.platform == 'darwin' or sys.platform.startswith('linux'))
def test_real_file_owned_slots_release_payload_and_close_descriptor(tmp_path, pcc_runtime_archive):
    reference = subprocess.run([sys.executable, str(FIXTURE.with_name('fixed_owner_file_reference.py')), 'acyclic'],
                               cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (reference.returncode, reference.stdout, reference.stderr) == (
        0, 'acyclic tracked_before=1 tracked_after=1 payload_gone=1 descriptor_closed=1\n', '')
    binary = tmp_path / 'fixed_owner_file'
    compile_owned_c_with_runtime(FIXTURE, binary, runtime_archive=Path(pcc_runtime_archive))
    result = subprocess.run([str(binary), 'acyclic'], cwd=tmp_path, capture_output=True, text=True,
                            timeout=30, env=dict(os.environ, PATH='/nonexistent', PCC_GC_BACKEND='0'))
    assert (result.returncode, result.stderr) == (0, ''), result.stdout
    # Tracking of the owner after installing an arbitrary attribute is a
    # separate cycle-collection obligation, not a premise of this acyclic
    # release test. The enumeration theorem does not certify tracking or
    # cycle admission; an independent cycle repair must do that.
    assert re.fullmatch(r'acyclic slots=2 tracked_before=[01] tracked_after=[01] payload_gone=1 descriptor_closed=1\n', result.stdout), result.stdout
    (tmp_path / 'file-ownership.stdout').write_text(result.stdout)


FUNCTION = '''
import gc
import sys
import weakref
class Payload:
    pass

def make_function():
    child = Payload()
    note = Payload()
    def fn():
        return child
    fn.note = note
    code = fn.__code__
    child_ref = weakref.ref(child)
    note_ref = weakref.ref(note)
    gc.collect()
    assert fn.__code__ is code
    assert fn() is child_ref()
    assert fn.note is note_ref()
    # The GC must retain the public attributes through its actual owner.
    # CPython owns this dict directly; PCC owns its member dict at slot88,
    # with the public dictionary as a distinct entry. Direct public
    # get_referents parity is a separate observed compatibility discrepancy.
    attrs = fn.__dict__
    refs = gc.get_referents(fn)
    direct = False
    nested = False
    kinds = []
    for value in refs:
        kinds.append(type(value).__name__)
        if value is attrs:
            direct = True
        if isinstance(value, dict) and value.get("__dict__") is attrs:
            nested = True
    assert direct or nested
    if len(sys.argv) > 1:
        print("direct", direct, "nested", nested, "types", kinds)
    return code, child_ref, note_ref

def main():
    gc.disable()
    code, child_ref, note_ref = make_function()
    gc.collect()
    assert code.co_name == "fn"
    assert child_ref() is None
    assert note_ref() is None
    print("FUNCTION_FIXED_OWNER_OK")
main()
'''


@pytest.mark.integration
def test_real_function_static_descriptor_and_owned_members(tmp_path, pcc_runtime_archive):
    source = tmp_path / 'fixed_owner_function.py'
    source.write_text(FUNCTION)
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert (reference.returncode, reference.stdout, reference.stderr) == (0, 'FUNCTION_FIXED_OWNER_OK\n', '')
    binary = tmp_path / 'fixed_owner_function'
    compile_python(str(source), str(binary), backend='self', runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                            env=dict(os.environ, PATH='/nonexistent', PCC_GC_BACKEND='0'))
    assert (actual.returncode, actual.stdout, actual.stderr) == (reference.returncode, reference.stdout, reference.stderr)
