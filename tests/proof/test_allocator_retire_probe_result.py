"""Source-bound successful retirement, without an assumed clear prefix."""
from itertools import product
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_retire, extract_allocator_hash_probe
from pcc.proof.allocator_retire_source import retire_word
from pcc.proof.allocator_hash_probe_source import Hit, probe
from pcc.proof.prelude import Nothing
from pcc.proof.session import CheckError, Session

PROOF = Path(extract_allocator_retire.__file__).parent


def test_actual_projections():
    assert extract_allocator_retire.translate() == (PROOF/"allocator_retire_source.py").read_text()
    assert extract_allocator_hash_probe.translate() == (PROOF/"allocator_hash_probe_source.py").read_text()


def test_kernel_and_independent_recheck(tmp_path):
    cert = tmp_path/"retire-direct.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"allocator_retire_probe_result.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        run = subprocess.run([sys.executable,*args], cwd=PROOF.parents[1],
                             capture_output=True, text=True, timeout=120)
        assert run.returncode==0,(run.stdout,run.stderr)


@pytest.mark.parametrize("old,new", [
    ("retired_result: Eq[probe(retired_roster,read,retired,Nothing()),Hit(slot)]",
     "retired_result: Eq[probe(retired_roster,read,retired,Nothing()),Hit(index)]"),
    ("different: Eq[retired==target,False], target_not_tomb:",
     "different: Eq[retired==target,True], target_not_tomb:"),
])
def test_false_direct_retirement_claim_rejected(old,new):
    source=(PROOF/"allocator_retire_probe_result.py").read_text()
    assert source.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<false direct retirement>", "pcc.proof.allocator_retire_probe_result",
                                source.replace(old,new))


def test_bounded_actual_hits_preserved_for_all_rotations():
    checks=0
    crossed=0
    remembered=0
    for keys in product(range(5),repeat=4):
        # Stable unique live keys; allow empty slots and tombstones.
        live=[k for k in keys if k>1]
        if len(set(live))!=len(live) or 0 not in keys:
            continue
        read=keys.__getitem__
        for start in range(4):
            roster=[(start+j)%4 for j in range(4)]
            for retired in live:
                retiring=probe(roster,read,retired,Nothing())
                if not isinstance(retiring,Hit):
                    continue
                current=lambda q:retire_word(read,retiring,q)
                for other in range(4):
                    survivor_roster=[(other+j)%4 for j in range(4)]
                    for target in live:
                        if target==retired:
                            continue
                        before=probe(survivor_roster,read,target,Nothing())
                        if not isinstance(before,Hit):
                            continue
                        prefix=survivor_roster[:survivor_roster.index(before.index)]
                        crossed+=retiring.index in prefix
                        remembered+=any(read(i)==1 for i in prefix)
                        assert probe(survivor_roster,current,target,Nothing())==before
                        checks+=1
    assert checks>1000 and crossed>0 and remembered>0
    print("direct-retirement",checks,crossed,remembered)
