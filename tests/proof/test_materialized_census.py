"""Check the full-view census composition and reject changed runtime cut."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_materialized_census as extract

PROOF = Path(extract.__file__).parent


def test_materialized_census_projection():
    assert extract.translate() == (PROOF / "materialized_census_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("added = added + inserted\n        index = index + 1", "added = added + inserted\n        index = index + 2"),
    ("ptr_add(objects, small * 8), large_cap, required", "ptr_add(objects, large_cap * 8), large_cap, required"),
    ("if large != large_cap:", "if large > large_cap:"),
    ("added = added + inserted", "added = added + 1"),
    ("store_ptr(node, _NODE_NEXT, head)", "store_ptr(node, _NODE_NEXT, null())"),
])
def test_changed_full_view_rejected(tmp_path, old, new):
    for name in ("freestanding_gc_tracking.py", "freestanding_gc_index_table.py",
                 "freestanding_allocator.py", "freestanding_gc_state.py"):
        shutil.copy2(extract.RUNTIME / name, tmp_path / name)
    path = tmp_path / "freestanding_gc_tracking.py"
    original = path.read_text()
    assert old in original
    path.write_text(original.replace(old, new))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_materialized_census_certificate(tmp_path):
    cert = tmp_path / "census.cert"
    for args in (["-m", "pcc.proof", "export", str(cert), str(PROOF / "materialized_census.py")],
                 ["-m", "pcc.proof.recheck", str(cert)]):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1], capture_output=True,
                                text=True, timeout=240)
        assert result.returncode == 0, (result.stdout, result.stderr)
