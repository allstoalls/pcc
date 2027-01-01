"""The real preallocated candidate array covers the fresh whole census."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness
from tests.python.test_gc_materialized_census_bridge_native import SOURCE

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
@pytest.mark.parametrize("cycles",(32,128))
def test_whole_selection_of_many_isolated_cycles(tmp_path,pcc_runtime_archive,cycles):
    release="    pcc_gc_store_root(&roots[5],0);"
    assert SOURCE.count(release)==1
    program=SOURCE.replace(release,release+f'''
    for(int i=1;i<{cycles};++i) {{
        pcc_gc_store_root_take(&roots[5],py_list_new(0));
        if(!roots[5]) return 30;
        py_list_append(roots[5],roots[5]);
        pcc_gc_store_root(&roots[5],0);
    }}
''')
    needle="if(reclaimed<1 || !py_gc_is_tracked(roots[0]) || py_err_occurred()) return 23;"
    assert SOURCE.count(needle)==1
    program=program.replace(needle,f'''
    if(reclaimed!={cycles} || !py_gc_is_tracked(roots[0]) || py_err_occurred()) return 23;
    if(py_gc_collect()!=0 || !py_gc_is_tracked(roots[0]) || py_err_occurred()) return 31;
''')
    result=run_witness(tmp_path,"candidate-capacity",program,pcc_runtime_archive)
    kind,small,large,unique,action,reclaimed=result.decode().split()
    assert (kind,action)==("full-census","reclaimed")
    assert int(unique)>=cycles+3 and int(reclaimed)==cycles
