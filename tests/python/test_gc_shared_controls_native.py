"""Actual concurrent budget exchanges and individual GC control words."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);

static int epoch,finished[2],ready[2],stop;
static int64_t observed[2];
static void *setter(void *arg) {
    int id=(int)(uintptr_t)arg;
    int last=0;
    __atomic_store_n(&ready[id],1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&stop,__ATOMIC_ACQUIRE)) {
        int current=__atomic_load_n(&epoch,__ATOMIC_ACQUIRE);
        if(current==last) {pcc_thread_safepoint();continue;}
        observed[id]=pcc_gc_backend0_full_set_slice_us(id==0?11:22);
        if(id==0) {
            py_gc_enable();py_gc_set_threshold(1000,10,20);
        } else {
            py_gc_disable();py_gc_set_threshold(2000,30,40);
        }
        last=current;
        __atomic_store_n(&finished[id],current,__ATOMIC_RELEASE);
    }
    return 0;
}
int main(void) {
    py_gc_init();
    void *workers[2],*result=0;
    for(int id=0;id<2;id++)
        if(pcc_thread_start(&workers[id],setter,(void *)(uintptr_t)id)!=0)return 2;
    while(!__atomic_load_n(&ready[0],__ATOMIC_ACQUIRE)||!__atomic_load_n(&ready[1],__ATOMIC_ACQUIRE))
        pcc_thread_safepoint();
    for(int e=1;e<=200;e++) {
        pcc_gc_backend0_full_set_slice_us(7);
        __atomic_store_n(&epoch,e,__ATOMIC_RELEASE);
        while(__atomic_load_n(&finished[0],__ATOMIC_ACQUIRE)!=e||
              __atomic_load_n(&finished[1],__ATOMIC_ACQUIRE)!=e) {
            int64_t gate=pcc_gc_backend0_full_set_slice_us(-1);
            if(gate!=7&&gate!=11&&gate!=22)return 3;
            pcc_thread_safepoint();
        }
        int64_t final=pcc_gc_backend0_full_set_slice_us(-1);
        if(!((observed[0]==7&&observed[1]==11&&final==22)||
             (observed[1]==7&&observed[0]==22&&final==11)))return 4;
        if(pcc_gc_backend0_full_set_slice_us(-1)!=final)return 5;
        int64_t enabled=py_gc_is_enabled();
        int64_t t0=py_gc_get_threshold(0),t1=py_gc_get_threshold(1),t2=py_gc_get_threshold(2);
        // Independently published control words, not one tuple transaction.
        if((enabled!=0&&enabled!=1)||(t0!=1000&&t0!=2000)||
            (t1!=10&&t1!=30)||(t2!=20&&t2!=40))return 6;
    }
    __atomic_store_n(&stop,1,__ATOMIC_RELEASE);
    for(int id=0;id<2;id++)if(pcc_thread_join(workers[id],&result)!=0||result)return 7;
    puts("200 concurrent budget exchanges linearized");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_concurrent_budget_exchange(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"gc-shared-controls",SOURCE,pcc_runtime_archive)==(
        b"200 concurrent budget exchanges linearized\n")
