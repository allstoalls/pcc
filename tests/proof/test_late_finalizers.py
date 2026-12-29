"""Late finalizer source binding and finite settlement certificate."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_late_finalizers as projection

PROOF=Path(projection.__file__).parent


def test_late_finalizer_source():
    assert (PROOF/"late_finalizers_source.py").read_text()==projection.translate()


@pytest.mark.parametrize("old,new",[
    ("while index < count and attempts < count:", "while index < count:"),
    ("_CALLBACK_RECORD_BYTES = 16", "_CALLBACK_RECORD_BYTES = 8"),
    ('extern("py_user_del_pending", (c_ptr,), c_int64)','extern("wrong_pending", (c_ptr,), c_int64)'),
    ("_maybe_finalize_unreachable(record, 1)", "_maybe_finalize_unreachable(records, count)"),
    ("        _close_deferred_drops(deferred_drops)\n        table_depth:", "        table_depth:"),
    ("        _recheck_batch_mode(unreachable, count, value_mode)\n        attempts", "        attempts"),
    ("        pcc_gc_backend0_mark_reachable(load_ptr(node, 0))", "        pass"),
    ("index = _pending_finalizer_index(unreachable, count, index + 1)",
     "index = _pending_finalizer_index(unreachable, count, index)"),
    ("        collection_stw_start = _settle_late_finalizers(callback_holds, unreachable, count, deferred_drops, collection_stw_start, 0)","        pass"),
])
def test_changed_late_finalizer_source_refused(tmp_path,old,new):
    for file in projection.FILES:
        shutil.copy2(projection.ROOT/file,tmp_path/file)
    path=tmp_path/"freestanding_gc_backend0_collector.py"
    text=path.read_text()
    assert old in text
    path.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_late_finalizer_independent_certificate(tmp_path):
    cert=tmp_path/"late-finalizers.cert"
    for args in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"late_finalizers.py"),
         str(PROOF/"collector_finalization_schedule.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)
