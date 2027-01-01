"""A successful ordinary raw allocation publishes exactly one counted object."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_py_gc_managed_pointer_count;
static int64_t refs(PyObject *o) {
    return __atomic_load_n(&((PyObjectHeader*)o)->refcount,__ATOMIC_RELAXED);
}
int main(void) {
    py_gc_init();py_gc_disable();
    PyObject *old=pcc_gc_alloc(32768,PY_TYPE_LIST,0);
    if(!old||refs(old)!=1||!pcc_gc_pointer_is_managed(old))return 10;
    int64_t base=pcc_py_gc_managed_pointer_count;
    for(int i=0;i<100;i++){
        PyObject *fresh=pcc_gc_alloc(32768,PY_TYPE_LIST,0);
        if(!fresh||fresh==old||refs(fresh)!=1||refs(old)!=1)return 11;
        if(!pcc_gc_pointer_is_managed(fresh)||!pcc_gc_pointer_is_managed(old)||
           pcc_py_gc_managed_pointer_count!=base+1)return 12;
        py_incref(fresh);
        if(refs(fresh)!=2||refs(old)!=1)return 13;
        py_decref(fresh);
        if(refs(fresh)!=1||refs(old)!=1)return 14;
        py_decref(fresh);
        if(pcc_py_gc_managed_pointer_count!=base||refs(old)!=1||
           !pcc_gc_pointer_is_managed(old))return 15;
    }
    py_decref(old);
    if(pcc_py_gc_managed_pointer_count!=base-1)return 16;
    puts("fresh ordinary raw headers and registry counts agree");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_raw_birth_count_and_existing_headers(tmp_path,pcc_runtime_archive):
    for _ in range(5):
        assert run_witness(tmp_path,"raw-birth-count",SOURCE,pcc_runtime_archive)==(
            b"fresh ordinary raw headers and registry counts agree\n")
