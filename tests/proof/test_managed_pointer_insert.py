"""Actual managed insert control flow and destination/count checks."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_managed_pointer_insert as extract
from pcc.proof import managed_pointer_insert_source as model
from pcc.proof.allocator_hash_probe_source import Hit, Vacancy
from pcc.proof.session import CheckError, Session
from tests.proof.test_managed_pointer_rehash import env_for_probe
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract.__file__).parent


def test_projection():
    assert extract.translate()==(PROOF / "managed_pointer_insert_source.py").read_text()


@pytest.mark.parametrize("old,new",[
    ("if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:","if ptr_is_null(obj) != 0:"),
    ("if result >= 0:\n        return 0\n    count: i64 = load_i64(global_addr(\"pcc_py_gc_managed_pointer_count\"), 0)",
     "if result > 0:\n        return 0\n    count: i64 = load_i64(global_addr(\"pcc_py_gc_managed_pointer_count\"), 0)"),
    ("if count + 1 > logical_shift_right_i64(cap, 1):","if count + 1 > cap:"),
    ("result = _managed_pointer_find_slot(slots, cap, obj)\n    store_ptr(slots, (-result - 1) * 8, obj)",
     "result = _managed_pointer_find_slot(slots, cap, obj)\n    store_ptr(slots, (-result) * 8, obj)"),
    ("store_i64(global_addr(\"pcc_py_gc_managed_pointer_count\"), 0, count + 1)",
     "store_i64(global_addr(\"pcc_py_gc_managed_pointer_count\"), 0, count + 2)"),
    ("cap = load_i64(global_addr(\"pcc_py_gc_managed_pointer_cap\"), 0)\n        result = _managed_pointer_find_slot(slots, cap, obj)",
     "cap = load_i64(global_addr(\"pcc_py_gc_managed_pointer_cap\"), 0)\n        result = 0"),
])
def test_mutations(tmp_path,old,new):
    text=extract.INDEX.read_text()
    assert old in text
    path=tmp_path / "index.py"
    path.write_text(text.replace(old,new))
    with pytest.raises(ValueError):
        extract.translate(path)


def test_independent_certificate(tmp_path):
    cert=tmp_path / "insert.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_insert.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_false_stale_slot_rejected():
    body=(PROOF / "managed_pointer_insert.py").read_text()
    old="admission(True,True,Vacancy(old_slot),True,True,Vacancy(new_slot)),InsertAt(new_slot)"
    assert body.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<stale post-grow slot>","pcc.proof.managed_pointer_insert",
                                body.replace(old,old.replace(")),InsertAt(new_slot)",")),InsertAt(old_slot)")))


class Table:
    def __init__(self):
        self.tables={}
        self.slots=0;self.cap=0;self.count=0;self.fail=False;self.serial=10000;self.events=[]
        self.symbols={"pcc_py_gc_managed_pointer_slots":1,"pcc_py_gc_managed_pointer_cap":2,
                      "pcc_py_gc_managed_pointer_count":3}
        self.env=env_for_probe(self.load)
        self.env.update(calloc=self.allocate,global_load_ptr=lambda symbol:self.slots,
                        global_addr=self.symbols.__getitem__,load_i64=self.load_i64,
                        store_ptr=self.store,store_i64=self.store_i64,is_tagged_int=lambda key:key&1,
                        _index_table_publish=self.publish,_index_table_release=self.release)
        load_functions(extract.INDEX,{"pcc_gc_managed_pointer_index_insert","_managed_pointer_rehash","pcc_gc_index_py_next_pow2"},self.env)

    def load(self,p,off):
        if p==1:
            return self.slots
        assert off%8==0 and 0<=off//8<len(self.tables[p])
        return self.tables[p][off//8]

    def load_i64(self,p,off):
        assert off==0
        return self.cap if p==2 else self.count

    def allocate(self,count,stride):
        assert stride==8
        self.events.append(("allocate",count))
        if self.fail:
            return 0
        self.serial+=1;self.tables[self.serial]=[0]*count
        return self.serial

    def store(self,p,off,key):
        assert off%8==0 and 0<=off//8<len(self.tables[p]) and self.tables[p][off//8]==0
        self.tables[p][off//8]=key
        self.events.append(("write",p,off//8,key))

    def store_i64(self,p,off,value):
        assert (p,off)==(3,0)
        self.events.append(("count",value));self.count=value

    def publish(self,slots_cell,cap_cell,slots,cap):
        assert (slots_cell,cap_cell)==(1,2)
        self.events.append(("publish",slots,cap));self.slots=slots;self.cap=cap

    def release(self,slots_cell,slots):
        assert slots_cell==1
        if slots:
            del self.tables[slots]
        self.events.append(("release",slots))

    def probe(self,key):
        n=self.env["_managed_pointer_find_slot"](self.slots,self.cap,key)
        return Hit(n) if n>=0 else Vacancy(-n-1)

    def run(self,key):
        self.events.clear()
        return self.env["pcc_gc_managed_pointer_index_insert"](key)


def test_actual_initial_admission_invalid_and_failed_allocation():
    t=Table()
    for key in (0,3):
        assert t.run(key)==-1 and t.events==[] and t.slots==0 and t.count==0
    t.fail=True
    assert t.run(8)==-1 and t.events==[("allocate",256)] and t.slots==0 and t.count==0
    t.fail=False
    assert t.run(8)==1 and t.cap==256 and t.count==1
    assert isinstance(t.probe(8),Hit)
    assert t.run(8)==0 and t.events==[] and t.count==1


@pytest.mark.parametrize("keys",[(8,16,24,32),(8,64,128,256),(40,72,136,192)])
def test_actual_duplicate_growth_failure_and_reprobe(keys):
    t=Table()
    assert t.env["_managed_pointer_rehash"](8)==0
    for n,key in enumerate(keys):
        initial=t.probe(key)
        expected=model.admission(True,True,initial,False,False,Vacancy(0))
        assert t.run(key)==1 and t.count==n+1
        assert t.events==[("write",t.slots,expected.slot,key),("count",n+1)]
    assert t.run(keys[0])==0 and t.events==[] and t.count==4 and t.cap==8
    # Select a candidate whose stale old location differs from the new one.
    hashptr=t.env["pcc_gc_index_py_hash_ptr"]
    new=[0]*16
    for key in t.tables[t.slots]:
        if key:
            j=hashptr(key)&15
            while new[j]: j=(j+1)&15
            new[j]=key
    for candidate in range(8,8192,8):
        if candidate in keys:continue
        old=t.probe(candidate)
        dest=hashptr(candidate)&15
        while new[dest]: dest=(dest+1)&15
        if old.index!=dest:break
    else:pytest.fail("no distinct re-probe vacancy")
    old_slots=t.slots;old_rows=t.tables[old_slots][:];t.fail=True
    assert t.run(candidate)==-1 and t.events==[("allocate",16)]
    assert t.slots==old_slots and t.tables[old_slots]==old_rows and t.count==4
    t.fail=False
    expected=model.admission(True,True,old,True,True,Vacancy(dest))
    assert t.run(candidate)==1 and t.cap==16 and t.count==5 and t.slots!=old_slots
    assert expected.slot!=old.index
    assert t.events[-2:]==[("write",t.slots,expected.slot,candidate),("count",5)]
    assert isinstance(t.probe(candidate),Hit) and t.probe(candidate).index==expected.slot
    assert all(isinstance(t.probe(k),Hit) for k in keys)


def test_registry_insertion_independent_certificate(tmp_path):
    cert=tmp_path / "insert-registry.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"managed_pointer_insert_registry.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert r.returncode==0,(r.stdout,r.stderr)


def test_registry_insertion_cannot_assert_duplicate_live_identity():
    body=(PROOF / "managed_pointer_insert_registry.py").read_text()
    old="final_word(read,InsertAt(slot),key,i)==final_word(read,InsertAt(slot),key,j),False]"
    assert body.count(old)==1
    with pytest.raises(CheckError):
        Session()._check_source("<duplicate post-insert key>","pcc.proof.managed_pointer_insert_registry",
                                body.replace(old,old.replace("False]","True]")))
