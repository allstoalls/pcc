"""The actual collector visitor permits a selected object's grouped backing words."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_cext_slot_visit

PROOF = Path(extract.__file__).parent


def test_current_grouped_visitor_sources():
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    assert extract_cext_slot_visit.translate() == (PROOF / "cext_slot_visit_source.py").read_text()


def test_independent_selected_multi_backing(tmp_path):
    certificate = tmp_path / "selected-multi-backing.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_selected_multi_backing.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
