"""Immortal graph projection and physical/ghost header correspondence."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_immortal_shadow as source
from pcc.proof import extract_immortal_admission as admission

PROOF=Path(source.__file__).parent


def test_actual_immortal_paths():
    assert source.translate()==(PROOF/"gc_immortal_shadow_source.py").read_text()
    assert admission.translate()==(PROOF/"immortal_admission_source.py").read_text()


@pytest.mark.parametrize("file,old,new",[
    ("py_obj.py","if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:",
     "if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:"),
    ("freestanding_gc_sweep_slots.py","store_ptr(slot, 0, null())","store_ptr(slot, 0, child)"),
    ("py_substrate.py",'define_global_header("py_none_storage", 1, 0, PY_FLAG_IMMORTAL)',
     'define_global_header("py_none_storage", 1, 0, 0)'),
])
def test_changed_source_rejected(tmp_path,file,old,new):
    for filename in {*source.FILES,"py_abi_constants.py","py_substrate.py"}:
        shutil.copy2(source.ROOT/filename,tmp_path/filename)
    p=tmp_path/file
    s=p.read_text()
    assert old in s
    # Restrict the first mutation to the admitted retain helper, not some
    # unrelated earlier reader that uses similar flags.
    if file=="py_obj.py":
        i=s.index("def pcc_gc_retain_alone(")
        s=s[:i]+s[i:].replace(old,new,1)
    else:
        s=s.replace(old,new,1)
    p.write_text(s)
    with pytest.raises(ValueError):
        source.translate(tmp_path)


def test_independent_immortal_representation(tmp_path):
    cert=tmp_path/"immortal-shadow.cert"
    modules=["gc_counted_target_physical_safety.py","gc_immortal_counted_admission.py",
             "gc_immortal_initial_shadow.py","gc_immortal_shadow_storage.py","gc_immortal_real_clear.py","gc_immortal_shadow_mutator.py","gc_immortal_physical_survivors.py"]
    for command in (["-m","pcc.proof","export",str(cert),*[str(PROOF/n) for n in modules]],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
