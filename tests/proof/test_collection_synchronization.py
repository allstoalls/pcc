"""Source-bound GC admission, packed no-park lease and lexical ownership."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_collection_overlap as overlap
from pcc.proof import extract_graph_lease as graph
from pcc.proof import extract_no_park_lexical as lexical
from pcc.proof.session import CheckError, Session

PROOF = Path(graph.__file__).parent


def test_synchronization_sources_are_current():
    assert (PROOF / "collection_overlap_source.py").read_text() == overlap.translate()
    assert (PROOF / "graph_lease_source.py").read_text() == graph.translate()
    assert (PROOF / "no_park_lexical_source.py").read_text() == lexical.translate()


@pytest.mark.parametrize("file,old,new", [
    ("freestanding_gc_backend0_incremental.py",
     'and atomic_load_i32(global_addr("py_gc_collecting"), 0, "acquire") == 0',
     'and atomic_load_i32(global_addr("py_gc_collecting"), 0, "acquire") != 0'),
    ("freestanding_gc_backend0_incremental.py", "outcome = _advance(pcc_platform_monotonic_us() + budget, 1)",
     "outcome = _advance(pcc_platform_monotonic_us() + budget, 0)"),
    ("freestanding_thread_kernel_pthread.py", "store_i64(state_slot, 0, state + 16777217)",
     "store_i64(state_slot, 0, state + 16777216)"),
    ("freestanding_thread_kernel_pthread.py",
     "if (state & 16777215) != 0:\n        return\n    if (state & 281474976710656) != 0:",
     "if (state & 16777215) == 0:\n        return\n    if (state & 281474976710656) != 0:"),
])
def test_changed_synchronization_source_rejected(tmp_path, file, old, new):
    for name in overlap.FILES:
        shutil.copy2(overlap.ROOT / name, tmp_path / name)
    path = tmp_path / file
    original = path.read_text()
    assert old in original
    path.write_text(original.replace(old, new))
    with pytest.raises(ValueError):
        overlap.translate(tmp_path)


def test_missing_lexical_exit_cannot_pass_proof(tmp_path):
    for path in lexical.ROOT.glob("*.py"):
        shutil.copy2(path, tmp_path / path.name)
    path = tmp_path / "py_list_native_entry.py"
    original = path.read_text()
    old = "    pcc_thread_no_park_exit()\n    pcc_list_body_py_list_append(inputs)"
    assert old in original
    path.write_text(original.replace(old, "    pcc_list_body_py_list_append(inputs)"))
    changed = lexical.translate(tmp_path)
    assert changed != lexical.translate()
    session = Session()
    session._check_source("<missing exit>", "pcc.proof.no_park_lexical_source", changed)
    with pytest.raises(CheckError) as error:
        session.load("pcc.proof.no_park_lexical")
    assert Path(error.value.path).name == "no_park_lexical.py"


def test_sync_independent_certificate(tmp_path):
    cert = tmp_path / "sync.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "collection_overlap.py"),
         str(PROOF / "graph_lease.py"), str(PROOF / "no_park_lexical.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=300)
        assert result.returncode == 0, (result.stdout, result.stderr)
