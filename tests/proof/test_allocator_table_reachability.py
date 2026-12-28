"""Initial-state and whole stable-table closure for actual probe projections."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_hash_probe, extract_allocator_radix_slab, extract_allocator_retire
from pcc.proof.allocator_hash_probe_source import probe, Hit, Vacancy
from pcc.proof.allocator_radix_slab_source import bind_table
from pcc.proof.allocator_retire_source import retire_word
from pcc.proof.allocator_probe_roster_source import roster_from
from pcc.proof.prelude import Nothing
from pcc.proof.session import CheckError, Session

PROOF=Path(extract_allocator_hash_probe.__file__).parent


def test_source_projections_current():
    for extract, module in ((extract_allocator_hash_probe,"allocator_hash_probe_source"),
                            (extract_allocator_radix_slab,"allocator_radix_slab_source"),
                            (extract_allocator_retire,"allocator_retire_source")):
        assert extract.translate() == (PROOF/(module+".py")).read_text()


def test_kernel_and_independent_recheck(tmp_path):
    certificate=tmp_path/"table-reachability.cert"
    for args in (["-m","pcc.proof","export",str(certificate),str(PROOF/"allocator_table_reachability.py")],
                 ["-m","pcc.proof.recheck",str(certificate)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,
                              text=True,timeout=120)
        assert result.returncode==0,(result.stdout,result.stderr)


@pytest.mark.parametrize("old,new",[
    ("same_reached_key_impossible(roster,read,i,j,apart,left,right,same)",
     "same_reached_key_impossible(roster,read,j,i,apart,left,right,same)"),
    ("bind_table(read,table,cap,slot,key,span,table,64+index*8),Nothing()),Hit(index)]:",
     "bind_table(read,table,cap,slot,key,span,table,64+index*8),Nothing()),Hit(slot)]:"),
])
def test_wrong_whole_table_claim_rejected(old,new):
    text=(PROOF/"allocator_table_reachability.py").read_text()
    assert text.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<wrong table reachability>", "pcc.proof.allocator_table_reachability",
                                text.replace(old,new))


def test_all_reachable_small_tables_from_initial_zero():
    # One canonical collision-producing roster per key. The finite physical
    # masked roster is the production projection; home choices are abstract.
    cap,table,span=4,3,100
    keys=(2,3,4,5,6,7)
    def roster(key):
        return roster_from(2,key%cap,0,cap)
    initial=(0,)*cap
    pending=[initial]
    states={initial}
    inserts=reuses=retires=checks=0
    while pending:
        rows=pending.pop()
        live=[key for key in rows if key>1]
        assert len(set(live))==len(live)
        for slot,key in enumerate(rows):
            if key>1:
                assert probe(roster(key),rows.__getitem__,key,Nothing())==Hit(slot)
                checks+=1
        for key in keys:
            result=probe(roster(key),rows.__getitem__,key,Nothing())
            if isinstance(result,Hit):
                next_rows=tuple(retire_word(rows.__getitem__,result,i) for i in range(cap))
                retires+=1
            elif isinstance(result,Vacancy):
                slot=result.index
                # Keep at least one physical empty cell, as required by the
                # stable nonfull admission used by the source projection.
                if rows[slot]==0 and rows.count(0)==1:
                    continue
                read=lambda node:lambda off:rows[(off-64)//8] if node==table and 64<=off<64+cap*8 else 0
                next_rows=tuple(bind_table(read,table,cap,slot,key,span,table,64+i*8) for i in range(cap))
                inserts+=1
                reuses+=rows[slot]==1
            else:
                pytest.fail("nonfull physical roster exhausted")
            if next_rows not in states:
                states.add(next_rows)
                pending.append(next_rows)
    assert len(states)>100 and inserts>0 and reuses>0 and retires>0 and checks>0
    print("stable tables",len(states),"insertions",inserts,"tombstone reuse",reuses,"retirements",retires,"hits",checks)
