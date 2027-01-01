"""A later dropped row retains its actual owner while an earlier callback runs."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern void py_class_add_method(PyClassObject *, const char *, PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);
extern void py_gc_untrack(PyObject *);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
static uintptr_t ids[2];
static PyObject *weak[2], *cb, *adopted;
static int finalized, called, bad, adopted_row=-1;
static PyObject *weak_cb(PyObject *captures, PyObject *args) {
    (void)captures; (void)args;
    if(pcc_gc_tracked_table_owned_by_current() || pcc_thread_owns_stopped_world() || pcc_thread_no_park_depth()) bad=1;
    int n=++called;
    if(n==1) {
        if(finalized!=2 || !weak[0] || !weak[1]) { bad=2; return py_None; }
        for(int i=0;i<2;i++) {
            PyObject *o=py_weakref_call(weak[i]);
            if(o==py_None) { py_decref(o); continue; }
            if(!o || (uintptr_t)o!=ids[i] || adopted) { bad=3; if(o) py_decref(o); continue; }
            adopted=o; adopted_row=i;
            /* One private survivor credit and this newly acquired owner. */
            if(((PyObjectHeader*)o)->refcount!=2) bad=4;
        }
        if(!adopted) bad=5;
    }
    return py_None;
}
static PyObject *finalize(PyObject *self) {
    int i=(uintptr_t)self==ids[0]?0:1;
    if((uintptr_t)self!=ids[i] || weak[i]) bad=6;
    finalized++;
    weak[i]=py_weakref_new(self,cb);
    py_gc_untrack(self);
    py_instance_set_field((PyInstanceObject*)self,0,py_None);
    return py_None;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    const char *fields[1]={"self"};
    PyClassObject *cls=py_class_new("InterleavedTail",0,0,fields,1);
    py_class_add_method(cls,"__del__",(PyObject*)(uintptr_t)finalize);
    PyObject *captures=py_tuple_new(0);
    cb=py_func_new((void*)weak_cb,captures);
    py_decref(captures);
    if(!cls || !cb) return 2;
    for(int i=0;i<2;i++) {
        PyObject *o=py_instance_new(cls);
        if(!o) return 3;
        ids[i]=(uintptr_t)o;
        py_instance_set_field((PyInstanceObject*)o,0,o);
        py_decref(o);
    }
    int64_t removed=py_gc_collect();
    printf("collect=%lld finalized=%d callbacks=%d bad=%d adopted=%d count=%lld\n",(long long)removed,finalized,called,bad,adopted_row,(long long)(adopted?((PyObjectHeader*)adopted)->refcount:0));
    if(removed!=0 || finalized!=2 || called!=1 || bad || !adopted || ((PyObjectHeader*)adopted)->refcount!=1) return 4;
    PyObject *owner=adopted; adopted=0; py_decref(owner);
    if(called!=2 || bad) return 5;
    for(int i=0;i<2;i++) {
        PyObject *o=py_weakref_call(weak[i]);
        if(o!=py_None) return 6;
        py_decref(o); py_decref(weak[i]);
    }
    if(py_gc_collect()!=0 || py_err_occurred()) return 7;
    py_decref(cb);py_decref((PyObject*)cls);
    puts("second callback follows external release; both identities expired");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_tail_callback_observes_later_private_owner(tmp_path,pcc_runtime_archive):
    for i in range(5):
        result=run_witness(tmp_path,f"interleaved-tail-{i}",SOURCE,pcc_runtime_archive)
        assert result in tuple(
            f"collect=0 finalized=2 callbacks=1 bad=0 adopted={row} count=1\nsecond callback follows external release; both identities expired\n".encode()
            for row in range(2)
        )
