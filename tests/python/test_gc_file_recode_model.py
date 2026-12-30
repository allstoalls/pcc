"""The exact native transaction rejects a losing linked maker result."""
import os
from pathlib import Path
import pytest
from tests.python.test_gc_file_finalizer import Collected, RUNTIME
from tests.python.owned_runtime_model import Obj


@pytest.mark.parametrize('winner',['detach','close','none'])
def test_native_recode_publication_revalidates_after_maker(tmp_path,winner):
    rt=Collected()
    files=rt.ns
    rt.ns=rt.layers
    rt.load_selected(RUNTIME/'py_file_layers.py',{'_use_library_text','_give','_newline_object'},('_',))
    layers=rt.ns
    rt.ns=files
    fd,(upper,base,raw)=rt.text_over_buffer_over_raw(tmp_path/'file')
    rt.ns['pcc_file_forget']=layers['pcc_file_forget']=lambda _:None
    layers['pcc_file_linked_function']=lambda _:Obj('maker',None)
    layers['py_file_getattr']=lambda obj,name:rt.string('w')
    wrapper=Obj('text-wrapper',base) # the private maker's non-closing candidate
    detached=[]
    def maker(*_):
        if winner=='detach':
            detached.append(layers['_detach'](upper))
            assert detached[0] == base
        elif winner=='close':
            files['py_file_close_checked'](upper)
        return wrapper
    layers['py_obj_call']=maker
    layers['_newline_object']=lambda _:rt.none
    meta=rt.read(upper,32)
    result=layers['_use_library_text'](upper,meta,meta,rt.string('utf-8'),rt.string('strict'))
    if winner=='detach':
        assert result==-1 and rt.read(upper,32)&layers['_DETACHED']
        assert rt.read(upper,56) is None and rt.closed_descriptors==[]
        assert os.fstat(fd)
        rt.close(fd)
    elif winner=='close':
        assert result==-1 and rt.read(upper,24)==1
        assert rt.read(upper,56)==base and rt.closed_descriptors==[fd]
        with pytest.raises(OSError):
            os.fstat(fd)
    else:
        assert result==0 and rt.read(upper,32)&layers['_LIBRARY_TEXT']
        assert rt.read(upper,56)==wrapper and rt.read(upper,16) is None
        assert rt.closed_descriptors==[] and os.fstat(fd)
        rt.close(fd)
