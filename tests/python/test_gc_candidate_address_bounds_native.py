"""Observe nonoverlapping materialized node extents, then collect."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness
from tests.python.test_gc_materialized_census_bridge_native import SOURCE


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_node_extents_are_disjoint(tmp_path,pcc_runtime_archive):
    release="    pcc_gc_store_root(&roots[5],0);"
    check="    pcc_gc_tracked_dematerialize(1);"
    assert SOURCE.count(release)==SOURCE.count(check)==1
    program=SOURCE.replace(release,release+r'''
    for(int i=1;i<64;++i) {
        pcc_gc_store_root_take(&roots[5],py_list_new(0));
        if(!roots[5]) return 30;
        py_list_append(roots[5],roots[5]);
        pcc_gc_store_root(&roots[5],0);
    }
''').replace(check,r'''
    if(!status) {
        if(sizeof(Node)!=40 || size<64) status=31;
        for(int64_t i=0;i<size&&!status;++i) {
            uintptr_t a=(uintptr_t)nodes[i];
            if(a>UINTPTR_MAX-39) status=32;
            for(int64_t j=0;j<i&&!status;++j) {
                uintptr_t b=(uintptr_t)nodes[j];
                uintptr_t delta=a>b?a-b:b-a;
                if(delta<40) status=33;
            }
        }
    }
    pcc_gc_tracked_dematerialize(1);
''')
    output=run_witness(tmp_path,"node-extents",program,pcc_runtime_archive)
    assert output.decode().split()[-1]=="64"
