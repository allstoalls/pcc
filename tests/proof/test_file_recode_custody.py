from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_file_recode_custody as source


def test_source_current():
    assert source.translate()==Path('pcc/proof/file_recode_custody_source.py').read_text()


@pytest.mark.parametrize('name,old,new', [
    ('runtime/py/py_file_layers.py',
     'and ptr_eq(load_ptr(file, _STREAM), stream) != 0',
     'and True'),
    ('runtime/py/py_file_layers.py',
     'and ptr_eq(pcc_gc_load_ptr(file, _lower_slot(file)), lower) != 0',
     'and True'),
    ('runtime/py/py_file_layers.py',
     'py_tuple_set_item(arguments, 0, lower)\n    _give(arguments, 1,',
     '_give(arguments, 0, lower)\n    _give(arguments, 1,'),
    ('runtime/py/py_file.py',
     'foreign: int = _file_foreign(file)',
     'foreign: int = 0'),
    ('stdlib/_io.py',
     'text._native_close_owner = True',
     'text._native_close_owner = False'),
    ('stdlib/_io.py',
     'if not self._native_close_owner:',
     'if True:'),
])
def test_changed_source_rejected(tmp_path,name,old,new):
    for file in source.PINS:
        target=tmp_path/file;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source.ROOT/file,target)
    target=tmp_path/name;s=target.read_text()
    assert old in s
    target.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        source.translate(tmp_path)


def test_independent(tmp_path):
    cert=tmp_path/'file-recode.cert'
    subprocess.run([sys.executable,'-m','pcc.proof','export',str(cert),
                    'pcc/proof/file_recode_custody.py','pcc/proof/file_retirement.py',
                    'pcc/proof/file_stream_custody.py','pcc/proof/file_blocking_roots.py'],check=True)
    subprocess.run([sys.executable,'-m','pcc.proof.recheck',str(cert)],check=True)
