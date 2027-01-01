"""A non-resurrecting finalizer observes an occupied future clear slot."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern void py_class_add_method(PyClassObject *,const char *,PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *,int32_t,PyObject *);
extern PyObject *py_instance_get_field(PyInstanceObject *,int32_t);
static int calls,occupied;
static PyObject *finalize(PyObject *self) {
    calls++;
    PyObject *v=py_instance_get_field((PyInstanceObject*)self,0);
    if(v==self)occupied++;
    if(v)py_decref(v);
    return py_None;
}
int main(void) {
    py_gc_init();py_gc_disable();
    const char *fields[]={"self"};
    PyClassObject *cls=py_class_new("RearmPhase",0,0,fields,1);
    if(!cls)return 1;
    py_class_add_method(cls,"__del__",(PyObject *)(uintptr_t)finalize);
    PyObject *obj=py_instance_new(cls);
    if(!obj)return 2;
    py_instance_set_field((PyInstanceObject *)obj,0,obj);
    PyObject *wr=py_weakref_new(obj,0);
    if(!wr)return 3;
    py_decref(obj);obj=NULL;
    if(py_gc_collect()!=1||calls!=1||occupied!=1||py_err_occurred())return 4;
    PyObject *v=py_weakref_call(wr);
    if(v!=py_None)return 5;
    py_decref(v);py_decref(wr);py_decref((PyObject *)cls);
    if(py_gc_collect()!=0||calls!=1)return 6;
    puts("occupied reference observed before recheck and reclaimed after clear");
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_real_occupied_preclear_callback_cycle(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"rearm-phase-contract",SOURCE,pcc_runtime_archive)==b"occupied reference observed before recheck and reclaimed after clear\n"
