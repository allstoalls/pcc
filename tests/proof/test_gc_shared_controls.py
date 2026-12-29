"""Atomic shared phase/control source census and checked transitions."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_shared_controls as projection

PROOF=Path(projection.__file__).parent


def test_shared_control_projection():
    assert (PROOF/"gc_shared_controls_source.py").read_text()==projection.translate()


@pytest.mark.parametrize("file,old,new",[
    ("freestanding_gc_backend0_incremental.py",'atomic_store_i32(global_addr("pcc_gc_full_phase"), 0, _PHASE_BUILD, "release")',
     'store_i32(global_addr("pcc_gc_full_phase"), 0, _PHASE_BUILD)'),
    ("freestanding_gc_backend0_incremental.py",'atomic_rmw_i64("xchg", slot, 0, microseconds, "acq_rel")',
     'atomic_load_i64(slot, 0, "acquire")'),
    ("freestanding_gc_backend0_incremental.py",'atomic_load_i64(global_addr("pcc_gc_full_cycles"), 0, "relaxed")',
     'load_i64(global_addr("pcc_gc_full_cycles"), 0)'),
    ("freestanding_gc_control.py",'atomic_store_i32(global_addr("py_gc_enabled"), 0, 0, "release")',
     'store_i32(global_addr("py_gc_enabled"), 0, 0)'),
    ("freestanding_gc_control.py",'atomic_store_i32(global_addr("py_gc_threshold0"), 0, gen0, "release")',
     'store_i32(global_addr("py_gc_threshold0"), 0, gen0)'),
])
def test_wrong_control_source_refused(tmp_path,file,old,new):
    for name in (*projection.FILES,"freestanding_gc_state.py"):
        shutil.copy2(projection.ROOT/name,tmp_path/name)
    p=tmp_path/file
    s=p.read_text();assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_independent_shared_controls_certificate(tmp_path):
    cert=tmp_path/"shared-controls.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_shared_controls.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=300)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_aarch64_control_word_load_store_and_exchange(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from pcc.backend.self_backend_dispatch import emit_self_asm
    from pcc.tools.ir_to_obj import emit_object
    triple="aarch64-unknown-linux-gnu"
    for module in ("freestanding_gc_control","freestanding_gc_backend0_incremental"):
        ir=tmp_path/(module+".ll")
        compile_python(str(projection.ROOT/(module+".py")),str(ir),emit_llvm_only=True,
                       python_library=True,backend="self",target_triple=triple)
        text=ir.read_text();assembly=emit_self_asm(text)
        obj=emit_object(text,target_triple=triple)
        assert obj[:4]==b"\x7fELF" and int.from_bytes(obj[18:20],"little")==183
        if module=="freestanding_gc_control":
            assert "ldar " in assembly and "stlr " in assembly
        else:
            fn=assembly.split("\npcc_gc_backend0_full_set_slice_us:\n",1)[1].split("\n.globl ",1)[0]
            assert "ldar " in fn
            assert "swp" in fn or ("ldaxr " in fn and "stlxr " in fn)
