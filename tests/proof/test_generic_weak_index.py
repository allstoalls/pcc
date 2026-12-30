"""Bind and reject edits to the generic key/value table and entry custody."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_generic_weak_index as source
from pcc.proof import extract_terminal_weakref_custody as custody
from pcc.proof import extract_lock_handoff as lock
from pcc.proof.session import CheckError,Session
from tests.python.runtime_body_model import load_functions

PROOF=Path(source.__file__).parent

def test_source_current():
    assert (PROOF/'generic_weak_index_source.py').read_text()==source.translate()

@pytest.mark.parametrize('file,old,new',[
    ('freestanding_gc_index_table.py','''                store_ptr(
                    slots,
                    hole_off + 8,
                    load_ptr(slots, probe_off + 8),
                )''','''                pass'''),
    ('freestanding_gc_index_table.py','store_ptr(slots, clear_off + 8, null())','pass'),
    ('freestanding_gc_index_table.py','store_i64(used_cell, 0, load_i64(used_cell, 0) - 1)','pass'),
    ('py_weakref.py','if _target_directory_set_head_locked(target, entry) != 1:\n        _target_directory_disable_locked()',
     'if _target_directory_set_head_locked(target, entry) != 1:\n        free(entry)\n        _target_directory_disable_locked()'),
    ('py_weakref.py','store_ptr(slots, slot * _DIR_INDEX_STRIDE + _DIR_INDEX_VALUE, entry)','pass'),
])
def test_source_edits_rejected(tmp_path,file,old,new):
    for name in {*source.PINS,*custody.PINS,*lock.FILES}:
        shutil.copy2(source.ROOT/name,tmp_path/name)
    target=tmp_path/file
    text=target.read_text()
    assert old in text
    target.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        source.translate(tmp_path)

def test_false_pair_move_rejected():
    with pytest.raises(CheckError):
        Session().check_source('false_pair_move','''
from pcc.proof.prelude import Eq,Refl
from pcc.proof.runtime import Nat
from pcc.proof.generic_weak_index_source import generic_values
def false_pair()->Eq[generic_values(3,7,lambda i: 8 if i==7 else (16 if i==0 else 0),lambda i: 80 if i==7 else (160 if i==0 else 0),lambda _:7,7),80]:
    return Refl()
''')

def test_independent(tmp_path):
    cert=tmp_path/'generic.cert'
    for args in (['-m','pcc.proof','export',str(cert),str(PROOF/'generic_weak_index_lookup.py')],
                 ['-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=240)
        assert result.returncode==0,(result.stdout,result.stderr)

@pytest.mark.parametrize('failure_stage',['malloc','reverse','target'])
def test_actual_weak_directory_reverse_owner_failure_cut(failure_stage):
    from tests.python.test_gc0_weakref_batch import directory_model,target_object
    model=directory_model()
    old_target=target_object(model)
    old_ref=model.ns['py_weakref_new'](old_target,0x8000)
    fresh_target=target_object(model)
    original=model.index.insert
    calls=[]
    def insert(cell,*args):
        name=model.index.cells[cell]
        calls.append(name)
        if name=='pcc_weak_reverse_slots' and failure_stage=='reverse':
            return -1
        if name=='pcc_weak_target_slots' and failure_stage=='target':
            assert 'pcc_weak_reverse_slots' in calls
            return -1
        return original(cell,*args)
    model.ns['pcc_gc_index_py_insert']=insert
    if failure_stage=='malloc':
        model.fail_at=model.malloc_calls+1
    fresh=model.ns['py_weakref_new'](fresh_target,0x8100)
    assert fresh and model.ns['_target_directory_available']()==0
    assert sorted(model.raw_freed)==sorted(model.allocated)
    assert len(model.raw_freed)==len(set(model.raw_freed))
    assert model.load(old_ref,16)==old_target and model.load(fresh,16)==fresh_target
    assert model.head==fresh and model.load(fresh,40)==old_ref
    assert model.lock_depth==0
    model.ns['py_weakref_invalidate'](old_target)
    model.ns['py_weakref_invalidate'](fresh_target)
    assert model.calls==[old_ref,fresh]

def test_actual_existing_target_head_uses_nonallocating_update():
    from tests.python.test_gc0_weakref_batch import directory_model,target_object,chain
    model=directory_model()
    target=target_object(model)
    old=model.ns['py_weakref_new'](target,0x8000)
    original=model.index.insert
    def insert(cell,*args):
        assert model.index.cells[cell]!='pcc_weak_target_slots', 'existing target head tried allocating'
        return original(cell,*args)
    model.ns['pcc_gc_index_py_insert']=insert
    basic=model.ns['py_weakref_new'](target,0)
    recent=model.ns['py_weakref_new'](target,0x8100)
    assert chain(model,target)==[basic,recent,old]
    model.decref(basic)
    assert chain(model,target)==[recent,old]
    assert model.lock_depth==0
    model.ns['py_weakref_invalidate'](target)
    assert model.calls==[recent,old]

@pytest.mark.parametrize('copy_values',[True,False])
def test_wraparound_actual_body_detects_key_only_move(tmp_path,copy_values):
    """Model valid private storage, never access raw addresses or user heap."""
    table=0x10000
    cells=(0x1000,0x1010,0x1020,0x1030)
    keys=[8,16,24,32]
    values=[80,160,240,320]
    words=dict(zip(cells,(table,8,4,4)))
    for i,(key,value) in enumerate(zip(keys,values)):
        addr=table+16*((7+i)&7)
        words[addr]=key; words[addr+8]=value
    def load(base,off=0): return words.get(base+off,0)
    def put(base,off,value): words[base+off]=value
    ns=dict(load_ptr=load,load_i64=load,store_ptr=put,store_i64=put,
            ptr_is_null=lambda p:int(p==0),ptr_eq=lambda a,b:int(a==b),
            is_tagged_int=lambda p:p&1,null=lambda:0,global_addr=lambda _:0x9000,
            pcc_gc_index_py_hash_ptr=lambda _:7)
    file=source.ROOT/'freestanding_gc_index_table.py'
    if not copy_values:
        text=file.read_text()
        old='''                store_ptr(
                    slots,
                    hole_off + 8,
                    load_ptr(slots, probe_off + 8),
                )'''
        assert old in text
        file=tmp_path/'mutated_index.py'
        file.write_text(text.replace(old,'                pass',1))
    load_functions(file,{'pcc_gc_index_py_remove','pcc_gc_index_py_find_slot','pcc_gc_index_py_find'},ns,local_helpers=False)
    assert ns['pcc_gc_index_py_remove'](*cells,keys[0],1)==values[0]
    assert words[cells[2]]==words[cells[3]]==3
    assert ns['pcc_gc_index_py_find'](*cells[:2],keys[0],1)==0
    # All survivor keys remain searchable in both arms. Only the actual
    # companion move preserves the correct distinct values.
    assert all(ns['pcc_gc_index_py_find_slot'](table,8,k)>=0 for k in keys[1:])
    actual=[ns['pcc_gc_index_py_find'](*cells[:2],k,1) for k in keys[1:]]
    assert (actual==values[1:])==copy_values
