"""Directory and fallback select identical ordered callback identity streams."""
from pathlib import Path
import pytest
import shutil
import subprocess
import sys
from pcc.proof import extract_weak_directory_selection as source
from pcc.proof import extract_terminal_weakref_custody as custody
from pcc.proof import extract_lock_handoff as lock
from pcc.proof.weak_directory_selection_source import select,count
from tests.python.test_gc0_weakref_batch import directory_model,target_object,chain

PROOF=Path(source.__file__).parent

def test_source_current():
    assert (PROOF/'weak_directory_selection_source.py').read_text()==source.translate()

@pytest.mark.parametrize('old,new',[
    ('_target_directory_unlink_locked(wr)\n    _unlink_raw(wr)', '_unlink_raw(wr)'),
    ('wr = tail\n        while ptr_is_null(wr) == 0:', 'wr = head\n        while ptr_is_null(wr) == 0:'),
    ('if next_kind == _OTHER_REF or next_kind >= kind:', 'if next_kind == _BASIC_REF:'),
    ('_gc0_hold_target_callbacks(late, target, pending_cell)', '_gc0_hold_target_callbacks(late, target, pending_cell)\n    _gc0_hold_target_callbacks(late, target, pending_cell)'),
    ('load_ptr(entry, _DIR_REF)', 'load_ptr(entry, _DIR_TARGET)'),
    ('_DIR_NEXT: int = 24', '_DIR_NEXT: int = 16'),
])
def test_changed_source_rejected(tmp_path,old,new):
    for name in {*custody.PINS,*lock.FILES}:
        shutil.copy2(source.ROOT/name,tmp_path/name)
    file=tmp_path/'py_weakref.py'
    original=file.read_text()
    assert old in original
    file.write_text(original.replace(old,new,1))
    with pytest.raises(ValueError):
        source.translate(tmp_path)

def list_ids(model,head):
    rows=[]
    while head:
        assert head not in rows
        rows.append(head)
        head=model.load(head,40)
    return rows

@pytest.mark.parametrize('retire_during_restore',[False,True])
@pytest.mark.parametrize('seed',range(5))
def test_actual_directory_projection_through_late_restore_and_terminal_cut(retire_during_restore,seed):
    """Use actual runtime bodies over ordinary valid heap/allocator operations."""
    import random
    rng=random.Random(seed)
    model=directory_model()
    target=target_object(model)
    unrelated=[target_object(model) for _ in range(5)]
    model.poison_freed=True
    new=model.ns['py_weakref_new']
    main=[]
    late=[]
    for obj in [target,*unrelated]:
        new(obj,0)
        for i in range(4):
            ref=new(obj,0x8000+i*0x100)
            if obj==target: main.append(ref)
    def check():
        old=list_ids(model,model.head)
        recent=list_ids(model,model.late)
        enabled=bool(model.ns['_target_directory_available']())
        indexed=chain(model,target) if enabled else []
        def eligible(ref):
            return bool(model.load(ref,16)==target and model.ns['_callback_can_run'](ref))
        selected=select(old,recent,indexed,enabled,eligible)
        fallback=[ref for ref in recent+old if eligible(ref)]
        assert selected==fallback
        assert all(count(selected,ref)==1 for ref in selected)
        return selected
    check()
    # Unlink ordinary refs in a varying order; then open a genuine
    # weak window and create new refs on an unrelated live target.
    rng.shuffle(main)
    for ref in main[:2]:
        model.decref(ref); check()
    model.stopped=True
    assert model.batch()==0
    model.stopped=False
    for i in range(7):
        late.append(new(target,0x8000+(i%4)*0x100)); check()
    rng.shuffle(late)
    for ref in late[:3]:
        model.decref(ref); check()
    before=check()
    model.stopped=True
    if retire_during_restore:
        model.fail_at=model.malloc_calls+2
    assert model.ns['py_weakref_clear_gc0_candidates']()==0
    model.stopped=False
    assert check()==before
    assert bool(model.ns['_target_directory_available']()) != retire_during_restore
    model.ns['py_weakref_invalidate'](target)
    assert model.calls==before
    model.ns['py_weakref_invalidate'](target)
    assert model.calls==before

def test_independent(tmp_path):
    cert=tmp_path/'directory.cert'
    for args in (['-m','pcc.proof','export',str(cert),str(PROOF/'weak_directory_custody.py'),
        str(PROOF/'weak_metadata_reads.py')],['-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=240)
        assert result.returncode==0,(result.stdout,result.stderr)
