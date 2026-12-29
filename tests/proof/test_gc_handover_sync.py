"""Recheck the actual block-transfer/collection ownership source cut."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_handover_sync as extract

PROOF=Path(extract.__file__).parent


def test_current_projection():
    assert extract.translate()==(PROOF/"gc_handover_sync_source.py").read_text()


@pytest.mark.parametrize("file,old,new",[
    ("freestanding_gc_backend0_collector.py",
     'atomic_load_i32(collecting_slot, 0, "acquire")',
     'load_i32(collecting_slot, 0)'),
    ("freestanding_gc_backend0_incremental.py",
     'atomic_store_i32(global_addr("pcc_gc_full_handover_active"), 0, 1, "release")',
     'atomic_store_i32(global_addr("pcc_gc_full_handover_active"), 0, 0, "release")'),
    ("freestanding_gc_tracking.py",
     'block = null()\n    while ptr_is_null(block) == 0:',
     'block = global_load_ptr("pcc_gc_young_handover_blocks")\n    while ptr_is_null(block) == 0:'),
    ("freestanding_gc_tracking.py",
     'if atomic_load_i32(global_addr("pcc_gc_full_handover_active"), 0, "acquire") == 0:',
     'if atomic_load_i32(global_addr("pcc_gc_full_handover_active"), 0, "acquire") != 0:'),
    ("freestanding_gc_tracking.py", "_HANDOVER_COUNT: i64 = 8", "_HANDOVER_COUNT: i64 = 16"),
])
def test_changed_protocol_rejected(tmp_path,file,old,new):
    for p in extract.ROOT.glob("*.py"):
        if p.name!=file:
            (tmp_path/p.name).symlink_to(p)
    text=(extract.ROOT/file).read_text()
    assert old in text
    (tmp_path/file).write_text(text.replace(old,new,1))
    with pytest.raises(ValueError,match="unsupported handover|changed handover"):
        extract.translate(tmp_path)


def test_independent_certificate(tmp_path):
    cert=tmp_path/"gc-handover-sync.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_handover_sync.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],
                              capture_output=True,text=True,timeout=180)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_actual_aarch64_admission_flag_ordering(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from pcc.backend.self_backend_dispatch import emit_self_asm
    from pcc.tools.ir_to_obj import emit_object
    triple="aarch64-unknown-linux-gnu"
    for module,entry in (("freestanding_gc_backend0_collector","pcc_gc_backend0_collect_impl"),
                         ("freestanding_gc_backend0_incremental","pcc_gc_backend0_full_concurrent_batch")):
        ir=tmp_path/(module+".ll")
        compile_python(str(extract.ROOT/(module+".py")),str(ir),
                       emit_llvm_only=True,python_library=True,backend="self",target_triple=triple)
        text=ir.read_text()
        assembly=emit_self_asm(text)
        obj=emit_object(text,target_triple=triple)
        assert obj[:4]==b"\x7fELF" and int.from_bytes(obj[18:20],"little")==183
        fn=assembly.split("\n"+entry+":\n",1)[1].split("\n.globl ",1)[0]
        assert "ldar " in fn
        if module.endswith("collector"):
            assert "stlr " in fn
