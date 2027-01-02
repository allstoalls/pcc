"""Real tracked-table prefix rollback, nesting and no-park ownership."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern void *pcc_gc_tracked_shard_address(int64_t);
extern void pcc_gc_tracked_shard_lock(int64_t);
extern void pcc_gc_tracked_shard_unlock(int64_t);
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
static int64_t go, attempting, done, bad;
static int locked(int i) {
    return __atomic_load_n((int32_t*)pcc_gc_tracked_shard_address(i), __ATOMIC_ACQUIRE);
}
static void fail(int64_t n) { __atomic_store_n(&bad,n,__ATOMIC_RELEASE); }
static void *table(void *ignored) {
    (void)ignored;
    while(!__atomic_load_n(&go,__ATOMIC_ACQUIRE)) pcc_thread_safepoint_turn();
    int64_t base=pcc_thread_no_park_depth();
    pcc_thread_no_park_enter();
    __atomic_store_n(&attempting,1,__ATOMIC_RELEASE);
    pcc_gc_default_table_lock();
    if(pcc_thread_no_park_depth()!=base+2 || !pcc_gc_tracked_table_owned_by_current()) fail(11);
    for(int i=0;i<32;++i) if(!locked(i)) fail(12);
    pcc_gc_default_table_lock();
    if(pcc_thread_no_park_depth()!=base+2) fail(13);
    pcc_gc_default_table_unlock();
    if(pcc_thread_no_park_depth()!=base+2 || !pcc_gc_tracked_table_owned_by_current()) fail(14);
    for(int i=0;i<32;++i) if(!locked(i)) fail(15);
    pcc_gc_default_table_unlock();
    if(pcc_thread_no_park_depth()!=base+1 || pcc_gc_tracked_table_owned_by_current()) fail(16);
    pcc_thread_no_park_exit();
    if(pcc_thread_no_park_depth()!=base) fail(17);
    __atomic_store_n(&done,1,__ATOMIC_RELEASE);
    return 0;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    void *thread=0;
    if(pcc_thread_start(&thread,table,0)!=0) return 1;
    int64_t base=pcc_thread_no_park_depth();
    pcc_gc_tracked_shard_lock(17);
    if(pcc_thread_no_park_depth()!=base+1||!locked(17)) return 2;
    __atomic_store_n(&go,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&attempting,__ATOMIC_ACQUIRE)) { }
    int64_t deadline=pcc_runtime_monotonic_us()+5000000;
    int observed=0;
    while(pcc_runtime_monotonic_us()<deadline) {
        if(locked(0)) { observed=1; break; }
    }
    if(!observed) return 7;
    // The competing table must release failed prefixes for shard 0 to
    // remain obtainable, while shard 17 prevents full admission.
    for(int n=0;n<32;++n) {
        pcc_gc_tracked_shard_lock(0);
        if(!locked(0)||!locked(17)||pcc_thread_no_park_depth()!=base+2||
           __atomic_load_n(&done,__ATOMIC_ACQUIRE)) return 3;
        pcc_gc_tracked_shard_unlock(0);
    }
    pcc_gc_tracked_shard_unlock(17);
    if(pcc_thread_no_park_depth()!=base) return 4;
    void *result=0;
    if(pcc_thread_join(thread,&result)!=0||result||
       !__atomic_load_n(&done,__ATOMIC_ACQUIRE)||__atomic_load_n(&bad,__ATOMIC_ACQUIRE)) return 5;
    while(pcc_stop_the_world()!=0) pcc_thread_safepoint();
    for(int i=0;i<32;++i) if(locked(i)) return 6;
    pcc_resume_world();
    printf("shards=32 prefix-checks=32 nested-lease=1 restored=1\n");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_table_lease_nested_and_contended(tmp_path, pcc_runtime_archive):
    assert run_witness(tmp_path, "table-lease", SOURCE, pcc_runtime_archive) == (
        b"shards=32 prefix-checks=32 nested-lease=1 restored=1\n"
    )
