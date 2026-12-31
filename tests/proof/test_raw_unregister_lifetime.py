"""Actual source routes: terminal raw release, cell retirement, quarantine."""
from pathlib import Path
import shutil
import pytest
from pcc.proof import extract_raw_unregister_lifetime as extract
from tests.python.runtime_body_model import load_functions

def test_source_projection():
    assert extract.translate()==Path(extract.__file__).with_name("raw_unregister_lifetime_source.py").read_text()

@pytest.mark.parametrize("old,new", [
    ("if pcc_gc_pointer_unregister(o) < 0:\n        return\n    free(o)",
     "pcc_gc_pointer_unregister(o)\n    free(o)"),
    ("if granule_was_live != 1:", "if granule_was_live == 1:"),
])
def test_source_mutations(tmp_path,old,new):
    for file,_ in extract.PINS:
        shutil.copyfile(extract.ROOT/file,tmp_path/file)
    p=tmp_path/"py_gc_backend.py"
    s=p.read_text()
    assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)

@pytest.mark.parametrize("was_live,retire,remove,expected",[
    (0,0,1,["lock","remove","unlock","free"]),
    (0,0,0,["lock","remove","unlock","free"]),
    (1,1,0,["free"]),
    (0,1,1,["lock","remove","unlock","free"]),
    (1,-1,0,[]),
])
def test_actual_retirement_routes(was_live,retire,remove,expected):
    obj=16
    events=[]
    env=dict(
        ptr_is_null=lambda p:int(p==0),is_tagged_int=lambda p:p&1,
        _free_alone=lambda p:0,_gc0_terminal_free_has_no_metadata=lambda p:0,
        pcc_gc_pointer_is_managed=lambda p:1,
        global_addr=lambda n:n, load_i32=lambda *a:1,
        _object_graph_lock=lambda:events.append("lock"),
        _object_graph_unlock=lambda:events.append("unlock"),
        pcc_gc_object_index_find=lambda p:0,
        global_load_ptr=lambda n:obj,ptr_eq=lambda p,q:int(p==q),
        pcc_gc_granule_is_object_start=lambda p:was_live,
        pcc_gc_granule_object_retire=lambda p:retire,
        pcc_gc_managed_pointer_index_remove=lambda p:events.append("remove") or remove,
        free=lambda p:events.append("free"),
    )
    load_functions(extract.ROOT/"py_gc_backend.py",
        {"pcc_gc_pointer_unregister","pcc_gc_free_object_memory"},env)
    env["pcc_gc_free_object_memory"](obj)
    # The pre-retirement lease lookup always uses its own graph-lock scope.
    assert events==["lock","unlock",*expected]
