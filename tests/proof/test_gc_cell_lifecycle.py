"""Source projection and lifecycle CAS outcome controls on valid layout."""
import ast
from pathlib import Path

import pytest

from pcc.proof import extract_gc_cell_lifecycle as extract
from pcc.proof.gc_cell_lifecycle_source import Free,Reserved,Live,Invalid,publish_cell,retire_cell
from tests.python.runtime_body_model import load_functions

def test_source_projection():
    assert extract.translate()==Path(extract.__file__).with_name("gc_cell_lifecycle_source.py").read_text()

def test_cas_source_mutation_rejected(tmp_path):
    path=tmp_path/"allocator.py"
    source=extract.ALLOC.read_text()
    old='GC_STATE_RESERVED,\n        GC_STATE_LIVE,\n        "release",'
    assert old in source
    path.write_text(source.replace(old,old.replace('"release"','"relaxed"'),1))
    with pytest.raises(ValueError):
        extract.translate(path)

STATES=[Free(),Reserved(),Live(),Invalid()]
V={Free:extract.WORDS["GC_STATE_FREE"],Reserved:extract.WORDS["GC_STATE_RESERVED"],
   Live:extract.WORDS["GC_STATE_LIVE"],Invalid:0}

def word(state): return V[type(state)]

def constants():
    names={"COMPACT_OBJECT_MARKER","OBJECT_PREFIX_COMPACT"}
    return {n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse(extract.ALLOC.read_text()).body
            if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)
            and n.targets[0].id in names}

def model(initial,observed):
    slot,span=4096,8192
    state=[word(initial)]
    events=[]
    c=constants()
    def cas(ptr,off,want,new,success,failure):
        assert ptr==slot and (success,failure)==("release","relaxed")
        previous=word(observed)
        state[0]=new if previous==want else previous
        events.append((want,new))
        return previous
    env=dict(
        _granule_exact_object_span=lambda ptr:span,
        ptr_is_null=lambda ptr:int(ptr==0), null=lambda:0,
        load_i64=lambda ptr,off:c["OBJECT_PREFIX_COMPACT"] if ptr==span else c["COMPACT_OBJECT_MARKER"],
        atomic_load_i64=lambda ptr,off,order:word(initial),
        atomic_cas_i64=cas, ptr_diff=lambda ptr,base:ptr-base,
        logical_shift_right_i64=lambda x,n:x>>n,
        global_addr=lambda name:name,atomic_store_i64=lambda *args:None,
    )
    load_functions(extract.ALLOC,{"pcc_allocator_object_publish_fresh","pcc_gc_granule_object_retire"},env)
    return env,state,events

@pytest.mark.parametrize("observed",STATES)
def test_actual_fresh_publication(observed):
    env,state,events=model(Reserved(),observed)
    actual=env["pcc_allocator_object_publish_fresh"](4096)
    expected=publish_cell(observed)
    assert (actual==1)==expected.accepted and state[0]==word(expected.state)
    assert len(events)==1

@pytest.mark.parametrize("initial",STATES)
@pytest.mark.parametrize("observed",STATES)
def test_actual_cell_retirement(initial,observed):
    env,state,events=model(initial,observed)
    actual=env["pcc_gc_granule_object_retire"](4096)
    expected=retire_cell(initial,observed)
    assert (actual==1)==expected.accepted and state[0]==word(expected.state)
    assert len(events)==int(isinstance(initial,(Reserved,Live)))
