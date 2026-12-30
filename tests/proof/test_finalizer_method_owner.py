from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_finalizer_method_owner as source


def test_source_current():
    assert source.translate()==Path('pcc/proof/finalizer_method_owner_source.py').read_text()


@pytest.mark.parametrize('file,old,new',[
    ('py_dunder.py','    pcc_py_gc_minor_graph_lock()\n    flags = atomic_load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, "acquire")',
     '    flags = atomic_load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, "acquire")'),
    ('py_dunder.py','        py_incref(shown)\n    prior: int =','        pass\n    prior: int ='),
    ('py_dunder.py','    _finalizer_owner_enter(finalizer_owner)\n    pcc_py_gc_minor_graph_unlock()',
     '    pcc_py_gc_minor_graph_unlock()\n    _finalizer_owner_enter(finalizer_owner)'),
    ('py_dunder.py','    atomic_rmw_i32("and", value, PYOBJECTHEADER_FLAGS_OFFSET, ~524288, "acq_rel")',
     '    store_i32(value, PYOBJECTHEADER_FLAGS_OFFSET, 0)'),
    ('py_class.py','    pcc_py_gc_minor_graph_lock()\n    displaced = py_dict_get(attrs, key)','    displaced = py_dict_get(attrs, key)'),
])
def test_source_rejects_changed_boundary(tmp_path,file,old,new):
    for name in source.PINS:shutil.copy2(source.ROOT/name,tmp_path/name)
    shutil.copy2(source.ROOT/'py_abi_constants.py',tmp_path/'py_abi_constants.py')
    p=tmp_path/file;s=p.read_text();assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)


def test_independent(tmp_path):
    cert=tmp_path/'finalizer-method-owner.cert'
    subprocess.run([sys.executable,'-m','pcc.proof','export',str(cert),
                    'pcc/proof/finalizer_method_owner.py','pcc/proof/graph_lease.py',
                    'pcc/proof/late_finalizers.py'],check=True)
    subprocess.run([sys.executable,'-m','pcc.proof.recheck',str(cert)],check=True)
