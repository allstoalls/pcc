"""Actual owned-field clear may transfer its last credit into the FIFO."""
from pathlib import Path
import ast
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_deferred_clear_branch as extract
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent


def test_source_selected_clear_route():
    assert extract.translate()==(PROOF/'gc_deferred_clear_branch_source.py').read_text()


@pytest.mark.parametrize("name,old,new,error",[
    ("freestanding_gc_sweep_slots.py", "if role != 1:", "if role != 2:", "pcc_gc_cycle_clear_slot"),
    ("py_obj.py", "if pre_rc == 1 and _defer_collector_last_owner(o) != 0:",
        "if pre_rc != 1 and _defer_collector_last_owner(o) != 0:", "_py_decref_checked_tail"),
])
def test_source_rejects_changed_owned_last_drop_gate(tmp_path,name,old,new,error):
    for path in Path(extract.ROOT).glob('*.py'):
        target=tmp_path/path.name
        if path.name!=name:
            target.symlink_to(path.resolve())
            continue
        source=path.read_text()
        node=function(ast.parse(source),error)
        lines=source.splitlines(keepends=True)
        region=''.join(lines[node.lineno-1:node.end_lineno])
        assert region.count(old)==1
        target.write_text(''.join(lines[:node.lineno-1])+region.replace(old,new)+''.join(lines[node.end_lineno:]))
    with pytest.raises(ValueError,match="unsupported deferred clear route: "+error):
        extract.translate(tmp_path)


def test_independent_actual_deferred_clear_transfer(tmp_path):
    cert=tmp_path/"deferred-clear.cert"
    paths=[str(PROOF/name) for name in ("gc_deferred_clear_branch_source.py","gc_clear_owned_slot_observation.py","gc_deferred_clear_transfer.py")]
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),*paths],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
