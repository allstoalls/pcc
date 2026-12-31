"""Native ancestor collection must not retire an admitted lower FILE reader."""
from pathlib import Path
import subprocess

import pytest

from tests.python.test_gc_file_blocking_roots_native import NATIVE, HELPER

BODY = '''
import gc
import os
import time
from threading import Thread, Event
gc.disable()
def make_reader(fd):
    upper=os.fdopen(fd,'rb')
    raw=upper.raw
    upper.cycle=upper
    return raw

def one():
    r,w=os.pipe()
    files=[make_reader(r)]
    ready=Event()
    done=Event()
    result=[]
    closed=[]
    def reader():
        stream=files.pop()
        assert remember_reader()
        ready.set()
        result.append(stream.read(2))
        closed.append(stream.closed)
        done.set()
    thread=Thread(target=reader)
    thread.start()
    ready.wait()
    observed=False
    for _ in range(100):
        if reader_exited()==1:
            observed=True
            break
        time.sleep(0.002)
    assert observed and not done.is_set()
    # The unreachable, cyclic parent owns this raw stream; the worker owns
    # only its lower layer. Collection has to return before we supply data.
    assert gc.collect()>0
    for _ in range(3):
        os.fstat(r)
        assert not done.is_set()
        assert reader_exited()==1
        gc.collect()
    os.write(w,b'ok')
    os.close(w)
    thread.join()
    assert result==[b'ok'] and closed==[True] and done.is_set()
    try:
        os.fstat(r)
        raise AssertionError('deferred close did not retire descriptor')
    except OSError:
        pass
    gc.collect()
for i in range(10):
    one()
print('FILE_ACTIVE_IO_GC 10')
'''

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_gc_finalization_defers_native_lower_close(
        tmp_path, python_program_compiler, threaded_pcc_runtime_archive, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.python.test_owned_external_tls import _c_ir
    monkeypatch.setenv("PCC_WITH_THREADS","1")
    target=host_target_triple()
    helper=tmp_path/"inspect.o"
    helper.write_bytes(emit_owned_object(_c_ir(HELPER,target),target))
    source=tmp_path/"native.py"
    source.write_text(NATIVE+BODY)
    binary=tmp_path/"native"
    python_program_compiler(str(source),str(binary),backend="self",
        runtime_archive=str(threaded_pcc_runtime_archive),object_inputs=(str(helper),))
    for probe in ("0","2"):
        monkeypatch.setenv("PCC_GC_REFCOUNT_PROVENANCE_PROBE",probe)
        for _ in range(3):
            ran=subprocess.run([str(binary)],capture_output=True,text=True,timeout=60)
            assert (ran.returncode,ran.stdout,ran.stderr)==(0,"FILE_ACTIVE_IO_GC 10\n","")
