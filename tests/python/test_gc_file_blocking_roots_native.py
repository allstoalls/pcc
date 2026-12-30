"""A stopped collection must preserve native FILEs with an active reader.

The native inspection stops the world and reads the actual worker record;
it is not a timing assumption about whether the reader has reached fread.
The pipe has one writer, controlled by the collector thread.
"""
from pathlib import Path
import subprocess
import sys
import pytest

REFERENCE = '''
import time
def remember_reader():
    return 1
def reader_exited():
    time.sleep(0.01)
    return 1
'''

NATIVE = '''
from pcc.extern import c_int64, extern
remember_reader = extern("test_file_remember_reader", (), c_int64)
reader_exited = extern("test_file_reader_exited", (), c_int64)
'''

HELPER = r'''
extern void *pcc_thread_current_record(void);
extern long long pcc_stop_the_world(void);
extern long long pcc_resume_world(void);
static void *reader;
long long test_file_remember_reader(void) {
    reader = pcc_thread_current_record();
    return reader != 0;
}
long long test_file_reader_exited(void) {
    if (pcc_stop_the_world() != 0) return -1;
    // The test owns the world. The worker may not depart or modify its
    // record: its only return from the empty pipe is controlled by main.
    long long state = reader ? *((long long *)reader + 2) : 0;
    void *frame = reader ? *((void **)reader + 3) : 0;
    if (pcc_resume_world() != 0) return -1;
    return state == 2 && frame != 0;
}
'''

BODY = '''
import gc
import os
import time
from threading import Thread, Event
gc.disable()
def one():
    r,w=os.pipe()
    file=os.fdopen(r,'rb')
    file.raw.top=file
    files=[file]
    del file
    ready=Event()
    done=Event()
    result=[]
    def reader():
        stream=files.pop()
        assert remember_reader()
        ready.set()
        result.append(stream.read(2))
        done.set()
        stream.close()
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
    for _ in range(3):
        gc.collect()
        os.fstat(r)
        assert not done.is_set()
        assert reader_exited()==1
    os.write(w,b'ok')
    os.close(w)
    thread.join()
    assert result==[b'ok']
    assert done.is_set()
    try:
        os.fstat(r)
        raise AssertionError('descriptor not closed')
    except OSError:
        pass
    gc.collect()
for i in range(10):
    one()
print('FILE_BLOCKING_GC 10')
'''
EXPECTED = "FILE_BLOCKING_GC 10\n"


@pytest.mark.pcc_gate(platforms=('linux',), machines=('x86_64','amd64'))
def test_file_blocking_root_keeps_native_chain(
        tmp_path, python_program_compiler, threaded_pcc_runtime_archive, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.python.test_owned_external_tls import _c_ir
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    reference = tmp_path / 'reference.py'
    reference.write_text(REFERENCE + BODY)
    ran = subprocess.run([sys.executable, str(reference)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, EXPECTED, '')
    target = host_target_triple()
    helper = tmp_path / 'inspect.o'
    helper.write_bytes(emit_owned_object(_c_ir(HELPER, target), target))
    source = tmp_path / 'native.py'
    source.write_text(NATIVE + BODY)
    binary = tmp_path / 'native'
    python_program_compiler(str(source), str(binary), backend='self',
                            runtime_archive=str(threaded_pcc_runtime_archive), object_inputs=(str(helper),))
    for _ in range(3):
        ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, EXPECTED, '')
