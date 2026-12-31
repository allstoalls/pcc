"""Actual FILE admission, deferred retirement, and source-frame cleanup."""
import os
import pytest
from tests.python.test_gc_file_finalizer import Collected
from tests.python.test_owned_fdopen_provider import POSIX_HOST
from tests.python.owned_runtime_model import Obj

pytestmark=POSIX_HOST

def lease(runtime):
    slots=runtime.alloc(24)
    runtime.ns["memset"](slots,0,24)
    return slots

@pytest.mark.parametrize("depth",[1,2])
def test_finalizer_does_not_close_active_lower(tmp_path,depth):
    runtime=Collected()
    fd,files=runtime.text_over_buffer_over_raw(tmp_path/"file")
    file=files[depth]
    # Use counted root writes for the actual admission bodies.
    runtime.ns["pcc_gc_store_root"]=lambda slot,value:runtime.store_owned(None,slot,value)
    first,second,denied=lease(runtime),lease(runtime),lease(runtime)
    before=runtime.read(file,0)
    try:
        assert runtime.ns["_file_io_enter"](file,first)==0
        assert runtime.ns["_file_io_enter"](file,second)==0
        assert runtime.read(file,80)==2 and runtime.read(file,0)==before+2
        runtime.finalize([files[0]])
        assert runtime.read(file,84)==1 and runtime.read(file,24)==0
        assert runtime.closed_descriptors==[] and os.fstat(fd)
        assert runtime.ns["_file_io_enter"](file,denied)==-1
        runtime.ns["_file_io_leave"](denied)
        assert runtime.read(file,80)==2 and runtime.error is not None
        runtime.error=None
        runtime.ns["_file_io_leave"](first)
        assert runtime.read(file,80)==1 and runtime.closed_descriptors==[]
        error=Obj("exception",(3,"keep this error"))
        runtime.error=error
        runtime.ns["_file_io_leave"](second)
        assert runtime.error is error
        assert runtime.read(file,80)==0 and runtime.read(file,84)==0
        assert runtime.read(file,24)==1 and runtime.read(file,0)==before
        assert runtime.closed_descriptors==[fd]
        runtime.error=None
        runtime.finalize(files)
        assert runtime.closed_descriptors==[fd]
    finally:
        if fd not in runtime.closed_descriptors:
            os.close(fd)

def test_partial_admission_rollback_uses_original_slots(tmp_path):
    runtime=Collected()
    fd,files=runtime.text_over_buffer_over_raw(tmp_path/"file")
    top,buffer,raw=files
    runtime.ns["pcc_gc_store_root"]=lambda slot,value:runtime.store_owned(None,slot,value)
    branch,partial=lease(runtime),lease(runtime)
    try:
        assert runtime.ns["_file_io_enter"](raw,branch)==0
        runtime.finalize([buffer])
        assert runtime.read(raw,84)==1
        # Parent and intermediate slot are admitted, then pending raw denies.
        assert runtime.ns["_file_io_enter"](top,partial)==-1
        assert [runtime.read(x,80) for x in files]==[1,1,1]
        runtime.ns["_file_io_leave"](partial)
        assert [runtime.read(x,80) for x in files]==[0,0,1]
        assert runtime.closed_descriptors==[] and os.fstat(fd)
        runtime.error=None
        runtime.ns["_file_io_leave"](branch)
        assert runtime.closed_descriptors==[fd]
    finally:
        if fd not in runtime.closed_descriptors:
            os.close(fd)

def test_admitted_snapshot_survives_edge_change(tmp_path):
    runtime=Collected()
    fd,files=runtime.text_over_buffer_over_raw(tmp_path/"file")
    top,buffer,raw=files
    runtime.ns["pcc_gc_store_root"]=lambda slot,value:runtime.store_owned(None,slot,value)
    slots=lease(runtime)
    try:
        assert runtime.ns["_file_io_enter"](top,slots)==0
        assert [runtime.read(x,80) for x in files]==[1,1,1]
        # The returned layer/input may have its own counted owner. Change the
        # top's graph edge after admission; leave must not follow this edge.
        runtime.store_owned(top,runtime.ptr_add(top,56),None)
        runtime.ns["_file_io_leave"](slots)
        assert [runtime.read(x,80) for x in files]==[0,0,0]
        assert all(runtime.read(slots,i*8) is None for i in range(3))
        runtime.ns["py_file_close_checked"](raw)
        assert runtime.closed_descriptors==[fd]
    finally:
        if fd not in runtime.closed_descriptors:
            os.close(fd)

@pytest.mark.parametrize("case",["overflow","long_chain"])
def test_rejected_admission_rolls_back_prefix(tmp_path,case):
    runtime=Collected()
    fd,files=runtime.text_over_buffer_over_raw(tmp_path/"file")
    top,buffer,raw=files
    runtime.ns["pcc_gc_store_root"]=lambda slot,value:runtime.store_owned(None,slot,value)
    if case=="overflow":
        runtime.write(raw,80,2147483647)
    else:
        # The exported private layer helper can be invoked on raw by a C
        # caller even though the Python property does not expose this shape.
        extra=runtime.layers["pcc_file_layer"](raw)
        assert extra is not None
    slots=lease(runtime)
    try:
        assert runtime.ns["_file_io_enter"](top,slots)==-1
        assert runtime.error is not None
        runtime.ns["_file_io_leave"](slots)
        assert runtime.read(top,80)==0 and runtime.read(buffer,80)==0
        assert runtime.read(raw,80)==(2147483647 if case=="overflow" else 0)
        assert all(runtime.read(slots,i*8) is None for i in range(3))
        assert runtime.closed_descriptors==[] and os.fstat(fd)
        runtime.error=None
        runtime.write(raw,80,0)
        runtime.ns["py_file_close_checked"](top)
        assert runtime.closed_descriptors==[fd]
    finally:
        if fd not in runtime.closed_descriptors:
            os.close(fd)
