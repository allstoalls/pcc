"""Contenders at the once-only tracking representation publication."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern int32_t pcc_gc_tracking_flag_mode,pcc_gc_tracking_young_bit,pcc_gc_tracking_materialized;
extern void pcc_gc_tracking_enter_flag_mode(void);
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern void pcc_gc_young_request_set(int64_t);
static int ready[2],done[2];
static void *start(void *arg) {
    int id=(int)(uintptr_t)arg;
    __atomic_store_n(&ready[id],1,__ATOMIC_RELEASE);
    pcc_gc_tracking_enter_flag_mode();
    if(__atomic_load_n(&pcc_gc_tracking_flag_mode,__ATOMIC_ACQUIRE)!=1||
       __atomic_load_n(&pcc_gc_tracking_young_bit,__ATOMIC_ACQUIRE)!=131072||
       __atomic_load_n(&pcc_gc_tracking_materialized,__ATOMIC_ACQUIRE)!=0)
        return (void *)1;
    __atomic_store_n(&done[id],1,__ATOMIC_RELEASE);
    return 0;
}
int main(void) {
    py_gc_init();py_gc_disable();
    if(__atomic_load_n(&pcc_gc_tracking_flag_mode,__ATOMIC_ACQUIRE)!=0)return 1;
    void *workers[2],*result=0;
    pcc_gc_default_table_lock();
    for(int i=0;i<2;i++)if(pcc_thread_start(&workers[i],start,(void *)(uintptr_t)i)!=0)return 2;
    while(!__atomic_load_n(&ready[0],__ATOMIC_ACQUIRE)||!__atomic_load_n(&ready[1],__ATOMIC_ACQUIRE)) {}
    if(__atomic_load_n(&done[0],__ATOMIC_ACQUIRE)||__atomic_load_n(&done[1],__ATOMIC_ACQUIRE)||
       __atomic_load_n(&pcc_gc_tracking_flag_mode,__ATOMIC_ACQUIRE)!=0)return 3;
    pcc_gc_default_table_unlock();
    for(int i=0;i<2;i++)
        if(pcc_thread_join(workers[i],&result)!=0||result||
           !__atomic_load_n(&done[i],__ATOMIC_ACQUIRE))return 4;
    PyObject *cycle=py_list_new(0);
    if(!cycle)return 5;
    py_list_append(cycle,cycle);
    py_decref(cycle);
    pcc_gc_young_request_set(1);
    int64_t reclaimed=py_gc_collect();
    pcc_gc_young_request_set(0);
    if(reclaimed!=1||py_gc_collect()!=0)return 6;
    puts("both initialization contenders exited; one young cycle reclaimed");
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_two_initialization_contenders_preserve_young_mode(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"gc-tracking-init",SOURCE,pcc_runtime_archive)==(
        b"both initialization contenders exited; one young cycle reclaimed\n")
