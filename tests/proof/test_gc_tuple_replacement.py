"""Check source binding, production event ordering and independent certificate."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from pcc.proof import extract_gc_tuple_replacement as extract
from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import load_functions


def test_source_current():
    assert extract.translate()==Path('pcc/proof/gc_tuple_replacement_source.py').read_text()


@pytest.mark.parametrize('file,before,after',[
    ('py_tuple.py','        py_decref(displaced)\n\n\n@c_abi_export("py_tuple_get")','        pass\n\n\n@c_abi_export("py_tuple_get")'),
    ('py_capi_collections_runtime.py','or pcc_capi_refcnt(obj) != 1',''),
    ('py_capi_collections_runtime.py','        py_decref(value)\n        _raise_collection(7, cstr("tuple index out of range"))','        _raise_collection(7, cstr("tuple index out of range"))'),
])
def test_mutation_rejected(tmp_path,file,before,after):
    for f in extract.ROOT.glob('*.py'):
        shutil.copyfile(f,tmp_path/f.name)
    target=tmp_path/file; source=target.read_text(); assert before in source
    target.write_text(source.replace(before,after,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_actual_store_registers_before_displaced_owner_release():
    owner=4096; old=8192; new=12288; slot=owner+abi.PYTUPLEOBJECT_ITEMS_OFFSET
    words={slot:old, owner+abi.PYTUPLEOBJECT_LEN_OFFSET:1,
           new+abi.PYOBJECTHEADER_TYPE_TAG_OFFSET:abi.PY_TYPE_LIST}
    events=[]
    def read32(p,o):
        if isinstance(p,str): return int(p=='pcc_gc_config_initialized')
        return words.get(p+o,0)
    def put(p,o,v):
        events.append(('publish',v)); words[p+o]=v
    def track(p):
        events.append(('track',p)); words[p+abi.PYOBJECTHEADER_FLAGS_OFFSET]=abi.PY_FLAG_GC_TRACKED
    ns=dict(null=lambda:0,global_addr=lambda n:n,ptr_is_null=lambda p: not p,
            ptr_add=lambda p,o:p+o,is_tagged_int=lambda p:p&1,
            _ptr_can_have_header=lambda p:p==new,load_i32=read32,
            load_i64=lambda p,o:words.get(p+o,0),load_ptr=lambda p,o:words.get(p+o,0),
            store_ptr=put,py_incref=lambda p:events.append(('retain',p)),
            py_decref=lambda p:events.append(('drop',p)),py_gc_track=track)
    load_functions(extract.ROOT/'py_tuple.py',{'py_tuple_set_item'},ns)
    ns['py_tuple_set_item'](owner,0,new)
    assert events==[('retain',new),('publish',new),('track',owner),('drop',old)]


def test_independent(tmp_path):
    cert=tmp_path/'tuple-replace.cert'
    subprocess.run([sys.executable,'-m','pcc.proof','export',str(cert),
                    'pcc/proof/gc_tuple_replacement.py'],check=True)
    subprocess.run([sys.executable,'-m','pcc.proof.recheck',str(cert)],check=True)
