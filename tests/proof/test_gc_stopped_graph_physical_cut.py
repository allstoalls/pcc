"""Exact actual stopped candidate/exterior Reads and derived physical graph."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_core_slot_slices

PROOF=Path(__file__).resolve().parents[2]/'pcc/proof'


def test_source_visitor_contract():
    assert extract_core_slot_slices.translate()==(PROOF/'core_slot_slices_source.py').read_text()


def test_independent_actual_graph_physical_cut(tmp_path):
    certificate=tmp_path/'actual-graph-physical-cut.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_stopped_graph_physical_cut.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
