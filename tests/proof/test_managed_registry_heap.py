"""The registry-to-heap and cell-lifetime composition must recheck."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_managed_pointer_insert, extract_managed_pointer_remove
from pcc.proof import extract_gc_cell_lifecycle, extract_managed_provenance

PROOF=Path(extract_gc_cell_lifecycle.__file__).parent

def test_source_projections():
    for extract,name in (
        (extract_managed_pointer_insert,"managed_pointer_insert_source.py"),
        (extract_managed_pointer_remove,"managed_pointer_remove_source.py"),
        (extract_managed_provenance,"managed_provenance_source.py"),
        (extract_gc_cell_lifecycle,"gc_cell_lifecycle_source.py"),
    ):
        assert extract.translate()==(PROOF/name).read_text()

def test_independent_registry_heap_and_cell_certificate(tmp_path):
    cert=tmp_path/"registry-heap.cert"
    modules=[str(PROOF/name) for name in ("managed_registry_heap.py","gc_cell_lifecycle.py",
        "gc_cell_storage_invariant.py","gc_cell_positive_live.py")]
    for command in (["-m","pcc.proof","export",str(cert),*modules],
                    ["-m","pcc.proof.recheck",str(cert)]):
        run=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=360)
        assert run.returncode==0,(run.stdout,run.stderr)
