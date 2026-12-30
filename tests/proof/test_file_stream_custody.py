from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_file_stream_custody as source


def test_source_current():
    assert source.translate()==Path('pcc/proof/file_stream_custody_source.py').read_text()


@pytest.mark.parametrize('file,old,new',[
    ('py_file_layers.py','store_ptr(out, _STREAM, null())\n    store_i32(out, _CLOSED, 1)','store_ptr(out, _STREAM, load_ptr(file, _STREAM))\n    store_i32(out, _CLOSED, load_i32(file, _CLOSED))'),
    ('py_file_layers.py','store_ptr(made, _STREAM, load_ptr(file, _STREAM))','pass'),
    ('py_file_layers.py','and _native_layer_open_locked(lower) != 0','and True'),
    ('py_file_layers.py','pcc_gc_store_ptr(file, _lower_slot(file), null())\n        accepted = 1','accepted = 1'),
    ('py_file.py','    py_incref(lower)\n    standard: int =','    standard: int ='),
    ('py_file.py','        store_ptr(file, 16, null())\n    pcc_py_gc_minor_graph_unlock()','        pass\n    pcc_py_gc_minor_graph_unlock()'),
])
def test_changed_source_rejected(tmp_path,file,old,new):
    for name in source.PINS:shutil.copy2(source.ROOT/name,tmp_path/name)
    p=tmp_path/file;s=p.read_text();assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)


def test_independent(tmp_path):
    certificate=tmp_path/'file-custody.cert'
    subprocess.run([sys.executable,'-m','pcc.proof','export',str(certificate),
                    'pcc/proof/file_stream_custody.py','pcc/proof/file_retirement.py',
                    'pcc/proof/graph_lease.py'],check=True)
    subprocess.run([sys.executable,'-m','pcc.proof.recheck',str(certificate)],check=True)
