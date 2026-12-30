"""Exact hash probe/writer and kernel acceptance with rejection controls."""
import ast
from pathlib import Path
import subprocess
import sys
import pytest

from pcc.proof import extract_allocator_hash_probe as extract
from pcc.proof import allocator_hash_probe_source as source
from pcc.proof.prelude import Nothing
from pcc.proof.session import CheckError, Session
from tests.python.runtime_body_model import load_functions

PROOF = Path(extract.__file__).parent


def test_hash_probe_projection_current():
    assert extract.translate() == (PROOF / "allocator_hash_probe_source.py").read_text()


@pytest.mark.parametrize("owner,old,new", [
    ("_granule_find_slot", "candidate == 0", "candidate == -1"),
    ("_granule_find_slot", "if candidate == key:", "if candidate == -1:"),
    ("_granule_find_slot", "index = (index + 1) & mask", "index = (index + 2) & mask"),
    ("_granule_find_slot", "candidate == -1 and insert_at < 0", "candidate == -1"),
    ("_granule_bind_new_locked", 'key, "release"', 'key, "relaxed"'),
    ("_granule_bind_new_locked", "if was_tombstone == 0:", "if was_tombstone != 0:"),
])
def test_modified_probe_or_publish_refused(tmp_path, owner, old, new):
    text = extract.SOURCE.read_text()
    node, = [n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == owner]
    original = ast.get_source_segment(text, node)
    assert old in original
    changed = tmp_path / "allocator.py"
    changed.write_text(text.replace(original, original.replace(old,new)))
    with pytest.raises(ValueError):
        extract.translate(changed)


@pytest.mark.parametrize("old,new", [
    ('define_global_i64("pcc_allocator_granule_count", 0)',
     'define_global_i64("pcc_allocator_granule_count", 1)'),
    ('define_global_ptr_null("pcc_allocator_granule_table")',
     'define_global_ptr_null("not_the_granule_table")'),
])
def test_changed_table_global_rejected(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    assert text.count(old)==1
    changed=tmp_path/"allocator.py"
    changed.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(changed)


def test_hash_probe_kernel_independent_certificate(tmp_path):
    cert = tmp_path / "hash.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "allocator_hash_probe.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],
                                capture_output=True,text=True,timeout=600)
        assert result.returncode == 0,(result.stdout,result.stderr)
    assert cert.stat().st_size


def test_false_published_key_rejected():
    text = (PROOF / "allocator_hash_probe.py").read_text()
    old = "bind_table(read,table,cap,slot,key,span,table,64+slot*8),key]"
    assert text.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false hash key>", "pcc.proof.allocator_hash_probe",
                                text.replace(old,old[:-4]+"span]"))
    assert error.value.path == "<false hash key>"


@pytest.mark.parametrize("mode", ["hit_after_tombstone", "reuse_first_tombstone",
                                 "reuse_second_slot", "fresh", "immediate_empty", "immediate_hit"])
def test_actual_probe_and_publish_at_wrap(mode):
    cap = 8
    table, count_addr = 4096, 64
    keys, spans = table+64, table+64+cap*8
    words = {table:cap,count_addr:0}
    words.update({keys+i*8:0 for i in range(cap)})
    words.update({spans+i*8:0 for i in range(cap)})
    writes = []
    reads = []
    def read(p,o,*order):
        if p==keys:
            reads.append(o//8)
        return words[p+o]
    def store(p,o,v,*order):
        writes.append((p+o,v,order))
        words[p+o] = v
    scope = dict(global_addr=lambda name:count_addr, global_load_ptr=lambda name:table,
                 null=lambda:0, ptr_is_null=lambda p:int(p==0), ptr_add=lambda p,o:p+o,
                 ptr_diff=lambda p,q:p-q, load_i64=read, atomic_load_i64=read,
                 store_i64=store, atomic_store_i64=store,
                 logical_shift_right_i64=lambda v,n:(v%2**64)>>n,
                 wrapping_mul_i64=lambda a,b:(a*b)%2**64)
    load_functions(extract.SOURCE,{"_granule_find_slot","_granule_bind_new_locked"},scope)
    chosen = [k for k in range(1,512) if scope["_granule_hash"](k)&7==7]
    target, a, b = chosen[:3]
    rows = {
        "hit_after_tombstone": {7:-1,0:a,1:target},
        "reuse_first_tombstone": {7:-1,0:a,1:-1},
        "reuse_second_slot": {7:a,0:-1,1:b},
        "fresh": {7:a,0:b},
        "immediate_empty": {},
        "immediate_hit": {7:target},
    }[mode]
    for i,v in rows.items():
        words[keys+i*8]=v
        if v>0:
            words[spans+i*8]=8192+i*64
    words[count_addr]=len(rows)
    before=words.copy()
    roster=[7,0,1,2,3,4,5,6]
    encoded=lambda i: 1 if before[keys+i*8]==-1 else (before[keys+i*8]+1 if before[keys+i*8]>0 else 0)
    prediction=source.probe(roster,encoded,target+1,Nothing())
    actual=scope["_granule_find_slot"](keys,cap,target)
    if isinstance(prediction,source.Hit):
        assert actual==prediction.index
        assert scope["_granule_bind_new_locked"](target,16384)==-1
        assert words==before and not writes
    else:
        assert isinstance(prediction,source.Vacancy)
        slot=prediction.index
        assert actual==-slot-1
        assert scope["_granule_bind_new_locked"](target,16384)==1
        assert writes[:2]==[(spans+slot*8,16384,()),(keys+slot*8,target,("release",))]
        if before[keys+slot*8]==-1:
            assert len(writes)==2 and words[count_addr]==before[count_addr]
        else:
            assert writes[2:]==[(count_addr,before[count_addr]+1,())]
        assert all(words[k]==v for k,v in before.items()
                   if k not in (spans+slot*8,keys+slot*8,count_addr))
        assert scope["_granule_find_slot"](keys,cap,target)==slot
    assert reads[0]==7
