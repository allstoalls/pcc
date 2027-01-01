"""Actual version-two owned slots skip null and constant words."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
extern void *pcc_rt_object_alloc(const void *,int64_t);
extern void pcc_rt_object_free(void *);
extern int64_t pcc_gc_visit_object_slots(void *,void *,void *);
extern int64_t pcc_gc_visit_object_slots_slice(void *,int64_t,int64_t,void *,void *,void *);
static const int64_t empty_desc[]={2,32,0,32,0,0,0};
static const int64_t array_desc[]={2,32,8,32,0,1,0};
struct Seen {void *owner;int n;int bad;uintptr_t addr[4];};
static void seen(void *slot,int64_t role,void *arg) {
    struct Seen *t=arg;
    if(role!=1||t->n>=4) {t->bad=1;return;}
    t->addr[t->n++]=(uintptr_t)slot;
}
int main(void) {
    py_gc_init();py_gc_disable();
    PyObject *child=pcc_rt_object_alloc(empty_desc,0);
    PyObject *array=pcc_rt_object_alloc(array_desc,4);
    if(!child||!array)return 2;
    uintptr_t *slots=(uintptr_t *)((unsigned char *)array+32);
    py_incref(child);py_incref(child);
    slots[0]=(uintptr_t)child;slots[1]=0;slots[2]=1;slots[3]=(uintptr_t)child;
    struct Seen whole={array,0,0,{0}};
    if(!pcc_gc_visit_object_slots(array,seen,&whole)||whole.bad||whole.n!=2||
       whole.addr[0]!=(uintptr_t)&slots[0]||whole.addr[1]!=(uintptr_t)&slots[3])return 3;
    struct Seen parts={array,0,0,{0}};int64_t cursor=0,examined=0;
    while(cursor>=0) {
        int64_t state[2]={-1,0};
        if(!pcc_gc_visit_object_slots_slice(array,cursor,1,seen,&parts,state)||state[1]!=1)return 4;
        examined+=state[1];cursor=state[0];
    }
    if(examined!=4||parts.bad||parts.n!=2||memcmp(parts.addr,whole.addr,2*sizeof(uintptr_t)))return 5;
    if(((PyObjectHeader*)child)->refcount!=3||py_gc_collect()!=0)return 6;
    slots[0]=0;py_decref(child);slots[3]=0;py_decref(child);slots[2]=0;
    if(((PyObjectHeader*)child)->refcount!=1)return 7;
    const int64_t *empty=empty_desc;
    memcpy((unsigned char*)array+16,&empty,sizeof(empty));
    pcc_rt_object_free(array);pcc_rt_object_free(child);
    puts("four counted ordinals, two distinct physical owned slots");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_counted_descriptor_owned_slots(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"counted-descriptor-addresses",SOURCE,pcc_runtime_archive)==(
        b"four counted ordinals, two distinct physical owned slots\n")
