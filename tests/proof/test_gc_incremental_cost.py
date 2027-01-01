"""Source-bound incremental/young work and soft pause cost assertions."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys

import pytest
from pcc.proof import extract_gc_incremental_cost as projection
from pcc.proof.session import Session,CheckError

PROOF=Path(projection.__file__).parent


def test_actual_cost_projection():
    assert (PROOF/"gc_incremental_cost_source.py").read_text()==projection.translate()


def altered(tmp_path,file,old,new):
    for name in projection.FILES:
        shutil.copy2(projection.ROOT/name,tmp_path/name)
    p=tmp_path/file
    s=p.read_text()
    assert old in s
    p.write_text(s.replace(old,new,1))
    return tmp_path


@pytest.mark.parametrize("file,old,new",[
    ("freestanding_gc_cycle_incremental.py","if _time_up(deadline) != 0:","if False:"),
    ("freestanding_gc_cycle_incremental.py","if load_i64(state, _STATE_PIECE_ITEMS) >= _PIECE_ITEMS:","if load_i64(state, _STATE_PIECE_ITEMS) >= 1:"),
    ("freestanding_gc_cycle_incremental.py","    start: i64 = pcc_platform_monotonic_us()\n    result: i64 = 0","    start: i64 = 0\n    result: i64 = 0"),
    ("freestanding_gc_object_slots.py","while cursor < total and examined < limit:","while cursor < total:"),
    ("freestanding_gc_tracking.py","return 1 if stay * 2 <= entries else 0","return 1 if stay <= entries else 0"),
    ("freestanding_gc_tracking.py","    if limit < _YOUNG_LOG_MAX_CHUNKS:","    if limit < 1:"),
    ("freestanding_gc_tracking.py","// (4 * _YOUNG_CHUNK_CAPACITY) + 1\n","// _YOUNG_CHUNK_CAPACITY + 1\n"),
    ("py_obj.py","    more: int = 8","    more: int = 80"),
])
def test_changed_source_refused(tmp_path,file,old,new):
    with pytest.raises(ValueError):
        projection.translate(altered(tmp_path,file,old,new))


@pytest.mark.parametrize("file,old,new",[
    ("freestanding_gc_cycle_incremental.py","_SLOT_BATCH: i64 = 128","_SLOT_BATCH: i64 = 256"),
    ("freestanding_gc_tracking.py","_YOUNG_LOG_MAX_CHUNKS: i64 = 128","_YOUNG_LOG_MAX_CHUNKS: i64 = 256"),
])
def test_different_limit_cannot_inhabit_original_theorem(tmp_path,file,old,new):
    translated=projection.translate(altered(tmp_path,file,old,new))
    assert translated!=projection.translate()
    session=Session()
    session._check_source("<different-cost-limit>","pcc.proof.gc_incremental_cost_source",translated)
    with pytest.raises(CheckError) as error:
        session.load("pcc.proof.gc_incremental_cost")
    assert Path(error.value.path).name=="gc_incremental_cost.py"


def test_independent_cost_certificate(tmp_path):
    cert=tmp_path/"incremental-cost.cert"
    for args in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_incremental_cost.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_archived_cost_evidence_matches_reproducers_and_counts():
    root=PROOF.parents[1]
    data=json.loads((root/"benchmarks/results/gc-cost-linux-x86_64-d546e978.json").read_text())
    for name,digest in data["source_sha256"].items():
        # The runs were made before these entry points were renamed; nothing
        # else in the reproducer may differ from what was measured.
        measured=(root/"benchmarks/c"/name).read_bytes().replace(b"pcc_gc_cycle_full_",b"pcc_gc_backend0_full_")
        assert hashlib.sha256(measured).hexdigest()==digest
    assert data["repetitions"]==5 and len(data["full"])==105 and len(data["young"])==55
    for row in data["full"]:
        assert row["retired"]==(row["pairs"] if row["ring"] else 2*(row["pairs"]//2))
        if row["group"]=="giant":
            assert row["pieces"]==1
    ring=[r for r in data["full"] if r["group"]=="giant" and r["pairs"]==16000]
    assert len(ring)==5 and all(r["stw_max_us"]>r["budget_us"] for r in ring)
    for row in data["young"]:
        expected=(2*((row["young_pairs"]+1)//2)+2000 if row["middle"] else 2*(row["young_pairs"]//2))
        assert row["retired"]==expected
        assert row["log_lost"]==(row["group"]=="lost_log")


def test_young_log_slack_certificate(tmp_path):
    cert=tmp_path/"young-log-slack.cert"
    for args in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_young_log_slack.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_dynamic_young_log_native_evidence():
    root=PROOF.parents[1]
    data=json.loads((root/"benchmarks/results/gc-young-log-dynamic-linux-x86_64.json").read_text())
    assert hashlib.sha256((root/"benchmarks/c/gc_generational_cost.c").read_bytes()).hexdigest()==data["harness_sha256"]
    rows=data["rows"]
    assert len(rows)==15
    for old in (600000,64000):
        pairs=[r for r in rows if r["kind"]=="AB" and r["old"]==old]
        assert len(pairs)==5
        for i,r in enumerate(pairs):
            assert r["order"]==(["baseline","dynamic"] if i%2==0 else ["dynamic","baseline"])
            a,b=sorted(r["pair"],key=lambda x:x["binary"])
            assert a["retired"]==b["retired"]==70000
            assert a["log_lost"]==1
            assert b["log_lost"]==(old==64000)
            assert b["logged"]==(129821 if old==64000 else 140001)
    assert len([r for r in rows if r["kind"]=="AA"])==5
