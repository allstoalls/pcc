"""Two real registered roots may name a single cyclic object."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdio.h>
#include <stdint.h>
static PyObject *first,*second;
int main(void) {
    py_gc_init(); py_gc_disable();
    int64_t base=pcc_gc_scheduler_root_count();
    void *a=pcc_gc_scheduler_root_register_handle(&first);
    void *b=pcc_gc_scheduler_root_register_handle(&second);
    if(!a||!b||pcc_gc_scheduler_root_count()!=base+2)return 1;
    PyObject *obj=py_list_new(0);
    if(!obj)return 2;
    py_list_append(obj,obj);
    pcc_gc_store_root_take(&first,obj);
    pcc_gc_store_root(&second,first);
    obj=NULL;
    if(!first||first!=second||((PyObjectHeader *)second)->refcount!=3)return 3;
    pcc_gc_store_root(&first,NULL);
    pcc_gc_scheduler_root_unregister_handle(a);
    if(first||pcc_gc_scheduler_root_count()!=base+1||((PyObjectHeader *)second)->refcount!=2)return 4;
    if(py_gc_collect()!=0||py_list_len(second)!=1)return 5;
    PyObject *f=py_list_get(second,0);
    if(f!=second)return 6;
    py_decref(f); f=NULL;
    pcc_gc_store_root(&second,NULL);
    pcc_gc_scheduler_root_unregister_handle(b);
    if(second||pcc_gc_scheduler_root_count()!=base||py_gc_collect()!=1||py_gc_collect()!=0)return 7;
    puts("one remaining registered root preserved the cycle");
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_root_alias_roster(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"root-alias-roster",SOURCE,pcc_runtime_archive)==b"one remaining registered root preserved the cycle\n"
