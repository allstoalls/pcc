"""Ordinary counted-root publication keeps duplicate registered credits exact."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern void pcc_thread_safepoint(void);
extern void pcc_thread_safepoint_turn(void);
extern int32_t pcc_gc_counts_alone(void);
extern int32_t pcc_gc_refcount_atomic;
extern int32_t pcc_diagnostics_runtime_log_fast_state;
static PyObject *first,*second;
static int ready,done;
static void *peer(void *unused) {
    (void)unused;
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&done,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    return NULL;
}
static int64_t rc(PyObject *obj) {
    return __atomic_load_n(&((PyObjectHeader*)obj)->refcount,__ATOMIC_RELAXED);
}
int main(void) {
    py_gc_init();py_gc_disable();
    PyObject *a=py_list_new(0),*b=py_list_new(0);
    if(!a||!b)return 13;
    void *thread=NULL;
    if(pcc_thread_start(&thread,peer,NULL))return 10;
    while(!__atomic_load_n(&ready,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    if(pcc_gc_counts_alone()!=0||!pcc_gc_refcount_atomic||pcc_diagnostics_runtime_log_fast_state!=0)return 11;
    int64_t base=pcc_gc_scheduler_root_count();
    void *f=pcc_gc_scheduler_root_register_handle(&first);
    void *s=pcc_gc_scheduler_root_register_handle(&second);
    if(!f||!s||pcc_gc_scheduler_root_count()!=base+2)return 12;
    py_list_append(a,a);py_list_append(b,b);
    pcc_gc_store_root(&first,a);pcc_gc_store_root(&second,a);
    if(first!=a||second!=a||rc(a)!=4||rc(b)!=2)return 14;
    for(int i=0;i<100;i++){
        pcc_gc_store_root(&second,b);
        if(first!=a||second!=b||rc(a)!=3||rc(b)!=3)return 15;
        if(py_gc_collect()!=0)return 16;
        pcc_gc_store_root(&second,a);
        if(first!=a||second!=a||rc(a)!=4||rc(b)!=2)return 17;
    }
    pcc_gc_store_root(&second,b);py_decref(a);py_decref(b);a=b=NULL;
    if(rc(first)!=2||rc(second)!=2||py_gc_collect()!=0)return 18;
    pcc_gc_store_root(&first,NULL);pcc_gc_scheduler_root_unregister_handle(f);
    if(first||py_gc_collect()!=1||rc(second)!=2||py_list_len(second)!=1)return 19;
    pcc_gc_store_root(&second,NULL);pcc_gc_scheduler_root_unregister_handle(s);
    if(second||pcc_gc_scheduler_root_count()!=base||py_gc_collect()!=1||py_gc_collect()!=0)return 20;
    __atomic_store_n(&done,1,__ATOMIC_RELEASE);
    if(pcc_thread_join(thread,NULL))return 21;
    puts("registered root credits follow each physical replacement");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_registered_root_publication_preserves_each_count(tmp_path,pcc_runtime_archive):
    for _ in range(5):
        assert run_witness(tmp_path,"root-publication-ledger",SOURCE,pcc_runtime_archive)==(
            b"registered root credits follow each physical replacement\n")
