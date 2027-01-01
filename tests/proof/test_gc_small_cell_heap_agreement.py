"""Check the ordinary initialized small-cell publication and return sources."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_gc_cell_lifecycle,extract_raw_birth_header,extract_raw_unregister_lifetime

PROOF=Path(extract_gc_cell_lifecycle.__file__).parent


def test_current_cell_heap_sources():
    for extractor,name in (
        (extract_gc_cell_lifecycle,"gc_cell_lifecycle_source.py"),
        (extract_raw_birth_header,"raw_birth_header_source.py"),
        (extract_raw_unregister_lifetime,"raw_unregister_lifetime_source.py"),
    ):
        assert extractor.translate()==(PROOF/name).read_text()


def test_independent_small_cell_heap_agreement(tmp_path):
    cert=tmp_path/"small-cell-heap-agreement.cert"
    for command in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_small_cell_heap_agreement.py"),str(PROOF/"gc_cell_reuse_heap_identity.py"),str(PROOF/"gc_cell_roster_agreement.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
