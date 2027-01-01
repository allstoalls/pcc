"""Native C API type identity and actual wrapper/callable cyclic ownership."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "Python.h"
#include <stdio.h>
typedef struct { PyObject_HEAD PyObject *wrapper; } Owner;
static int called;
static PyObject *call(PyObject *self,PyObject *args,PyObject *kw) {
    (void)args;(void)kw;return Py_NewRef(self);
}
static int traverse(PyObject *self,visitproc visit,void *arg) {
    Owner *o=(Owner*)self;Py_VISIT(o->wrapper);return 0;
}
static int clear(PyObject *self) {
    Owner *o=(Owner*)self;Py_CLEAR(o->wrapper);return 0;
}
static void dealloc(PyObject *self) {
    ++called;PyObject_GC_UnTrack(self);clear(self);PyObject_GC_Del(self);
}
static PyTypeObject OwnerType={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.MethodCycle",
    .tp_basicsize=sizeof(Owner),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_call=call,
    .tp_traverse=traverse,
    .tp_clear=clear,
    .tp_dealloc=dealloc,
    .tp_new=PyType_GenericNew,
};
int main(void) {
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&OwnerType)!=0)return 10;
    Owner *owner=(Owner*)PyType_GenericAlloc(&OwnerType,0);
    if(!owner||!PyCallable_Check((PyObject*)owner))return 11;
    PyObject *wrapper=PyInstanceMethod_New((PyObject*)owner);
    if(!wrapper)return 12;
    if(Py_TYPE(wrapper)!=&PyInstanceMethod_Type){
        Py_DECREF(wrapper);Py_DECREF((PyObject*)owner);return 13;
    }
    if(PyInstanceMethod_Function(wrapper)!=(PyObject*)owner)return 14;
    pcc_gc_store_ptr((PyObject*)owner,&owner->wrapper,wrapper);
    Py_DECREF(wrapper);wrapper=NULL;
    if(py_gc_collect()!=0||called||!owner->wrapper)return 15;
    Py_DECREF((PyObject*)owner);owner=NULL;
    int64_t collected=py_gc_collect();
    if(collected<1||called!=1||py_gc_collect()!=0)return 16;
    puts("instance-method type and owned cycle agree");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_instance_method_type_and_cycle_native(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"instance-method-layout",SOURCE,pcc_runtime_archive)==(
        b"instance-method type and owned cycle agree\n")
