from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_immortal_admission as source


def test_source_current():
    assert source.translate()==Path('pcc/proof/immortal_admission_source.py').read_text()


@pytest.mark.parametrize('file,old,new',[
    ('freestanding_gc_tracking.py','while (previous & _IMMORTAL) == 0:','while True:'),
    ('freestanding_gc_tracking.py','if observed == previous:','if True:'),
    ('freestanding_gc_tracking.py','if (previous & (_TRACKED | _IMMORTAL)) == 0:','if (previous & _TRACKED) == 0:'),
    ('freestanding_gc_tracking.py','if (flags & (_TRACKED | _IMMORTAL)) != 0:','if (flags & _TRACKED) != 0:'),
    ('py_obj.py','    py_gc_untrack(o)\n    pcc_thread_no_park_exit()','    pcc_thread_no_park_exit()\n    py_gc_untrack(o)'),
    ('freestanding_thread_kernel_pthread.py','if (state & 16777215) != 0:\n        return','if False:\n        return'),
])
def test_reject_changed_source(tmp_path,file,old,new):
    for p in source.ROOT.glob('*.py'):shutil.copyfile(p,tmp_path/p.name)
    p=tmp_path/file;s=p.read_text();assert old in s
    # Only the relevant immutable source function may be modified; the
    # tested copies are never used to run a collector.
    if file=='freestanding_thread_kernel_pthread.py':
        cut=s.index('def pcc_thread_safepoint()')
        s=s[:cut]+s[cut:].replace(old,new,1)
    else:s=s.replace(old,new,1)
    p.write_text(s)
    with pytest.raises(ValueError):source.translate(tmp_path)


def test_independent(tmp_path):
    certificate=tmp_path/'immortal.cert'
    subprocess.run([sys.executable,'-m','pcc.proof','export',str(certificate),
                    'pcc/proof/immortal_admission.py'],check=True)
    subprocess.run([sys.executable,'-m','pcc.proof.recheck',str(certificate)],check=True)
