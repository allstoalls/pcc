"""Stable large-index sliced census: actual loop binding and proof controls."""
from pathlib import Path
import subprocess
import sys
import pytest

from pcc.proof import extract_managed_census_slice as extract
from pcc.proof import managed_census_slice_source as model
from pcc.proof.session import Session, CheckError
from tests.proof.test_object_census import load_body

PROOF = Path(extract.__file__).parent


def test_projection():
    assert extract.translate() == (PROOF / "managed_census_slice_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("total < capacity and examined < budget", "total <= capacity and examined < budget"),
    ("examined < budget:", "examined <= budget:"),
    ("(flags & excluded_flags) == 0", "(flags & excluded_flags) != 0"),
    ("store_i64(cursor, 8, index)", "store_i64(cursor, 8, index + 1)"),
    ("if index >= cap:", "if index > cap:"),
    ("store_i64(cursor, 8, 0)", "store_i64(cursor, 8, 1)"),
    ("ptr_diff(slots, null()) != load_i64(cursor, 0)", "ptr_diff(slots, null()) == load_i64(cursor, 0)"),
])
def test_source_mutations(tmp_path, old, new):
    text = extract.INDEX.read_text()
    assert old in text
    path = tmp_path / "index.py"
    path.write_text(text.replace(old, new))
    with pytest.raises(ValueError):
        extract.translate(path)


def test_independent_certificate(tmp_path):
    cert = tmp_path / "slice.cert"
    for args in (["-m", "pcc.proof", "export", str(cert), str(PROOF / "managed_census_slice.py")],
                 ["-m", "pcc.proof.recheck", str(cert)]):
        r = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, (r.stdout, r.stderr)


def test_false_capacity_rejected():
    text = (PROOF / "managed_census_slice.py").read_text()
    old = "length(writes(rows,matches,capacity,budget))<=capacity,True"
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<false capacity>", "pcc.proof.managed_census_slice",
                                text.replace(old, old.replace("<=capacity", "<capacity")))


def test_false_rebound_retains_old_slot_rejected():
    text = (PROOF / "managed_census_slice.py").read_text()
    old = "Eq[start_position(previous,current,slot),0]"
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<false rebind>", "pcc.proof.managed_census_slice",
                                text.replace(old, "Eq[start_position(previous,current,slot),slot]"))


@pytest.mark.parametrize("capacity", [0,1,2,5])
@pytest.mark.parametrize("budget", [0,1,3,8])
@pytest.mark.parametrize("excluded", [0,2,4])
@pytest.mark.parametrize("previous", [1000, 900])
def test_actual_loop_matches_order_and_cursor(capacity,budget,excluded,previous):
    rows = [0,100,200,0,300,400,500]
    flags = {100:2,200:6,300:0,400:2,500:4}
    match = lambda p: model.eligible(p!=0,(flags.get(p,0)&2)==2,(flags.get(p,0)&excluded)!=0)
    for start in range(len(rows)+1):
        words = {3000:previous,3008:start,3016:0,2000:len(rows)}
        writes = {}
        def store(out,offset,value):
            assert out==4000 and offset%8==0 and offset//8<capacity
            assert offset not in writes
            writes[offset]=value
        fn = load_body(extract.INDEX, extract.NAME, {
            "global_load_ptr": lambda _:1000,
            "global_addr": lambda _:2000,
            "ptr_is_null": lambda p:p==0,
            "ptr_diff": lambda p,q:p-q,
            "null": lambda:0,
            "load_i64": lambda p,o:words[p+o],
            "store_i64": lambda p,o,v:words.__setitem__(p+o,v),
            "load_ptr": lambda p,o:rows[o//8],
            "load_i32": lambda p,o:flags[p],
            "store_ptr": store,
        })
        count=fn(4000,capacity,2,excluded,3000,budget)
        effective=model.start_position(previous,1000,start)
        suffix=rows[effective:]
        assert words[3000]==1000
        expected=model.writes(suffix,match,capacity,budget)
        assert count==len(expected)
        assert list(writes.values())==expected
        assert words[3008]==model.next_slot(effective,suffix,match,capacity,budget)
        assert bool(words[3016])==model.done(suffix,match,capacity,budget)
