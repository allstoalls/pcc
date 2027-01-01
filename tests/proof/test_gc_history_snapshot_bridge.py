"""The stopped root roster supplies liveness to a successive GC snapshot."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_native_root_thread_snapshot,extract_continuation_root_cache

PROOF=Path(extract.__file__).parent


def test_actual_root_roster_sources():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    extract_native_root_thread_snapshot.validate()
    assert extract_continuation_root_cache.translate()==(PROOF/"continuation_root_cache_source.py").read_text()


def test_independent_history_snapshot_bridge(tmp_path):
    cert=tmp_path/"history-snapshot-bridge.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_history_snapshot_bridge.py"),str(PROOF/"gc_actual_root_roster_live.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
