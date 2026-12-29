"""Actual graph queue identity, predecessor publication and retirement proof."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_graph_queue as projection

PROOF = Path(projection.__file__).parent


def test_current_graph_queue_source():
    assert (PROOF / "graph_queue_source.py").read_text() == projection.translate()


@pytest.mark.parametrize("old,new", [
    ('atomic_store_i64(predecessor, _GRAPH_WAIT_NEXT, ptr_to_int(node), "release")',
     'atomic_store_i64(predecessor, _GRAPH_WAIT_NEXT, 0, "release")'),
    ('while successor_bits == 0:\n            successor_bits = i64(atomic_load_i64(node, _GRAPH_WAIT_NEXT, "acquire"))',
     'if successor_bits == 0:\n            successor_bits = i64(atomic_load_i64(node, _GRAPH_WAIT_NEXT, "acquire"))'),
    ('if ptr_is_null(load_ptr(node, _GRAPH_WAIT_CONTEXT)) == 0:\n            pcc_platform_abort()',
     'if ptr_is_null(load_ptr(node, _GRAPH_WAIT_CONTEXT)) != 0:\n            pcc_platform_abort()'),
])
def test_changed_graph_queue_transfer_rejected(tmp_path, old, new):
    for path in projection.ROOT.glob("*.py"):
        shutil.copy2(path,tmp_path/path.name)
    path=tmp_path/"freestanding_thread_kernel_pthread.py"
    source=path.read_text()
    assert old in source
    path.write_text(source.replace(old,new,1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_queue_certificate(tmp_path):
    cert=tmp_path/"graph-queue.cert"
    for args in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"graph_queue.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],
            capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)
