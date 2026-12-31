from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_numeric_initializer_lease as source


def test_source_current():
    assert source.translate()==Path('pcc/proof/numeric_initializer_lease_source.py').read_text()


@pytest.mark.parametrize('file,old,new',[
    ('py_class_special.py','    guarded: int = 0\n    if pcc_gc_counts_alone() == 0:','    guarded: int = 0\n    if False:'),
    ('py_class_special.py','        pcc_gc_store_root(slot, function)\n        usable = 1','        usable = 1'),
    ('py_class_special.py','    if guarded != 0:\n        pcc_py_gc_minor_graph_unlock()\n    return usable','    return usable'),
    ('py_class.py','    pcc_py_gc_minor_graph_lock()\n    displaced = py_dict_get(attrs, key)','    displaced = py_dict_get(attrs, key)'),
])
def test_changed_source_rejected(tmp_path,file,old,new):
    for name in source.PINS:shutil.copy2(source.ROOT/name,tmp_path/name)
    p=tmp_path/file;s=p.read_text();assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)


def test_independent(tmp_path):
    cert=tmp_path/'numeric-init-lease.cert'
    subprocess.run([sys.executable,'-m','pcc.proof','export',str(cert),
                    'pcc/proof/numeric_initializer_lease.py','pcc/proof/numeric_constructor_roots.py',
                    'pcc/proof/graph_lease.py'],check=True)
    subprocess.run([sys.executable,'-m','pcc.proof.recheck',str(cert)],check=True)
