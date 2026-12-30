"""Normal codec callbacks can reenter a native FILE before recode publication."""
from pathlib import Path
import subprocess
import sys
import pytest


PROGRAM = '''
import codecs
import encodings.cp1252
import gc
import io
import os
import sys
folder = sys.argv[1]
gc.disable()

def content(name):
    with open(name,'rb') as inp:
        return inp.read()

def detach_inside_maker(i):
    name=folder+'/detach'+str(i)
    file=open(name,'w',encoding='utf-8')
    lower=[]
    callbacks=[]
    def search(encoding):
        if encoding != 'pcc_recode_probe' and encoding != 'pcc-recode-probe':
            return None
        callbacks.append(1)
        lower.append(file.detach())
        gc.collect()
        return codecs.lookup('utf-8')
    codecs.register(search)
    try:
        rejected=False
        try:
            file.reconfigure(encoding='pcc_recode_probe')
        except ValueError:
            rejected=True
        assert rejected and callbacks==[1] and len(lower)==1
        gc.collect()
        assert not lower[0].closed
        try:
            file.write('unexpected')
            raise AssertionError('detached parent revived')
        except ValueError:
            pass
        lower[0].write(b'kept')
        lower[0].close()
        assert content(name)==b'kept'
    finally:
        codecs.unregister(search)
    return 1

def close_inside_maker(i):
    name=folder+'/close'+str(i)
    file=open(name,'w',encoding='utf-8')
    fd=file.fileno()
    callbacks=[]
    def search(encoding):
        if encoding != 'pcc_recode_probe' and encoding != 'pcc-recode-probe':
            return None
        callbacks.append(1)
        file.close()
        gc.collect()
        return codecs.lookup('utf-8')
    codecs.register(search)
    try:
        rejected=False
        try:
            file.reconfigure(encoding='pcc_recode_probe')
        except ValueError:
            rejected=True
        assert rejected and callbacks==[1] and file.closed
        try:
            os.fstat(fd)
            raise AssertionError('descriptor not closed')
        except OSError:
            pass
        file.close()
    finally:
        codecs.unregister(search)
    return 1

def nested_recode(i):
    name=folder+'/nested'+str(i)
    file=open(name,'w',encoding='utf-8')
    callbacks=[]
    def search(encoding):
        if encoding != 'pcc_recode_probe' and encoding != 'pcc-recode-probe':
            return None
        callbacks.append(1)
        file.reconfigure(encoding='cp1252')
        gc.collect()
        return codecs.lookup('utf-8')
    codecs.register(search)
    try:
        rejected=False
        try:
            file.reconfigure(encoding='pcc_recode_probe')
        except ValueError:
            rejected=True
        assert rejected and callbacks==[1]
        gc.collect()
        assert not file.closed
        file.write('é')
        file.close()
        assert content(name)==b'\\xe9'
    finally:
        codecs.unregister(search)
    return 1


def normal_recode(i):
    name=folder+'/normal'+str(i)
    file=open(name,'w',encoding='utf-8')
    fd=file.fileno()
    file.write('a')
    file.reconfigure(encoding='cp1252')
    file.write('é')
    file.close()
    file.close()
    try:
        os.fstat(fd)
        raise AssertionError('descriptor not closed')
    except OSError:
        pass
    assert content(name)==b'a\\xe9'
    return 1

def ordinary_wrapper_finalizes(i):
    name=folder+'/wrapper'+str(i)
    raw=open(name,'wb')
    fd=raw.fileno()
    def make():
        wrapper=io.TextIOWrapper(raw,encoding='utf-8')
        wrapper.write('kept')
        wrapper.cycle=wrapper
    make()
    gc.collect()
    assert raw.closed
    try:
        os.fstat(fd)
        raise AssertionError('ordinary text wrapper did not close')
    except OSError:
        pass
    assert content(name)==b'kept'
    return 1


d=0
c=0
n=0
r=0
w=0
for i in range(10):
    d+=detach_inside_maker(i)
    c+=close_inside_maker(i)
    n+=normal_recode(i)
    r+=nested_recode(i)
    w+=ordinary_wrapper_finalizes(i)
print('FILE_RECODE',d,c,n,r,w)
'''
EXPECTED = 'FILE_RECODE 10 10 10 10 10\n'


@pytest.mark.pcc_gate(platforms=('linux',), machines=('x86_64','amd64'))
def test_reentrant_native_recode_preserves_close_custody(
    tmp_path, python_program_compiler, threaded_pcc_runtime_archive, monkeypatch,
):
    monkeypatch.setenv('PCC_WITH_THREADS','1')
    source=tmp_path/'recode.py';binary=tmp_path/'recode'
    source.write_text(PROGRAM)
    python_program_compiler(str(source),str(binary),backend='self',
                            runtime_archive=str(threaded_pcc_runtime_archive))
    for _ in range(3):
        ran=subprocess.run([str(binary),str(tmp_path)],capture_output=True,text=True,timeout=60)
        assert (ran.returncode,ran.stdout,ran.stderr)==(0,EXPECTED,'')
