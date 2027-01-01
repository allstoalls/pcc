"""A deferred last-edge callback may acquire the later actual survivor owner."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern void py_class_add_method(PyClassObject *, const char *, PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);
extern void py_gc_untrack(PyObject *);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
static uintptr_t survivor_id;
static PyObject *weak, *cb, *adopted;
static int finalized, fifo_called, weak_called, bad;
static int locked(void) {return pcc_gc_tracked_table_owned_by_current() || pcc_thread_owns_stopped_world() || pcc_thread_no_park_depth();}
static PyObject *weak_cb(PyObject *captures,PyObject *args) {
    (void)captures;(void)args;
    if(locked()||!fifo_called) bad=1;
    ++weak_called;return py_None;
}
static PyObject *finalize(PyObject *self) {
    if((uintptr_t)self!=survivor_id || weak) bad=2;
    ++finalized;
    weak=py_weakref_new(self,cb);
    py_gc_untrack(self);
    py_instance_set_field((PyInstanceObject*)self,0,py_None);
    return py_None;
}
typedef struct { PyObject_HEAD } Probe;
static void fifo_dealloc(PyObject *self) {
    ++fifo_called;
    if(locked() || finalized!=1 || !weak || adopted || weak_called) bad=3;
    else {
        adopted=py_weakref_call(weak);
        if(!adopted || adopted==py_None || (uintptr_t)adopted!=survivor_id || Py_REFCNT(adopted)!=2) bad=4;
    }
    PyObject_GC_Del(self);
}
static PyTypeObject ProbeType={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.FifoBeforeSurvivor", .tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_dealloc=fifo_dealloc, .tp_new=PyType_GenericNew};
int main(void) {
    py_gc_init();py_gc_disable();if(PyType_Ready(&ProbeType)!=0)return 2;
    const char *fields[1]={"self"};
    PyClassObject *cls=py_class_new("FifoSurvivor",0,0,fields,1);
    if(!cls)return 3;
    py_class_add_method(cls,"__del__",(PyObject*)(uintptr_t)finalize);
    PyObject *captures=py_tuple_new(0); cb=py_func_new((void*)weak_cb,captures);py_decref(captures);
    PyObject *survivor=py_instance_new(cls),*list=py_list_new(0),*probe=PyType_GenericAlloc(&ProbeType,0);
    if(!survivor||!list||!probe||!cb||py_gc_is_tracked(probe))return 4;
    survivor_id=(uintptr_t)survivor;py_instance_set_field((PyInstanceObject*)survivor,0,survivor);py_decref(survivor);
    py_list_append(list,list);py_list_append(list,probe);Py_DECREF(probe);py_decref(list);
    int64_t n=py_gc_collect();
    printf("found=%lld finalized=%d fifo=%d weak=%d bad=%d adopted=%lld\n",(long long)n,finalized,fifo_called,weak_called,bad,(long long)(adopted?Py_REFCNT(adopted):0));
    if(n!=1||finalized!=1||fifo_called!=1||weak_called||bad||!adopted||Py_REFCNT(adopted)!=1)return 5;
    PyObject *o=adopted;adopted=0;py_decref(o);
    if(weak_called!=1||bad)return 6;
    o=py_weakref_call(weak);if(o!=py_None)return 7;py_decref(o);
    if(py_gc_collect()!=0||py_err_occurred())return 8;
    py_decref(weak);py_decref(cb);py_decref((PyObject*)cls);
    puts("FIFO callback preserves later survivor; final release expires it");return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_fifo_then_survivor(tmp_path,pcc_runtime_archive):
    for i in range(5):
        assert run_witness(tmp_path,f"combined-fifo-survivor-{i}",SOURCE,pcc_runtime_archive)==(
            b"found=1 finalized=1 fifo=1 weak=0 bad=0 adopted=1\n"
            b"FIFO callback preserves later survivor; final release expires it\n")
