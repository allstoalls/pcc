"""The actual whole-census root components share the same stopped view."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import (extract,extract_materialized_census,
    extract_native_root_thread_snapshot,extract_continuation_root_cache)

PROOF=Path(extract.__file__).parent


def test_actual_whole_root_source_projections():
    assert extract_materialized_census.translate()==(PROOF/"materialized_census_source.py").read_text()
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    extract_native_root_thread_snapshot.validate()
    assert extract_continuation_root_cache.translate()==(PROOF/"continuation_root_cache_source.py").read_text()


def test_independent_whole_root_recompute(tmp_path):
    cert=tmp_path/"whole-root-snapshot.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_whole_root_recompute.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
