"""Actual weakref and raw directory list operations preserve reciprocal words."""
from pathlib import Path
import pytest
import random
import shutil
import subprocess
import sys
from pcc.proof import extract_weak_reciprocal_links as source
from pcc.proof import extract_generic_weak_index as generic
from pcc.proof import extract_terminal_weakref_custody as custody
from pcc.proof import extract_lock_handoff as lock
from pcc.proof import extract_managed_pointer_remove
from tests.python.test_gc0_weakref_batch import directory_model,target_object

PROOF=Path(source.__file__).parent

def test_source_current():
    assert (PROOF/'weak_reciprocal_links_source.py').read_text()==source.translate()

@pytest.mark.parametrize('old,new',[
    ('store_ptr(head, _WEAKREF_PREV, wr)','pass'),
    ('store_ptr(nxt, 32, prev)','pass'),
    ('store_ptr(place, _DIR_NEXT, entry)','pass'),
    ('store_ptr(nxt, _DIR_PREV, entry)','pass'),
    ('store_ptr(wr, _WEAKREF_PREV, tail)','pass'),
    ('store_ptr(old, _WEAKREF_PREV, tail)','pass'),
])
def test_wrong_physical_link_rejected(tmp_path,old,new):
    for file in {*generic.PINS,*custody.PINS,*lock.FILES,'freestanding_gc_index_table.py','py_substrate.py'}:
        shutil.copy2(source.ROOT/file,tmp_path/file)
    path=tmp_path/'py_weakref.py'
    text=path.read_text()
    assert old in text
    path.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        source.translate(tmp_path)

def reciprocal(model,head,prev_off,next_off):
    rows=[]
    previous=0
    cursor=head
    while cursor:
        assert cursor not in rows
        assert model.load(cursor,prev_off)==previous
        rows.append(cursor)
        previous=cursor
        cursor=model.load(cursor,next_off)
    backwards=[]
    cursor=previous
    following=0
    while cursor:
        assert cursor not in backwards
        assert model.load(cursor,next_off)==following
        backwards.append(cursor)
        following=cursor
        cursor=model.load(cursor,prev_off)
    assert backwards==rows[::-1]
    return rows

def physical_directory(model):
    main=reciprocal(model,model.head,32,40)
    late=reciprocal(model,model.late,32,40)
    assert not set(main)&set(late)
    if not model.ns['_target_directory_available']():
        assert model.heads['pcc_weak_target_slots']==model.heads['pcc_weak_reverse_slots']==0
        assert len(model.raw_freed)==len(set(model.raw_freed))
        return main,late
    targets=model.index.live('pcc_weak_target_slots')
    reverse=model.index.live('pcc_weak_reverse_slots')
    owned={}
    for target,head in targets.items():
        entries=reciprocal(model,head,16,24)
        assert entries
        for entry in entries:
            ref=model.load(entry,0)
            assert model.load(entry,8)==target
            assert ref not in owned and entry not in owned.values()
            assert reverse[ref]==entry
            assert ref in main and ref not in late
            assert model.load(ref,16) in (0,target) # early-clear stale entry allowed
            owned[ref]=entry
    assert reverse==owned
    assert set(ref for ref in main if model.load(ref,16)!=0)<=set(owned)
    assert set(model.allocated)-set(model.raw_freed)-model.tables==set(owned.values())
    return main,late

@pytest.mark.parametrize('fail_restore',[False,True])
@pytest.mark.parametrize('seed',range(10))
def test_actual_reciprocal_links_across_publication_unlink_restore_and_drop(seed,fail_restore):
    rng=random.Random(seed)
    model=directory_model()
    model.poison_freed=True
    target=[target_object(model) for _ in range(4)]
    refs=[]
    new=model.ns['py_weakref_new']
    for t in target:
        # Older callback, then basic ref, then new callback forces a
        # directory head reorder with distinct adjacent records.
        refs.extend([new(t,0x8000),new(t,0),new(t,0x8100)])
        physical_directory(model)
    rng.shuffle(refs)
    for ref in refs[:4]:
        model.decref(ref)
        physical_directory(model)
    model.stopped=True
    assert model.batch()==0
    model.stopped=False
    late=[]
    for i in range(12):
        late.append(new(rng.choice(target),0x8200))
        physical_directory(model)
    rng.shuffle(late)
    for ref in late[:4]:
        model.decref(ref)
        physical_directory(model)
    before_main,before_late=physical_directory(model)
    model.stopped=True
    if fail_restore:
        model.fail_at=model.malloc_calls+2
    assert model.ns['py_weakref_clear_gc0_candidates']()==0
    model.stopped=False
    after_main,after_late=physical_directory(model)
    assert after_main==before_late+before_main and after_late==[]
    assert bool(model.ns['_target_directory_available']()) != fail_restore
    rng.shuffle(target)
    for t in target:
        model.ns['py_weakref_invalidate'](t)
        physical_directory(model)
    assert len(model.calls)==len(set(model.calls))

def test_independent(tmp_path):
    cert=tmp_path/'links.cert'
    for args in (['-m','pcc.proof','export',str(cert),str(PROOF/'weak_reciprocal_selection.py'),
                  str(PROOF/'generic_weak_index_lookup.py')],
                 ['-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=240)
        assert result.returncode==0,(result.stdout,result.stderr)

def test_initial_heads_are_exactly_null(tmp_path):
    for file in {*generic.PINS,*custody.PINS,*lock.FILES,'freestanding_gc_index_table.py','py_substrate.py'}:
        shutil.copy2(source.ROOT/file,tmp_path/file)
    path=tmp_path/'py_substrate.py'
    old=path.read_text()
    path.write_text(old.replace('define_global_ptr_null("py_weakref_head")','define_global_ptr_null("different_head")',1))
    with pytest.raises(ValueError):
        source.translate(tmp_path)
