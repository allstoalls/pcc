"""Combine real candidate footprint and ordinary root-history contracts."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_core_slot_slices
from tests.proof.test_gc_history_snapshot_bridge import test_actual_root_roster_sources as root_sources

PROOF=Path(extract.__file__).parent


def test_quiet_history_and_roster_sources():
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()
    root_sources()


def test_independent_quiet_history_roster(tmp_path):
    cert=tmp_path/"quiet-history-roster.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_quiet_history_roster.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_independent_mixed_hold_and_allocated_roster(tmp_path):
    cert=tmp_path/"mixed-hold-roster.cert"
    for command in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_mixed_hold_input.py"),
         str(PROOF/"gc_mixed_roster_bounds.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_independent_mixed_marker_path(tmp_path):
    cert=tmp_path/"mixed-marker-path.cert"
    for command in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_mixed_marker_path.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_independent_actual_marker_to_mixed_hold(tmp_path):
    cert=tmp_path/"marker-to-mixed-hold.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_marker_to_mixed_hold.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
