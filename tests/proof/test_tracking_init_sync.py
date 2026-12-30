"""Source-bound once-only mode publication at the all-shard lease."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_tracking_init_sync as extract

PROOF=Path(extract.__file__).parent

def test_current_projection():
    assert extract.translate()==(PROOF/"tracking_init_sync_source.py").read_text()

@pytest.mark.parametrize("file,old,new",[
    ("freestanding_gc_tracking.py",
     'atomic_store_i32(global_addr("pcc_gc_tracking_young_bit"), 0, 131072, "release")',
     'store_i32(global_addr("pcc_gc_tracking_young_bit"), 0, 131072)'),
    ("freestanding_gc_tracking.py",
     '        pcc_gc_default_table_unlock()\n        return\n    atomic_store_i32(global_addr("pcc_gc_tracking_materialized"), 0, 1, "release")',
     '        pass\n    atomic_store_i32(global_addr("pcc_gc_tracking_materialized"), 0, 1, "release")'),
    ("freestanding_gc_permanent.py",
     'atomic_load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0, "acquire")',
     'load_i32(global_addr("pcc_gc_tracking_flag_mode"), 0)'),
])
def test_bad_init_protocol_rejected(tmp_path,file,old,new):
    for p in extract.ROOT.glob("*.py"):
        if p.name!=file:
            (tmp_path/p.name).symlink_to(p)
    text=(extract.ROOT/file).read_text()
    assert old in text
    (tmp_path/file).write_text(text.replace(old,new,1))
    with pytest.raises(ValueError,match="unsupported tracking"):
        extract.translate(tmp_path)

def test_certificate(tmp_path):
    cert=tmp_path/"tracking-init.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"tracking_init_sync.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=600)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_actual_aarch64_tracking_mode_publication(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from pcc.backend.self_backend_dispatch import emit_self_asm
    from pcc.tools.ir_to_obj import emit_object
    triple="aarch64-unknown-linux-gnu"
    ir=tmp_path/"track.ll"
    compile_python(str(extract.ROOT/"freestanding_gc_tracking.py"),str(ir),
                   emit_llvm_only=True,python_library=True,backend="self",target_triple=triple)
    text=ir.read_text();assembly=emit_self_asm(text)
    obj=emit_object(text,target_triple=triple)
    assert obj[:4]==b"\x7fELF" and int.from_bytes(obj[18:20],"little")==183
    fn=assembly.split("\npcc_gc_tracking_enter_flag_mode:\n",1)[1].split("\n.globl ",1)[0]
    assert fn.count("ldar ")>=2 and fn.count("stlr ")>=2
