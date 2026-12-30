"""Real native buffered-layer publication and retirement retain one stream."""
from pathlib import Path
import subprocess
import sys
import pytest

PROGRAM='''
import gc
import os
import sys
from threading import Thread, Event

gc.disable()
folder = sys.argv[1]

def content(name):
    with open(name, 'rb') as read:
        return read.read()

def one(index):
    name = folder + '/race' + str(index)
    file = open(name, 'wb')
    fd = file.fileno()
    file.write(b'kept')
    start = Event()
    layers = []
    def publish():
        start.wait()
        layers.append(file.raw)
    def retire():
        start.wait()
        file.close()
    a = Thread(target=publish)
    b = Thread(target=retire)
    a.start(); b.start(); start.set()
    a.join(); b.join()
    assert file.closed and layers[0].closed
    try:
        os.fstat(fd)
        raise AssertionError('owned descriptor still open')
    except OSError:
        pass
    assert content(name) == b'kept'
    layers[0].close()
    return 1

count = 0
for i in range(30):
    count += one(i)

def detached(name):
    file = open(name, 'wb')
    file.write(b'kept')
    raw = file.detach()
    try:
        file.close()
        raise AssertionError('detached parent closed resource')
    except ValueError:
        pass
    del file
    gc.collect()
    raw.write(b' on')
    raw.close()
    return content(name)

def closed(name):
    file = open(name, 'wb')
    file.write(b'kept')
    file.close()
    try:
        file.detach()
        raise AssertionError('closed parent transferred resource')
    except ValueError:
        pass
    return content(name)

print('FILE_CUSTODY', count, detached(folder + '/detach'), closed(folder + '/closed'))
'''
EXPECTED="FILE_CUSTODY 30 b'kept on' b'kept'\n"


@pytest.mark.pcc_gate(platforms=('linux',),machines=('x86_64','amd64'))
def test_file_layer_publication_close_and_detach_native(
    tmp_path,python_program_compiler,threaded_pcc_runtime_archive,monkeypatch,
):
    monkeypatch.setenv('PCC_WITH_THREADS','1')
    source=tmp_path/'file_custody.py';binary=tmp_path/'file_custody'
    source.write_text(PROGRAM)
    reference=tmp_path/'reference';reference.mkdir()
    native=tmp_path/'native';native.mkdir()
    ran=subprocess.run([sys.executable,str(source),str(reference)],capture_output=True,text=True,timeout=60)
    assert (ran.returncode,ran.stdout,ran.stderr)==(0,EXPECTED,'')
    python_program_compiler(str(source),str(binary),backend='self',runtime_archive=str(threaded_pcc_runtime_archive))
    for _ in range(3):
        ran=subprocess.run([str(binary),str(native)],capture_output=True,text=True,timeout=60)
        assert (ran.returncode,ran.stdout,ran.stderr)==(0,EXPECTED,'')
