from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_gc_worker_admission as source


def test_source_current():
    assert source.translate() == Path("pcc/proof/gc_worker_admission_source.py").read_text()


@pytest.mark.parametrize("file,before,after", [
    ("freestanding_gc_backend0_incremental.py",
     'and atomic_load_i32(global_addr("pcc_gc_full_concurrent"), 0, "acquire") > 0\n            and atomic_load_i32(global_addr("pcc_gc_full_worker"), 0, "acquire") == 0',
     'and atomic_load_i32(global_addr("pcc_gc_full_worker"), 0, "acquire") == 0'),
    ("freestanding_gc_backend0_incremental.py",
     "    _join_barred_worker()\n    while atomic_load_i32", "    while atomic_load_i32"),
    ("freestanding_gc_backend0_incremental.py",
     'if pcc_thread_join(handle, null()) != 0:', 'if 0 != 0:'),
    ("py_counted_objects.py",
     'if atomic_load_i32(global_addr("pcc_counted_objects_ready"), 0, "acquire") == 0:',
     'if load_i32(global_addr("pcc_counted_objects_ready"), 0) == 0:'),
    ("freestanding_thread_kernel_pthread.py",
     'if pcc_thread_vanished(handle) != 0:\n        # It ended with the process',
     'if 0 != 0:\n        # It ended with the process'),
    ("freestanding_thread_kernel_pthread.py",
     'generation: int = atomic_load_i64(global_addr("pcc_fork_generation_py"), 0, "acquire") + 1',
     'generation: int = atomic_load_i64(global_addr("pcc_fork_generation_py"), 0, "acquire")'),
    ("freestanding_gc_backend0_incremental.py",
     'atomic_store_i32(global_addr("pcc_gc_full_worker_lifecycle"), 0, 0, "release")',
     'atomic_store_i32(global_addr("pcc_gc_full_worker_lifecycle"), 0, 1, "release")'),
    ("freestanding_gc_backend0_incremental.py",
     'if atomic_load_i64(global_addr("pcc_gc_full_work_done"), 0, "relaxed") >= due:',
     'if True:'),
    ("freestanding_gc_backend0_incremental.py",
     'or atomic_load_i32(global_addr("pcc_gc_tracking_materialized"), 0, "acquire") != 0',
     'or False'),
])
def test_mutated_runtime_rejected(tmp_path, file, before, after):
    for path in source.ROOT.glob("*.py"):
        shutil.copyfile(path, tmp_path / path.name)
    chosen = tmp_path / file
    text = chosen.read_text()
    assert before in text
    chosen.write_text(text.replace(before, after, 1))
    with pytest.raises(ValueError):
        source.translate(tmp_path)


def test_independent(tmp_path):
    cert = tmp_path / "worker.cert"
    subprocess.run([sys.executable, "-m", "pcc.proof", "export", str(cert),
                    "pcc/proof/gc_worker_admission.py"], check=True)
    subprocess.run([sys.executable, "-m", "pcc.proof.recheck", str(cert)], check=True)
