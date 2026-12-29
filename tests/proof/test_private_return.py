"""Verify actual post-verdict private release, including wrong-order mutations."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

from pcc.proof import extract_private_return as projection

PROOF = Path(projection.__file__).parent


def test_private_return_actual_source():
    assert (PROOF / "private_return_source.py").read_text() == projection.translate()


@pytest.mark.parametrize("old,new", [
    ("        tail_table_depth = pcc_gc_default_table_release_held()",
     "        tail_table_depth = 0"),
    ("        tail_world_depth = pcc_thread_world_release_held()",
     "        tail_world_depth = 0"),
    ("        pcc_gc_default_table_reacquire_held(tail_table_depth)",
     "        pcc_gc_default_table_reacquire_held(1)"),
    ("    free(unreachable)\n    # Dropping", "    # Dropping"),
    ("    i = 0\n    while i < survivor_count:\n        collected = collected + _release_survivor(load_ptr(survivors, i * 8), cext_marks, i)",
     "    i = 1\n    while i < survivor_count:\n        collected = collected + _release_survivor(load_ptr(survivors, i * 8), cext_marks, i)"),
])
def test_bad_private_cleanup_rejected(tmp_path, old, new):
    for name in ("freestanding_gc_tracking.py", "freestanding_thread_kernel_pthread.py",
                 "freestanding_gc_backend0_collector.py"):
        shutil.copy2(projection.ROOT / name, tmp_path / name)
    path = tmp_path / "freestanding_gc_backend0_collector.py"
    s = path.read_text()
    assert old in s
    path.write_text(s.replace(old, new, 1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_independent_certificate(tmp_path):
    cert = tmp_path / "private-return.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "private_return.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=300)
        assert result.returncode == 0, (result.stdout,result.stderr)
