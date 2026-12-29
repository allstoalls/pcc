"""Observe actual weak slot roles and a quiet weak clear on a live weakref."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);
extern int64_t pcc_gc_visit_object_slots(PyObject *,void (*)(void *,int64_t,void *),void *);

typedef struct Seen {
    PyObject *wr;
    PyObject *target;
    int n,good;
} Seen;
static void visit(void *slot,int64_t role,void *context) {
    Seen *s=(Seen*)context;
    int64_t offset=(char*)slot-(char*)s->wr;
    PyObject *value=*(PyObject**)slot;
    if(s->n==0) {
        if(offset!=16 || role!=3 || value!=s->target) s->good=0;
    } else if(s->n==1) {
        if(offset!=24 || role!=1 || value) s->good=0;
    } else s->good=0;
    ++s->n;
}
static int inspect(PyObject *wr,PyObject *target) {
    Seen s={wr,target,0,1};
    return pcc_gc_visit_object_slots(wr,visit,&s)==1 && s.good && s.n==2;
}

int main(void) {
    py_gc_init(); py_gc_disable();
    const char *fields[1]={"self"};
    PyClassObject *cls=py_class_new("WeakMetadataWitness",0,0,fields,1);
    if(!cls) return 2;
    PyObject *target=py_instance_new(cls);
    if(!target) return 3;
    py_instance_set_field((PyInstanceObject*)target,0,target);
    PyObject *wr=py_weakref_new(target,0);
    if(!wr || !inspect(wr,target)) return 4;
    int64_t before=*(int64_t*)wr;
    py_decref(target);
    if(py_gc_collect()!=1 || !inspect(wr,0) || *(int64_t*)wr!=before) return 5;
    PyObject *got=py_weakref_call(wr);
    if(got!=py_None || py_err_occurred()) return 6;
    py_decref(got);
    if(py_gc_collect()!=0 || !inspect(wr,0) || *(int64_t*)wr!=before) return 7;
    printf("weak-metadata roles=3,1 count-unchanged\n");
    py_decref(wr);
    py_decref((PyObject*)cls);
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_weak_metadata_quiet_frame(tmp_path, pcc_runtime_archive):
    result = run_witness(tmp_path, "weak-metadata-frame", SOURCE, pcc_runtime_archive)
    assert result == b"weak-metadata roles=3,1 count-unchanged\n"
