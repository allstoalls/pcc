"""The source never carries a stopped-interval timestamp across user code."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_stw_intervals as projection

PROOF=Path(projection.__file__).parent


def test_interval_source_is_current():
    assert projection.translate()==(PROOF/"gc_stw_intervals_source.py").read_text()


def test_interval_certificate(tmp_path):
    cert=tmp_path/"intervals.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_stw_intervals.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=120)
        assert r.returncode==0,(r.stdout,r.stderr)


@pytest.mark.parametrize("file,old,new",[
    (projection.COLLECTOR,
     "        pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())\n        depth: i64 = pcc_thread_world_release_held()",
     "        depth: i64 = pcc_thread_world_release_held()\n        pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())"),
    (projection.COLLECTOR,
     "        pcc_thread_world_reacquire_held(depth)\n        collection_stw_start = pcc_platform_monotonic_us()",
     "        collection_stw_start = pcc_platform_monotonic_us()\n        pcc_thread_world_reacquire_held(depth)"),
    (projection.COLLECTOR,"    return collection_stw_start\n","    return 1\n"),
    (projection.COLLECTOR,
     "collection_stw_start = _settle_late_finalizers(callback_holds, unreachable, count, deferred_drops, collection_stw_start, 0)",
     "_settle_late_finalizers(callback_holds, unreachable, count, deferred_drops, collection_stw_start, 0)"),
    (projection.COLLECTOR,"                if _pending_finalizer_index(unreachable, count, 0) < count:\n                    return collection_stw_start",
     "                if _pending_finalizer_index(unreachable, count, 0) < count:\n                    return pcc_platform_monotonic_us()"),
    # The window in which a C buffer is given back.
    (projection.COLLECTOR,
     "            pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())\n            depth: i64 = pcc_thread_world_release_held()\n            pcc_capi",
     "            depth: i64 = pcc_thread_world_release_held()\n            pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())\n            pcc_capi"),
    (projection.COLLECTOR,
     "            pcc_capi_managed_buffer_drop_record(buffer)\n            pcc_thread_world_reacquire_held(depth)\n            collection_stw_start = pcc_platform_monotonic_us()\n",
     "            pcc_capi_managed_buffer_drop_record(buffer)\n            pcc_thread_world_reacquire_held(depth)\n"),
    (projection.COLLECTOR,
     "collection_stw_start = _settle_late_finalizers(records, unreachable, count, deferred_drops, collection_stw_start, 0)",
     "_settle_late_finalizers(records, unreachable, count, deferred_drops, collection_stw_start, 0)"),
    (projection.COLLECTOR,
     "collection_stw_start = _settle_managed_buffers(callback_holds, unreachable, count, deferred_drops, collection_stw_start)",
     "_settle_managed_buffers(callback_holds, unreachable, count, deferred_drops, collection_stw_start)"),
    (projection.SCHEDULER,"if pause <= 0:\n        pause = 1","if pause <= 0:\n        pause = 2"),
])
def test_invalid_interval_token_rejected(tmp_path,file,old,new):
    for p in projection.ROOT.glob("*.py"):
        if p.name!=file:
            (tmp_path/p.name).symlink_to(p)
    s=(projection.ROOT/file).read_text()
    assert old in s
    (tmp_path/file).write_text(s.replace(old,new,1))
    with pytest.raises(ValueError,match="unsupported collection interval"):
        projection.translate(tmp_path)
