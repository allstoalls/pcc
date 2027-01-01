"""The general side lookup consumes actual descriptor and radix words."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_allocator_resolver_observed as extract
from pcc.proof.gc_allocator_resolver_observed_source import general_lookup
from pcc.proof.memory import At,Null

PROOF=Path(extract.__file__).parent


def test_current_source():
    assert extract.translate()==(PROOF/"gc_allocator_resolver_observed_source.py").read_text()


@pytest.mark.parametrize("prefix",[32,48])
def test_cached_and_radix_descriptor_routes(prefix):
    base=65536
    address=base+prefix+2*80
    desc=50
    words={(1,0):2,(2,0):3,(3,0):4,(4,16*8):desc,
           (desc,0):1,(desc,8):80,(desc,16):base,(desc,24):8,(desc,40):786432,(desc,120):prefix,
           (51,0):1,(51,16):2*base}
    read=lambda b:lambda o:words.get((b,o),0)
    for cached in (0,desc,51):
        assert general_lookup(read,1,cached,address,90,16)==At(90,32)
        assert general_lookup(read,1,cached,address+1,90,16)==Null()
        assert general_lookup(read,1,cached,base+prefix+8*80,90,16)==Null()
        assert general_lookup(read,1,cached,0,90,16)==Null()
    words[desc,40]=0
    for cached in (0,desc,51):
        assert general_lookup(read,1,cached,address,90,16)==Null()
    words[desc,40]=786432
    words[desc,0]=2
    assert general_lookup(read,1,0,address,90,16)==Null()
    words[desc,0]=1
    words[desc,16]=base+1
    assert general_lookup(read,1,0,address,90,16)==Null()
    words[4,16*8]=0
    assert general_lookup(read,1,0,address,90,16)==Null()


def test_independent_descriptor_lookup(tmp_path):
    certificate=tmp_path/"descriptor-lookup.cert"
    for command in (["-m","pcc.proof","export",str(certificate),str(PROOF/"gc_allocator_resolver_observed.py")],
                    ["-m","pcc.proof.recheck",str(certificate)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
