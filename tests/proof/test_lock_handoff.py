"""Source, independent kernel, and negative controls for lock transfer."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

from pcc.proof import extract_lock_handoff as handoff
from pcc.proof import extract_shard_scopes as scopes

PROOF = Path(handoff.__file__).parent


def test_current_handoff_sources():
    assert (PROOF / "lock_handoff_source.py").read_text() == handoff.translate()
    assert (PROOF / "shard_scopes_source.py").read_text() == scopes.translate()


@pytest.mark.parametrize("file,old,new", [
    ("freestanding_gc_tracking.py", "prefix = prefix - 1", "prefix = prefix - 2"),
    ("freestanding_gc_tracking.py", "pcc_thread_no_park_exit()\n\n\n@c_abi_export(\"pcc_gc_default",
     "pcc_thread_safepoint()\n\n\n@c_abi_export(\"pcc_gc_default"),
    ("freestanding_thread_kernel_pthread.py", "_GRAPH_READY_OWNER: i64 = 1", "_GRAPH_READY_OWNER: i64 = 2"),
    ("freestanding_thread_kernel_pthread.py",
     "atomic_store_i32(lock_word, 0, 0, \"release\")\n    mutex = ptr_add(successor",
     "atomic_store_i32(lock_word, 0, 1, \"release\")\n    mutex = ptr_add(successor"),
])
def test_invalid_lock_transfers_rejected(tmp_path, file, old, new):
    for name in handoff.FILES:
        shutil.copy2(handoff.ROOT / name, tmp_path / name)
    path = tmp_path / file
    source = path.read_text()
    assert old in source
    path.write_text(source.replace(old, new))
    with pytest.raises(ValueError):
        handoff.translate(tmp_path)


def test_wrong_shard_release_rejected(tmp_path):
    for path in scopes.ROOT.glob("*.py"):
        shutil.copy2(path, tmp_path / path.name)
    path = tmp_path / "freestanding_gc_backend0_incremental.py"
    original = path.read_text()
    assert "pcc_gc_tracked_shard_unlock(shard)" in original
    path.write_text(original.replace("pcc_gc_tracked_shard_unlock(shard)",
                                     "pcc_gc_tracked_shard_unlock(shard + 1)", 1))
    with pytest.raises(ValueError):
        scopes.translate(tmp_path)


def test_handoff_kernel_and_independent_recheck(tmp_path):
    cert = tmp_path / "handoff.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "lock_handoff.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=300)
        assert result.returncode == 0, (result.stdout, result.stderr)
