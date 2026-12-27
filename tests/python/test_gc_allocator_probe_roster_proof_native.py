"""Observe the actual masked finder on an ordinary stopped-world table."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_primary_side_index_proof_native import SOURCE
from tests.python.test_gc_allocator_hash_probe_proof_native import CHECK

PROBE = r'''
extern int64_t pcc_allocator_granule_hash(int64_t);
extern void pcc_allocator_lock_acquire(void);
extern void pcc_allocator_lock_release(void);

static int64_t observed_cap, observed_live, observed_absent, observed_max, observed_wrapped;

static int bounded_lookup(const char *keys, int64_t cap, int64_t key, int64_t required) {
    int64_t home = ((uint64_t)pcc_allocator_granule_hash(key)) % (uint64_t)cap;
    int64_t earliest = -1, result = -1, loads = 0;
    int wrapped = 0, finished = 0;
    for (int64_t step=0; step<cap; ++step) {
        int64_t i=(home+step)%cap;
        if (i<home) wrapped=1;
        int64_t candidate=0;
        memcpy(&candidate,keys+i*8,8);
        loads++;
        if (candidate==0) {
            result=-(earliest<0?i:earliest)-1;
            finished=1;
            break;
        }
        if (candidate==key) { result=i; finished=1; break; }
        if (candidate==-1 && earliest<0) earliest=i;
    }
    if (!finished || (required>=0 && result!=required) ||
        pcc_allocator_granule_find_slot((void *)keys,cap,key)!=result) return 0;
    if (loads>observed_max) observed_max=loads;
    if (wrapped) observed_wrapped++;
    if (result<0) observed_absent++;
    return 1;
}

static int examine_locked(void) {
    if (!pcc_thread_owns_stopped_world()) return 0;
    void *table=pcc_allocator_granule_table;
    int64_t cap=0,occupied=0;
    if (!table) return 0;
    memcpy(&cap,table,8);
    if (cap<256 || cap>8192 || (cap&(cap-1))) return 0;
    const char *keys=(const char *)table+64;
    for (int64_t i=0; i<cap; ++i) {
        int64_t key=0;
        memcpy(&key,keys+i*8,8);
        if (key!=0) occupied++;
        if (key>0) {
            observed_live++;
            if (!bounded_lookup(keys,cap,key,i)) return 0;
        }
    }
    if (occupied!=pcc_allocator_granule_count || occupied>=cap || observed_live==0) return 0;
    /* Positive absent-key queries are read-only: no registration, no pointer
       reconstruction or dereference of an absent value. */
    for (int64_t key=1; key<=1024; ++key) {
        if (!bounded_lookup(keys,cap,key,-1)) return 0;
    }
    if (!observed_absent || observed_max>cap || pcc_allocator_granule_table!=table) return 0;
    observed_cap=cap;
    return 1;
}

static int examine(void) {
    pcc_allocator_lock_acquire();
    int ok=examine_locked();
    pcc_allocator_lock_release();
    return ok;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_masked_probe_matches_bounded_physical_roster(tmp_path,pcc_runtime_archive):
    entry, release="static PyObject *entry(", "\nrelease_view:"
    assert SOURCE.count(entry)==SOURCE.count(release)==1
    program=SOURCE.replace(entry,CHECK+PROBE+"\n"+entry).replace(
        release,'''
    if (!check_hash_pages(roots[0]) || !check_hash_pages(roots[1]) ||
        !check_hash_pages(roots[2]) || !examine()) { status=26; goto release_view; }
'''+release).replace('printf("side-index-materialized-ok\\n");',
        'printf("allocator-probe-roster-ok %lld %lld %lld %lld %lld\\n",'
        ' (long long)observed_cap,(long long)observed_live,(long long)observed_absent,'
        ' (long long)observed_max,(long long)observed_wrapped);')
    result=run_witness(tmp_path,"allocator-probe-roster",program,pcc_runtime_archive)
    marker,cap,live,absent,maximum,wrapped=result.decode().strip().split()
    assert marker=="allocator-probe-roster-ok"
    cap,live,absent,maximum,wrapped=map(int,(cap,live,absent,maximum,wrapped))
    assert 0<live<cap and 0<absent<=1024 and 0<maximum<=cap and 0<=wrapped<=live+1024
    print(result.decode().strip())
