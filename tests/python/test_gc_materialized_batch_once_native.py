"""Actual complete census and independent isolated-cycle retirement."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_materialized_census_bridge_native import SOURCE


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_full_census_retirement_once(tmp_path,pcc_runtime_archive):
    needle="if(reclaimed<1 || !py_gc_is_tracked(roots[0]) || py_err_occurred()) return 23;"
    assert SOURCE.count(needle)==1
    program=SOURCE.replace(needle,'''
    if(reclaimed!=1 || !py_gc_is_tracked(roots[0]) || py_err_occurred()) return 23;
    if(py_gc_collect()!=0 || !py_gc_is_tracked(roots[0]) || py_err_occurred()) return 29;
''')
    result=run_witness(tmp_path,"full-census-retirement-once",program,pcc_runtime_archive)
    kind,small,large,unique,action,reclaimed=result.decode().split()
    assert (kind,action)==("full-census","reclaimed")
    assert int(small)>=3 and int(large)>=1 and int(unique)>=4
    assert int(reclaimed)==1
