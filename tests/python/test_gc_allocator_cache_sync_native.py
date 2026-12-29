"""Actual retirement and a delayed raw-cache observation fault injection."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

PROGRAM = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
extern int64_t pcc_allocator_trim(void);
extern void pcc_allocator_lock_acquire(void);
extern void pcc_allocator_lock_release(void);
extern void *pcc_allocator_granule_span_locked(void *);
extern void *pcc_allocator_granule_radix_walk(int64_t);
extern void *pcc_allocator_granule_radix_span_probe(int64_t);
extern void *pcc_allocator_granule_radix_span_key(int64_t);
extern uint64_t pcc_allocator_granule_span_cache[4096];

#define COUNT 1500
static void *blocks[COUNT];
static void *spans[COUNT];
static uint64_t keys[COUNT];

int main(void) {
    py_gc_init(); py_gc_disable();
    for (int i=0;i<COUNT;++i) {
        blocks[i]=malloc(16);
        if (!blocks[i]) return 1;
        keys[i]=(uintptr_t)blocks[i]>>12;
    }
    pcc_allocator_lock_acquire();
    for (int i=0;i<COUNT;++i) {
        spans[i]=pcc_allocator_granule_span_locked(blocks[i]);
        if (!spans[i] || *(int64_t *)spans[i]!=2 ||
            pcc_allocator_granule_radix_walk(keys[i])!=spans[i] ||
            pcc_allocator_granule_radix_span_probe(keys[i])!=spans[i] ||
            pcc_allocator_granule_radix_span_key(keys[i])!=spans[i]) return 2;
    }
    pcc_allocator_lock_release();
    for (int i=0;i<COUNT;++i) free(blocks[i]);
    if (pcc_allocator_trim()<1) return 3;
    int retired=0, injected=0;
    for (int i=0;i<COUNT;++i) {
        uint64_t key=keys[i], slot=(key>>4)&4095;
        if (pcc_allocator_granule_radix_walk(key)) continue;
        ++retired;
        uint64_t old=__atomic_load_n(&pcc_allocator_granule_span_cache[slot],__ATOMIC_ACQUIRE);
        if (old==(uintptr_t)spans[i]) return 4;
        if (*(int64_t *)spans[i]!=2) return 5; // descriptor, not unmapped slab
        // Quiescent fault injection of an earlier observed raw descriptor.
        // It is not a claim that natural scheduling recreated a stale cache.
        __atomic_store_n(&pcc_allocator_granule_span_cache[slot],(uintptr_t)spans[i],__ATOMIC_RELEASE);
        if (pcc_allocator_granule_radix_span_probe(key) ||
            pcc_allocator_granule_radix_span_key(key)) return 6;
        __atomic_store_n(&pcc_allocator_granule_span_cache[slot],old,__ATOMIC_RELEASE);
        ++injected;
    }
    if (retired<1 || retired!=injected) return 7;
    printf("retired raw cache observations rejected=%d\n",retired);
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_real_retirement_rejects_delayed_raw_cache_observation(tmp_path,pcc_runtime_archive):
    output=run_witness(tmp_path,"gc-allocator-cache-sync",PROGRAM,pcc_runtime_archive)
    assert output.startswith(b"retired raw cache observations rejected=")
    assert int(output.split(b"=")[1])>0
    print(output.decode().strip())
