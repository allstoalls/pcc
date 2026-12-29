"""A single collection must retire only the non-resurrected member."""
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
extern int64_t pcc_gc_tracked_table_owned_by_current(void);

static uintptr_t identity[2];
static PyObject *before[2], *during[2], *early[2], *saved;
static int finalized[2], callbacks, broken;

static int points(PyObject *wr, PyObject *target) {
    PyObject *got = py_weakref_call(wr);
    int ok = got == target;
    if (got) py_decref(got);
    return ok;
}

static PyObject *weak_callback(PyObject *captures, PyObject *args) {
    (void)captures;
    PyObject *wr=py_tuple_get(args,0);
    if((wr!=early[0] && wr!=early[1]) || !points(wr,py_None)) broken=1;
    if(pcc_thread_owns_stopped_world() || pcc_gc_tracked_table_owned_by_current()) broken=1;
    if(wr) py_decref(wr);
    ++callbacks;
    return py_None;
}

static PyObject *finalize(PyObject *self) {
    int i = (uintptr_t)self == identity[0] ? 0 : 1;
    if((uintptr_t)self!=identity[i] || callbacks!=2 || !points(before[i],self) ||
        !points(early[i],py_None) || pcc_thread_owns_stopped_world() ||
        pcc_gc_tracked_table_owned_by_current()) broken=1;
    ++finalized[i];
    during[i]=py_weakref_new(self,0);
    if(!during[i] || !points(during[i],self)) broken=1;
    if(i==0) { py_incref(self); saved=self; }
    return py_None;
}

int main(void) {
    py_gc_init(); py_gc_disable();
    const char *fields[1]={"self"};
    PyClassObject *cls=py_class_new("MixedVerdict",0,0,fields,1);
    if(!cls) return 2;
    py_class_add_method(cls,"__del__",(PyObject *)(uintptr_t)finalize);
    PyObject *captures=py_tuple_new(0);
    PyObject *cb=py_func_new((void *)weak_callback,captures);
    py_decref(captures);
    if(!cb) return 3;
    PyObject *items[2]={0,0};
    for(int i=0;i<2;++i) {
        items[i]=py_instance_new(cls);
        if(!items[i]) return 4;
        identity[i]=(uintptr_t)items[i];
        py_instance_set_field((PyInstanceObject *)items[i],0,items[i]);
        before[i]=py_weakref_new(items[i],0);
        early[i]=py_weakref_new(items[i],cb);
        if(!before[i] || !early[i] || !points(before[i],items[i])) return 5;
    }
    py_decref(cb);
    for(int i=0;i<2;++i) py_decref(items[i]);
    int64_t first=py_gc_collect();
    if(first!=1 || broken || callbacks!=2 || finalized[0]!=1 || finalized[1]!=1 || !saved ||
        (uintptr_t)saved!=identity[0] || !py_gc_is_tracked(saved) ||
        !points(before[0],saved) || !points(during[0],saved) ||
        !points(before[1],py_None) || !points(during[1],py_None) ||
        !points(early[0],py_None) || !points(early[1],py_None) || py_err_occurred()) return 6;
    PyObject *rescue=saved; saved=0;
    py_decref(rescue);
    int64_t second=py_gc_collect();
    if(second!=1 || broken || callbacks!=2 || finalized[0]!=1 || finalized[1]!=1 || saved ||
       !points(before[0],py_None) || !points(during[0],py_None) || py_err_occurred()) return 7;
    for(int i=0;i<2;++i) {
        py_decref(before[i]); py_decref(during[i]); py_decref(early[i]);
    }
    py_decref((PyObject *)cls);
    printf("mixed-recheck 2-callbacks 2-finalizers 1-kept 1-retired then 1-retired\n");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_recheck_selective_late_clear_and_disposal(tmp_path, pcc_runtime_archive):
    output = run_witness(tmp_path, "rechecked-disposal", SOURCE, pcc_runtime_archive)
    assert output == b"mixed-recheck 2-callbacks 2-finalizers 1-kept 1-retired then 1-retired\n"
