"""Actual dict/set copied and grown tables use distinct owned-word addresses."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_visit_object_slots(void *,void *,void *);
static uintptr_t seen[1024];
static int count,broken;
static void witness(void *slot,int64_t role,void *ctx) {
    (void)ctx;
    if(role!=1){broken=1;return;}
    uintptr_t here=(uintptr_t)slot;
    if(!here || here>UINTPTR_MAX-7 || count>=1024){broken=1;return;}
    for(int i=0;i<count;++i) {
        uintptr_t prior=seen[i];
        if((prior>here?prior-here:here-prior)<8)broken=1;
    }
    seen[count++]=here;
}
int main(void) {
    py_gc_init();py_gc_disable();
    PyObject *child=py_list_new(0);
    PyObject *a=py_dict_new(),*b=py_dict_new(),*c=py_set_new(),*d=py_set_new();
    if(!a||!b||!c||!d||!child)return 2;
    py_list_append(child,child);
    for(int i=0;i<128;++i) {
        PyObject *key=py_int_from_i64(i);
        py_dict_set(a,key,child);
        py_set_add(c,key);
    }
    py_dict_update(b,a);
    py_set_update(d,c);
    if(py_err_occurred())return 3;
    if(!pcc_gc_visit_object_slots(a,witness,0)||count!=256)return 4;
    if(!pcc_gc_visit_object_slots(b,witness,0)||count!=512)return 5;
    if(!pcc_gc_visit_object_slots(c,witness,0)||count!=640)return 6;
    if(!pcc_gc_visit_object_slots(d,witness,0)||count!=768||broken)return 7;
    py_decref(child);
    if(py_gc_collect()!=0)return 8;
    py_dict_clear(a);
    if(py_err_occurred()||py_gc_collect()!=0)return 9;
    py_dict_clear(b);
    if(py_err_occurred()||py_gc_collect()!=1||py_gc_collect()!=0)return 10;
    py_decref(a);py_decref(b);py_decref(c);py_decref(d);
    puts("768 distinct table words; child retained then retired once");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_copied_and_grown_tables_keep_distinct_backings(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"external-table-storage",SOURCE,pcc_runtime_archive)==(
        b"768 distinct table words; child retained then retired once\n")
