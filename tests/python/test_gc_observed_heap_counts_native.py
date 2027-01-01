"""Check the physical header counts and scratch residuals of multiple strong edges."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness
from tests.python.test_gc_materialized_census_bridge_native import SOURCE


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_physical_header_counts_and_residuals(tmp_path,pcc_runtime_archive):
    declaration="extern int64_t pcc_gc_tracked_materialize(void);"
    release="    pcc_gc_tracked_dematerialize(1);"
    first="    py_list_append(roots[0],roots[0]);"
    second="    py_list_append(roots[5],roots[5]);"
    assert all(SOURCE.count(k)==1 for k in (declaration,release,first,second))
    program=SOURCE.replace(declaration,declaration+
        "\nextern void pcc_gc_cycle_recompute_reachability(void);").replace(
        first,"    for(int i=0;i<3;++i) py_list_append(roots[0],roots[0]);").replace(
        second,"    for(int i=0;i<5;++i) py_list_append(roots[5],roots[5]);").replace(release,r'''
    if(!status) {
        Node *a=(Node *)py_gc_index_find(roots[0]);
        Node *b=(Node *)py_gc_index_find(cycle);
        if(!a || !b || ((PyObjectHeader*)roots[0])->refcount!=4 ||
            ((PyObjectHeader*)cycle)->refcount!=5) status=32;
        else {
            pcc_gc_cycle_recompute_reachability();
            if(a->refs!=1 || b->refs!=0 || ((PyObjectHeader*)roots[0])->refcount!=4 ||
               ((PyObjectHeader*)cycle)->refcount!=5) status=33;
        }
    }
    pcc_gc_tracked_dematerialize(1);
''')
    result=run_witness(tmp_path,"observed-counts",program,pcc_runtime_archive)
    assert result.decode().split()[-1]=="1"
