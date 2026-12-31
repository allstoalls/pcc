"""A recoded native parent defers its linked close, including flush, during raw I/O."""
import subprocess
import pytest

from tests.python.test_gc_file_blocking_roots_native import NATIVE, HELPER

BODY = '''
import gc
import io
import encodings.cp1252
import os
import sys
import time
from threading import Thread, Event
gc.disable()
def make_reader(fd,direct,drop):
    if direct:
        upper=os.fdopen(fd,'r',encoding='cp1252')
        assert upper._native_gc_owner and not upper._native_close_owner
        raw=upper.buffer.raw
    else:
        upper=os.fdopen(fd,'r',encoding='utf-8')
        raw=upper.buffer.raw
        upper.reconfigure(encoding='cp1252')
    assert upper.encoding=='cp1252'
    if drop:
        return raw,upper
    upper.cycle=upper
    return raw,None

def one(direct,drop):
    r,w=os.pipe()
    raw,upper=make_reader(r,direct,drop)
    files=[raw]
    raw=None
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
    # The native parent's linked TextIOWrapper must not flush or close the
    # lower before the raw borrower stops; the collector supplies the data.
    if drop:
        # No cyclic owner, and automatic collection is disabled. Relinquish
        # the last upper reference while the lower operation is admitted.
        upper=None
        os.fstat(r)
        assert not done.is_set() and reader_exited()==1
    else:
        for _ in range(3):
            gc.collect()
            os.fstat(r)
            assert not done.is_set() and reader_exited()==1
    os.write(w,b'ok')
    os.close(w)
    thread.join()
    assert result==[b'ok'] and closed==[True] and done.is_set()
    try:
        os.fstat(r)
        raise AssertionError('linked deferred close did not retire descriptor')
    except OSError:
        pass
    gc.collect()

def idle(i,direct):
    path=sys.argv[1]+'/idle'+str(i)
    def make():
        if direct:
            upper=open(path,'w',encoding='cp1252')
            assert upper._native_gc_owner and not upper._native_close_owner
            lower=upper.buffer
        else:
            upper=open(path,'w',encoding='utf-8')
            lower=upper.buffer
            upper.reconfigure(encoding='cp1252')
        upper.write('kept-é')
        upper.cycle=upper
        return lower
    lower=make()
    fd=lower.fileno()
    gc.collect()
    assert lower.closed
    try:
        os.fstat(fd)
        raise AssertionError('idle linked close did not retire descriptor')
    except OSError:
        pass
    with open(path,'rb') as inp:
        assert inp.read()==b'kept-\\xe9'

def ordinary():
    binary=io.BytesIO(b'plain')
    def make():
        text=io.TextIOWrapper(binary,encoding='utf-8')
        assert not text._native_gc_owner and not text._native_close_owner
        text.cycle=text
    make()
    gc.collect()
    assert binary.closed

def reinitialize(i):
    path=sys.argv[1]+'/reinit'+str(i)
    def make():
        text=open(path,'w',encoding='cp1252')
        native=text.buffer
        assert text._native_gc_owner
        text.__init__(native,encoding='cp1252')
        assert text._native_gc_owner
        binary=io.BytesIO()
        text.__init__(binary,encoding='utf-8')
        assert not text._native_gc_owner
        text.write('ordinary')
        text.cycle=text
        return native,binary
    native,binary=make()
    gc.collect()
    assert binary.closed
    native.close()

for direct in (False,True):
    for i in range(10):
        one(direct,False)
        one(direct,True)
        idle(i,direct)
        ordinary()
        if direct:
            reinitialize(i)
print('FILE_LINKED_ACTIVE_IO_GC 20 EAGER 20 IDLE 20 ORDINARY 20 REINIT 10')
'''

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_gc_defers_linked_native_parent_close(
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
            ran=subprocess.run([str(binary),str(tmp_path)],capture_output=True,text=True,timeout=60)
            assert (ran.returncode,ran.stdout,ran.stderr)==(0,"FILE_LINKED_ACTIVE_IO_GC 20 EAGER 20 IDLE 20 ORDINARY 20 REINIT 10\n","")
