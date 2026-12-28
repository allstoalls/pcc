"""Observe the flat-key retirement of ordinary, completely freed raw slabs."""
import re
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

PROGRAM = r'''
#include "py_runtime.h"
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
extern void *pcc_allocator_granule_table;
extern int64_t pcc_allocator_granule_count;
extern int64_t pcc_allocator_granule_find_slot(void *, int64_t, int64_t);
extern int64_t pcc_allocator_trim(void);
extern void pcc_allocator_lock_acquire(void);
extern void pcc_allocator_lock_release(void);

#define MAX_CAP 8192
static int64_t prior_keys[MAX_CAP];
static void *prior_spans[MAX_CAP];
static void *blocks[1500];
static int64_t observed_retired, observed_survivors;

static int64_t capture(int64_t *count) {
    void *table = pcc_allocator_granule_table;
    int64_t cap = 0;
    if (!table) return 0;
    memcpy(&cap,table,8);
    if (cap < 256 || cap > MAX_CAP || (cap & (cap-1))) return 0;
    const char *keys = (const char *)table+64;
    const char *spans = keys+cap*8;
    int64_t occupied = 0;
    for (int64_t i=0;i<cap;++i) {
        memcpy(&prior_keys[i],keys+i*8,8);
        memcpy(&prior_spans[i],spans+i*8,8);
        if (prior_keys[i]) occupied++;
        if (prior_keys[i]>0 && (!prior_spans[i] ||
            pcc_allocator_granule_find_slot((void *)keys,cap,prior_keys[i])!=i)) return 0;
    }
    *count = pcc_allocator_granule_count;
    return occupied==*count && occupied<cap ? cap : 0;
}

static int check(int64_t cap,int64_t count) {
    void *table = pcc_allocator_granule_table;
    int64_t current = 0;
    if (!table) return 0;
    memcpy(&current,table,8);
    if (current!=cap || pcc_allocator_granule_count!=count) return 0;
    const char *keys=(const char *)table+64;
    const char *spans=keys+cap*8;
    int64_t occupied=0, retired=0, survivors=0;
    for (int64_t i=0;i<cap;++i) {
        int64_t key=0;
        void *span=0;
        memcpy(&key,keys+i*8,8);
        memcpy(&span,spans+i*8,8);
        if (key) occupied++;
        if (key==prior_keys[i]) {
            if (key>0) {
                if (span!=prior_spans[i] ||
                    pcc_allocator_granule_find_slot((void *)keys,cap,key)!=i) return 0;
                survivors++;
            }
        } else {
            /* Inspect only allocator metadata, not any freed payload. */
            if (prior_keys[i]<=0 || key!=-1 || span!=prior_spans[i]) return 0;
            retired++;
        }
    }
    observed_retired=retired;
    observed_survivors=survivors;
    return occupied==count && retired>=16 && retired%16==0 && survivors>=16;
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    int32_t map=1;
    PyObject *roots[1]={0};
    pcc_gc_frame_enter(&map,roots);
    pcc_gc_store_root_take(&roots[0],py_tuple_new(1));
    if (!roots[0]) return 10;
    for (int i=0;i<1500;++i) {
        blocks[i]=malloc(16);
        if (!blocks[i]) return 11;
    }
    if (pcc_stop_the_world()!=0) return 12;
    pcc_allocator_lock_acquire();
    int64_t count=0;
    int64_t cap=capture(&count);
    pcc_allocator_lock_release();
    if (!cap) return 13;
    for (int i=0;i<1500;++i) {
        free(blocks[i]);
        blocks[i]=0;
    }
    if (pcc_allocator_trim()<1) return 14;
    pcc_allocator_lock_acquire();
    int valid=check(cap,count);
    pcc_allocator_lock_release();
    pcc_resume_world();
    pcc_gc_store_root(&roots[0],0);
    pcc_gc_frame_leave(roots);
    if (!valid) return 15;
    printf("allocator-retirement-preserves-probe-chains cap=%lld occupied=%lld retired=%lld survivors=%lld\n",
        (long long)cap,(long long)count,(long long)observed_retired,(long long)observed_survivors);
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_retirement_preserves_actual_surviving_hash_chains(tmp_path, pcc_runtime_archive):
    output = run_witness(tmp_path,"allocator-retire",PROGRAM,pcc_runtime_archive)
    match = re.fullmatch(rb"allocator-retirement-preserves-probe-chains cap=(\d+) occupied=(\d+) retired=(\d+) survivors=(\d+)\n",output)
    assert match, output
    cap, occupied, retired, survivors = map(int,match.groups())
    assert 16 <= retired <= occupied < cap and retired%16==0
    assert 16 <= survivors and retired+survivors <= occupied
    print(output.decode().strip())
