"""Real native linked-close reservation bodies over the host descriptor model."""
import os

import pytest

from tests.python.test_gc_file_finalizer import Collected
from tests.python.test_owned_fdopen_provider import POSIX_HOST
from tests.python.test_gc_file_active_io_model import lease
from tests.python.owned_runtime_model import Obj

pytestmark=POSIX_HOST

@pytest.mark.parametrize("busy",[False,True])
@pytest.mark.parametrize("virtual",[False,True])
def test_linked_native_parent_defers_entire_close(tmp_path,busy,virtual):
    rt=Collected()
    fd,(parent,buffer,raw)=rt.text_over_buffer_over_raw(tmp_path/"file")
    wrapper=Obj("text-wrapper",buffer)
    # The prior recode publication test binds the owning lower replacement.
    rt.write(parent,56,wrapper)
    rt.write(parent,16,None)
    rt.write(parent,32,rt.read(parent,32)|rt.ns["_FILE_LIBRARY_TEXT"])
    identity=[1]
    rt.ns["pcc_current_thread_id"]=lambda:77 if virtual else identity[0]
    rt.ns["py_virtual_thread_current_identity"]=lambda:identity[0] if virtual else 0
    refs=[1]
    old_incref,old_decref=rt.incref,rt.decref
    def retain(value):
        if value is wrapper:refs[0]+=1
        else:old_incref(value)
    def release(value):
        if value is wrapper:refs[0]-=1
        else:old_decref(value)
    rt.incref,rt.decref=retain,release
    rt.ns.update(py_incref=retain,py_decref=release,
                 pcc_gc_store_root=lambda slot,v:rt.store_owned(None,slot,v))
    calls=[]
    def foreign(obj,name,*_):
        assert obj is wrapper
        name=rt.raw(name).decode()
        if name=="_native_gc_close":
            calls.append(name)
            return rt.ns["pcc_file_gc_linked_close"](buffer,wrapper)
        assert name=="close"
        calls.append(name)
        assert rt.read(buffer,84)==rt.read(raw,84)==3
        assert rt.read(buffer,88)==rt.read(raw,88)==(-identity[0] if virtual else identity[0])
        assert (rt.read(buffer,80) or 0)==(rt.read(raw,80) or 0)==0
        # An unrelated logical borrower cannot enter even during the
        # unlocked linked callback, but its close-owner can flush/write.
        denied=lease(rt)
        identity[0]=2
        assert rt.ns["_file_io_enter"](raw,denied)==-1
        rt.ns["_file_io_leave"](denied)
        rt.error=None
        identity[0]=1
        assert rt.ns["py_file_write"](buffer,Obj("bytes",b" linked"))==7
        flushed=rt.ns["py_file_flush"](buffer)
        assert flushed is not None
        rt.ns["py_file_close_checked"](buffer)
        return rt.none
    rt.ns["_file_foreign_call"]=foreign
    slots=lease(rt)
    try:
        if busy:
            assert rt.ns["_file_io_enter"](raw,slots)==0
        rt.finalize([parent])
        assert rt.read(parent,24)==1
        if busy:
            assert calls==["_native_gc_close"]
            assert rt.read(buffer,84)==rt.read(raw,84)==2
            assert rt.read(buffer,72) is wrapper and rt.read(raw,72) is wrapper
            assert refs[0]==3 and rt.closed_descriptors==[] and os.fstat(fd)
            rt.ns["_file_io_leave"](slots)
            assert calls==["_native_gc_close","_native_gc_close","close"]
        else:
            assert calls==["_native_gc_close","close"]
        assert rt.read(buffer,84)==rt.read(raw,84)==0
        assert rt.read(buffer,72) is None and rt.read(raw,72) is None
        assert refs[0]==1 and rt.closed_descriptors==[fd]
        assert (tmp_path/"file").read_bytes()==b"kept linked"
        assert rt.error is None
    finally:
        if fd not in rt.closed_descriptors:
            os.close(fd)
