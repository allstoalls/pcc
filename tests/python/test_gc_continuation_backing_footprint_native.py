"""Two real continuations have separate chunk and slot backing allocations."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
extern int64_t pcc_gc_visit_object_slots_slice(PyObject *,int64_t,int64_t,void (*)(void *,int64_t,void *),void *,int64_t *);
static void *word(void *p,int o) { void *v; memcpy(&v,(char *)p+o,sizeof(v)); return v; }
static int visited,bad;
static void observe(void *slot,int64_t role,void *buffer) {
    if(role!=1 || slot!=(char *)buffer+visited*8)bad=1;
    visited++;
}
static int check(PyObject *cont,void *buffer) {
    int64_t state[2]={0}; visited=0;bad=0;
    return pcc_gc_visit_object_slots_slice(cont,0,128,observe,buffer,state)==1 && !bad && visited==2 && state[0]==-1 && state[1]==2;
}
static int64_t resume(PyObject *thread,PyObject *cont) {(void)thread;(void)cont;return 0;}
int main(void) {
    py_gc_init();py_gc_disable();
    int32_t map[]={2};
    PyObject *value=py_list_new(0);
    if(!value)return 1;
    py_list_append(value,value);
    PyObject *slots[]={value,value};
    PyObject *a=py_continuation_new_typed(map,slots,(void *)&resume),*b=py_continuation_new_typed(map,slots,(void *)&resume);
    if(!a||!b||a==b)return 2;
    void *ca=word(a,24),*cb=word(b,24),*sa=word(ca,16),*sb=word(cb,16);
    if(!ca||!cb||ca==cb||!sa||!sb||sa==sb||!check(a,sa)||!check(b,sb))return 3;
    if(((PyObjectHeader *)value)->refcount!=6||py_gc_collect()!=0)return 4;
    py_decref(a);a=NULL;
    if(((PyObjectHeader *)value)->refcount!=4||!check(b,sb))return 5;
    py_decref(b);b=NULL;
    if(((PyObjectHeader *)value)->refcount!=2)return 6;
    py_decref(value);value=NULL;slots[0]=NULL;slots[1]=NULL;
    if(py_gc_collect()!=1||py_gc_collect()!=0)return 7;
    puts("two continuation slot buffers are distinct and release four owned words");
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_continuation_backing_and_reclamation(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"continuation-backing",SOURCE,pcc_runtime_archive)==b"two continuation slot buffers are distinct and release four owned words\n"
