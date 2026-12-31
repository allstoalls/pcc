"""The resource-tail raw rearm is not the inline fresh-batch arm loop."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract,extract_raw_weak_rearm as raw
from pcc.proof import extract_buffer_lease_roster as lease
from pcc.proof import extract_late_weakref as late
from pcc.proof.session import CheckError,Session
import pytest

PROOF=Path(raw.__file__).parent

def test_current_projections():
    for name,generated in (
        ("raw_weak_rearm_source.py",raw.translate()),
        ("buffer_lease_roster_source.py",lease.translate()),
        ("collector_source.py",extract.translate()),
        ("collector_disposal_source.py",extract.translate_disposal()),
        ("late_weakref_source.py",late.translate()),
    ):
        assert (PROOF/name).read_text()==generated

def test_stale_weak_bit_mutation_changes_projection(tmp_path):
    original=(raw.ROOT/raw.FILE).read_text()
    old="flags: i64 = load_i32(node, 16) & ~_COLLECTOR_WEAK_CANDIDATE"
    assert original.count(old)==1
    (tmp_path/raw.FILE).write_text(original.replace(old,"flags: i64 = load_i32(node, 16)"))
    assert raw.translate(tmp_path)!=(PROOF/"raw_weak_rearm_source.py").read_text()

def test_inline_arm_cannot_clear_stale_marked_candidate():
    body="""
from pcc.proof.collector_hold import rearmed
from pcc.proof.memory import Bits,Flags
from pcc.proof.prelude import Eq,Refl
from pcc.proof.runtime import Bool

def weak(f:Flags)->Bool:
    match f:
        case Bits(_,_,_,_,candidate,_,_):return candidate

def invalid()->Eq[weak(rearmed(Bits(True,False,True,False,True,False,False))),False]:
    return Refl()
"""
    with pytest.raises(CheckError):
        Session().check_source("stale_inline_arm",body)

def test_independent(tmp_path):
    certificate=tmp_path/"lease-disposal.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(certificate),
        str(PROOF/"raw_weak_rearm.py"),str(PROOF/"buffer_lease_disposal.py")],check=True,timeout=900)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(certificate)],check=True,timeout=900)
