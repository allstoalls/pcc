"""Actual nested release/restoration and independent proof of depth tokens."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_table_callback_handoff as extraction

PROOF = Path(extraction.__file__).parent


def test_source_is_current():
    assert (PROOF / "table_callback_handoff_source.py").read_text() == extraction.translate()


@pytest.mark.parametrize("file,old,new", [
    ("freestanding_gc_tracking.py", "while released < depth:", "while released + 1 < depth:"),
    ("freestanding_gc_tracking.py", "while acquired < depth:\n        pcc_gc_default_table_lock()",
     "while acquired + 1 < depth:\n        pcc_gc_default_table_lock()"),
    ("freestanding_gc_backend0_collector.py", "pcc_gc_default_table_reacquire_held(table_depth)",
     "pcc_gc_default_table_reacquire_held(1)"),
    ("freestanding_thread_kernel_pthread.py", "while released < depth:", "while released + 1 < depth:"),
    ("freestanding_thread_kernel_pthread.py",
     "load_i64(record, _THREAD_RELEASED_DEPTH) - depth",
     "load_i64(record, _THREAD_RELEASED_DEPTH) - 1"),
])
def test_wrong_depth_or_restore_is_rejected(tmp_path, file, old, new):
    for name in ("freestanding_gc_tracking.py", "freestanding_thread_kernel_pthread.py",
                 "freestanding_gc_backend0_collector.py"):
        shutil.copy2(extraction.ROOT / name, tmp_path / name)
    path = tmp_path / file
    s = path.read_text()
    assert old in s
    path.write_text(s.replace(old, new, 1))
    with pytest.raises(ValueError):
        extraction.translate(tmp_path)


def test_kernel_independent_recheck(tmp_path):
    cert = tmp_path / "callback-depth.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "table_callback_handoff.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=300)
        assert result.returncode == 0, (result.stdout, result.stderr)
