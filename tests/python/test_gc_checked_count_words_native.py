"""Observe actual checked zero-count handoff and resurrection in a valid callback."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern void pcc_thread_safepoint(void);
extern void pcc_thread_safepoint_turn(void);
extern int32_t pcc_gc_counts_alone(void);
typedef struct { PyObject_HEAD } Probe;
static PyObject *saved;
static int called,bad,ready,done;
static void *peer(void *unused) {
    (void)unused;
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&done,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    return NULL;
}
static int traverse(PyObject *self,visitproc visit,void *arg) {
    (void)self;(void)visit;(void)arg;return 0;
}
static void dealloc(PyObject *self) {
    ++called;
    if(Py_REFCNT(self)!=0||!pcc_gc_pointer_is_managed(self)||
       pcc_thread_owns_stopped_world()||pcc_thread_no_park_depth())bad=1;
    if(called==1){
        py_incref(self);
        if(Py_REFCNT(self)!=1)bad=1;
        saved=self;
    }
    PyObject_GC_Del(self);
}
static PyTypeObject ProbeType={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.CheckedCount",
    .tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,
    .tp_dealloc=dealloc,
    .tp_new=PyType_GenericNew,
};
int main(void) {
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&ProbeType)!=0)return 10;
    PyObject *obj=PyType_GenericAlloc(&ProbeType,0);
    if(!obj||Py_REFCNT(obj)!=1)return 11;
    void *thread=NULL;
    if(pcc_thread_start(&thread,peer,NULL))return 12;
    while(!__atomic_load_n(&ready,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    if(pcc_gc_counts_alone()!=0)return 13;
    py_incref(obj);
    if(Py_REFCNT(obj)!=2)return 14;
    py_decref(obj);
    if(Py_REFCNT(obj)!=1||called)return 15;
    py_decref(obj);obj=NULL;
    if(!saved||called!=1||bad||Py_REFCNT(saved)!=1||!pcc_gc_pointer_is_managed(saved))return 16;
    PyObject *again=saved;saved=NULL;
    py_decref(again);again=NULL;
    if(called!=2||bad||saved)return 17;
    __atomic_store_n(&done,1,__ATOMIC_RELEASE);
    if(pcc_thread_join(thread,NULL))return 18;
    puts("checked terminal count and live resurrection agree");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_checked_count_zero_and_live_resurrection(tmp_path,pcc_runtime_archive):
    for _ in range(5):
        assert run_witness(tmp_path,"checked-count-words",SOURCE,pcc_runtime_archive)==(
            b"checked terminal count and live resurrection agree\n")
