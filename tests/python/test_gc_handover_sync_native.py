"""Handover address hints can outlive an identity; current roots still win."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

PROGRAM=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern void pcc_gc_young_request_set(int64_t);
extern void *pcc_gc_young_handover_blocks;
extern int64_t pcc_gc_granule_is_object_start(void *);

static int hint_present(uintptr_t address) {
    unsigned char *block=pcc_gc_young_handover_blocks;
    while(block) {
        unsigned char *next;
        int64_t n;
        memcpy(&next,block,8);
        memcpy(&n,block+8,8);
        if(n<0||n>1024)return 0;
        for(int64_t i=0;i<n;i++) {
            uintptr_t item;
            memcpy(&item,block+16+8*i,8);
            if(item==address)return 1;
        }
        block=next;
    }
    return 0;
}

int main(void) {
    py_gc_init();py_gc_disable();
    // Initialize container layout mode before choosing the recycled size class.
    PyObject *warm=py_list_new(0);
    if(!warm)return 1;
    py_decref(warm);
    PyObject *stale=py_list_new(0);
    if(!stale)return 1;
    uintptr_t address=(uintptr_t)stale;
    py_list_append(stale,stale);
    if(py_gc_collect()!=0)return 2;
    py_decref(stale); // self edge owns the object until the next explicit action
    py_gc_enable();
    pcc_gc_backend0_full_set_concurrent(0);
    pcc_gc_backend0_full_set_slice_us(0);
    if(!pcc_gc_backend0_full_begin())return 3;
    for(int i=0;pcc_gc_backend0_full_counter(3)&&i<10000;i++)
        pcc_gc_backend0_full_step();
    if(pcc_gc_backend0_full_counter(3)||!hint_present(address)||
       pcc_gc_granule_is_object_start(stale)!=1)return 4;
    py_gc_disable(); // no automatic verdict while changing identity
    py_incref(stale);
    py_list_clear(stale);
    py_decref(stale);
    if(pcc_gc_granule_is_object_start((void *)address)==1||!hint_present(address))return 5;
    PyObject *fill[256],*replacement=0;
    int count=0;
    for(int i=0;i<256;i++) {
        PyObject *candidate=py_list_new(0);
        if(!candidate)return 6;
        if((uintptr_t)candidate==address) {replacement=candidate;break;}
        fill[count++]=candidate;
    }
    if(!replacement||!hint_present(address)) {
        printf("replacement=%d hint=%d candidates=%d old=%llu\n",replacement!=0,hint_present(address),count,(unsigned long long)address);
        return 7;
    }
    PyObject *child=py_list_new(0);
    py_list_append(child,child);
    py_list_append(replacement,child);
    py_decref(child);
    pcc_gc_young_request_set(1);
    int64_t reclaimed=py_gc_collect();
    pcc_gc_young_request_set(0);
    if(reclaimed||pcc_gc_young_handover_blocks||py_list_len(replacement)!=1||
       py_list_len(child)!=1||pcc_gc_granule_is_object_start(replacement)!=1||
       pcc_gc_granule_is_object_start(child)!=1)return 8;
    py_decref(replacement);
    for(int i=0;i<count;i++)py_decref(fill[i]);
    if(py_gc_collect()!=1||py_gc_collect()!=0)return 9;
    printf("recycled handover address kept current owner and child; released once (fill=%d)\n",count);
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_recycled_handover_address_uses_current_owner(tmp_path,pcc_runtime_archive):
    output=run_witness(tmp_path,"gc-recycled-handover",PROGRAM,pcc_runtime_archive)
    assert output.startswith(b"recycled handover address kept current owner and child; released once")
    print(output.decode().strip())
