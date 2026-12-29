"""A temporary tracking transition in a finalizer may defer a collection.

The object must still be reclaimed without another finalizer call. Snapshot
identity checks do not dereference an object after any collection.
"""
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
extern void py_gc_track(PyObject*);
extern void py_gc_untrack(PyObject*);
static int mode,called,valid;
static PyObject *finalize(PyObject *self) {
    called++;
    if(mode) {
        py_gc_untrack(self);
        if(py_gc_is_tracked(self)) valid=0;
        py_gc_track(self);
        if(!py_gc_is_tracked(self)) valid=0;
    }
    return py_None;
}
static int observed(uintptr_t key) {
    PyObject *snapshot=py_gc_get_objects();
    if(!snapshot) return -1;
    int seen=0;
    for(int64_t i=0;i<py_list_len(snapshot);++i) {
        PyObject *item=py_list_get(snapshot,i);
        if((uintptr_t)item==key) ++seen;
        if(item) py_decref(item);
    }
    py_decref(snapshot);
    return seen;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    for(mode=0;mode<2;++mode) {
        called=0;valid=1;
        const char *fields[1]={"self"};
        PyClassObject *cls=py_class_new("RetrackWitness",0,0,fields,1);
        if(!cls) return 2;
        py_class_add_method(cls,"__del__",(PyObject *)(uintptr_t)finalize);
        PyObject *item=py_instance_new(cls);
        if(!item) return 3;
        uintptr_t key=(uintptr_t)item;
        py_instance_set_field((PyInstanceObject*)item,0,item);
        py_decref(item);
        int64_t first=py_gc_collect();
        int first_live=observed(key);
        int64_t second=py_gc_collect();
        int second_live=observed(key);
        int64_t third=py_gc_collect();
        int third_live=observed(key);
        printf("mode %d finalized %d valid %d collections %lld %lld %lld live %d %d %d\n",
            mode,called,valid,(long long)first,(long long)second,(long long)third,first_live,second_live,third_live);
        fflush(stdout);
        py_decref((PyObject*)cls);
        if(py_err_occurred()) return 4;
    }
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_finalizer_retrack_is_conservative(tmp_path, pcc_runtime_archive):
    result = run_witness(tmp_path, "finalizer-retrack", SOURCE, pcc_runtime_archive)
    lines = result.decode().splitlines()
    assert lines[0] == "mode 0 finalized 1 valid 1 collections 1 0 0 live 0 0 0"
    # Either immediate collection or a conservative delay is permitted.
    # The second collection must leave no tracked instance behind.
    assert lines[1] in (
        "mode 1 finalized 1 valid 1 collections 0 1 0 live 1 0 0",
        "mode 1 finalized 1 valid 1 collections 1 0 0 live 0 0 0",
    )
    assert len(lines) == 2
