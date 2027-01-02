"""Actual dictionary metadata preserves the stopped queue and count cut."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_gc_dict_clear_metadata

PROOF=Path(__file__).resolve().parents[2]/'pcc/proof'


def test_actual_dict_metadata_source():
    assert extract_gc_dict_clear_metadata.translate()==(PROOF/'gc_dict_clear_metadata_source.py').read_text()


def test_independent_dict_stopped_metadata_cut(tmp_path):
    certificate=tmp_path/'dict-stopped-metadata-cut.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_dict_stopped_metadata_cut.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
