"""Ordinary private and concurrent-mode field stores conserve counted owners."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern void pcc_thread_safepoint(void);
extern void pcc_thread_safepoint_turn(void);
extern int32_t pcc_gc_counts_alone(void);
static int ready,finish;
static void *peer(void *unused) {
    (void)unused;
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&finish,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    return NULL;
}
static int64_t refs(PyObject *o) {
    return __atomic_load_n(&((PyObjectHeader*)o)->refcount,__ATOMIC_RELAXED);
}
static int check(PyObject *owner,PyObject **slot,PyObject *a,PyObject *b,int shared) {
    if(refs(a)!=2||refs(b)!=2||*slot)return 1;
    if(shared)pcc_gc_store_field_ptr(owner,slot,a);else pcc_gc_store_ptr(owner,slot,a);
    if(*slot!=a||refs(a)!=3||refs(b)!=2)return 2;
    if(shared)pcc_gc_store_field_ptr(owner,slot,b);else pcc_gc_store_ptr(owner,slot,b);
    if(*slot!=b||refs(a)!=2||refs(b)!=3)return 3;
    if(shared)pcc_gc_store_field_ptr(owner,slot,b);else pcc_gc_store_ptr(owner,slot,b);
    if(*slot!=b||refs(a)!=2||refs(b)!=3)return 4;
    if(shared)pcc_gc_store_field_ptr(owner,slot,NULL);else pcc_gc_store_ptr(owner,slot,NULL);
    return *slot||refs(a)!=2||refs(b)!=2?5:0;
}
int main(void) {
    py_gc_init();py_gc_disable();
    const char *fields[]={"value"};
    PyClassObject *cls=py_class_new("FieldMoves",0,0,fields,1);
    PyObject *owner=py_instance_new(cls),*a=py_list_new(0),*b=py_list_new(0);
    if(!owner||!a||!b)return 10;
    PyObject **slot=(PyObject **)((unsigned char *)owner+24);
    py_list_append(a,a);py_list_append(b,b);
    if(check(owner,slot,a,b,0))return 11;
    void *thread=NULL;
    if(pcc_thread_start(&thread,peer,NULL))return 12;
    while(!__atomic_load_n(&ready,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    if(pcc_gc_counts_alone()!=0||check(owner,slot,a,b,1))return 13;
    py_decref(a);py_decref(b);
    if(py_gc_collect()!=2||py_gc_collect()!=0)return 14;
    __atomic_store_n(&finish,1,__ATOMIC_RELEASE);
    if(pcc_thread_join(thread,NULL))return 15;
    py_decref(owner);py_decref((PyObject *)cls);
    puts("private and concurrent-mode field stores preserve both counts");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_field_moves_conserve_counted_owners(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"mutator-field-moves",SOURCE,pcc_runtime_archive)==(
        b"private and concurrent-mode field stores preserve both counts\n")
