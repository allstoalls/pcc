"""The real shared field swap retains one owner per physical strong slot."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern void pcc_thread_safepoint(void);
extern void pcc_thread_safepoint_turn(void);
extern int32_t pcc_gc_counts_alone(void);
extern int32_t pcc_gc_list_container_mode;
extern int32_t pcc_gc_refcount_atomic;
extern int32_t pcc_diagnostics_runtime_log_fast_state;
static PyObject *owner,*a,*b,**moving,**stable;
static int ready,go;
static int64_t refs(PyObject *o) {
    return __atomic_load_n(&((PyObjectHeader*)o)->refcount,__ATOMIC_RELAXED);
}
static int writes(int offset) {
    if(pcc_gc_counts_alone()!=0||!pcc_gc_list_container_mode||
       !pcc_gc_refcount_atomic||pcc_diagnostics_runtime_log_fast_state!=0)return 1;
    for(int i=0;i<4000;i++){
        pcc_gc_store_field_ptr(owner,moving,(i+offset)&1?a:b);
        if((i&63)==0)pcc_thread_safepoint();
    }
    return 0;
}
static void *peer(void *unused) {
    (void)unused;
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    return (void*)(intptr_t)writes(1);
}
int main(void) {
    py_gc_init();py_gc_disable();
    const char *fields[]={"moving","stable"};
    PyClassObject *cls=py_class_new("FieldPublication",0,0,fields,2);
    owner=py_instance_new(cls);a=py_list_new(0);b=py_list_new(0);
    if(!owner||!a||!b)return 10;
    moving=(PyObject **)((unsigned char *)owner+24);
    stable=(PyObject **)((unsigned char *)owner+32);
    if(*moving||*stable)return 11;
    py_list_append(a,a);py_list_append(b,b);
    pcc_gc_store_ptr(owner,stable,a);pcc_gc_store_ptr(owner,moving,a);
    if(refs(a)!=4||refs(b)!=2)return 12;
    void *thread=NULL,*result=NULL;
    if(pcc_thread_start(&thread,peer,NULL))return 13;
    while(!__atomic_load_n(&ready,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    __atomic_store_n(&go,1,__ATOMIC_RELEASE);
    int err=writes(0);
    if(pcc_thread_join(thread,&result)||err||result)return 14;
    if(*stable!=a||(*moving!=a&&*moving!=b))return 15;
    if(refs(a)!=3+(*moving==a)||refs(b)!=2+(*moving==b))return 16;
    if(py_gc_collect()!=0)return 17;
    pcc_gc_store_field_ptr(owner,moving,NULL);pcc_gc_store_field_ptr(owner,stable,NULL);
    if(*moving||*stable||refs(a)!=2||refs(b)!=2)return 18;
    py_decref(a);py_decref(b);
    if(py_gc_collect()!=2||py_gc_collect()!=0)return 19;
    py_decref(owner);py_decref((PyObject*)cls);
    puts("two physical slots preserve exact counted multiplicity");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_concurrent_field_publication_preserves_duplicate_slot_counts(tmp_path,pcc_runtime_archive):
    for _ in range(5):
        assert run_witness(tmp_path,"field-publication",SOURCE,pcc_runtime_archive)==(
            b"two physical slots preserve exact counted multiplicity\n")
