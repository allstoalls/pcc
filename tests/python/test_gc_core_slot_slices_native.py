"""Actual managed container owners and the bounded slot traversal."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

PROGRAM=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
extern int64_t pcc_gc_visit_object_slots(void *,void *,void *);
extern int64_t pcc_gc_visit_object_slots_slice(void *,int64_t,int64_t,void *,void *,void *);

struct Trace { void *addr[64]; PyObject *value[64]; int role[64]; int count; };
static void observe(void *slot,int64_t role,void *ctx) {
    struct Trace *t=(struct Trace *)ctx;
    int i=t->count++;
    if(i<64) {
        t->addr[i]=slot; t->role[i]=(int)role;
        memcpy(&t->value[i],slot,8);
    }
}
static int snapshot(PyObject *o,struct Trace *whole,int64_t positions,int visits) {
    memset(whole,0,sizeof(*whole));
    if(!pcc_gc_visit_object_slots(o,observe,whole)||whole->count!=visits)return 0;
    for(int i=0;i<visits;i++) {
        if(whole->role[i]!=1)return 0;
        for(int j=0;j<i;j++)if(whole->addr[i]==whole->addr[j])return 0;
    }
    for(int limit=1;limit<=3;limit++) {
        struct Trace partial={0};
        int64_t cursor=0,examined=0;
        for(int k=0;k<128;k++) {
            int64_t state[2]={-9,-9};
            if(!pcc_gc_visit_object_slots_slice(o,cursor,limit,observe,&partial,state))return 0;
            if(state[1]<0||state[1]>limit)return 0;
            examined+=state[1];
            if(state[0]<0)break;
            if(state[0]<=cursor)return 0;
            cursor=state[0];
        }
        if(examined!=positions||partial.count!=visits)return 0;
        for(int i=0;i<visits;i++)
            if(partial.addr[i]!=whole->addr[i]||partial.value[i]!=whole->value[i]||
               partial.role[i]!=whole->role[i])return 0;
    }
    return 1;
}
static PyObject *cycle(void) {
    PyObject *o=py_list_new(0);
    if(o)py_list_append(o,o);
    return o;
}
int main(void) {
    py_gc_init();py_gc_disable();
    PyObject *a=cycle(),*b=cycle(),*c=cycle(),*d=cycle();
    if(!a||!b||!c||!d)return 1;
    PyObject *list=py_list_new(0);
    py_list_append(list,a);py_list_append(list,b);
    PyObject *tuple=py_tuple_from_list(list);
    PyObject *dict=py_dict_new(),*set=py_set_new();
    PyObject *one=py_int_from_i64(1),*two=py_int_from_i64(2);
    py_dict_set(dict,one,c);py_dict_set(dict,two,d);
    if(py_dict_del(dict,two)!=0)return 2;
    py_set_add(set,one);py_set_add(set,two);
    py_set_remove(set,one);
    struct Trace t;
    if(!snapshot(list,&t,2,2)||t.value[0]!=a||t.value[1]!=b)return 3;
    if(!snapshot(tuple,&t,2,2)||t.value[0]!=a||t.value[1]!=b)return 4;
    int64_t dict_used=0,set_capacity=0;
    memcpy(&dict_used,(unsigned char *)dict+48,8);
    memcpy(&set_capacity,(unsigned char *)set+24,8);
    if(!snapshot(dict,&t,dict_used*2,2)||t.value[0]!=c||t.value[1]!=one)return 5;
    if(!snapshot(set,&t,set_capacity,1)||t.value[0]!=two)return 6;
    py_decref(a);py_decref(b);py_decref(c);py_decref(d);
    if(py_gc_collect()!=1)return 7; // deleted dict value is the only dead cycle
    if(py_list_len(a)!=1||py_list_len(b)!=1||py_list_len(c)!=1)return 8;
    py_decref(list);py_decref(tuple);py_decref(dict);py_decref(set);
    if(py_gc_collect()!=3||py_gc_collect()!=0)return 9;
    puts("live list/tuple/dict/set slices matched owners; deleted cycle 1 then remaining 3");
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_container_slots_and_exact_reclamation(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"gc-core-slots",PROGRAM,pcc_runtime_archive)==(
        b"live list/tuple/dict/set slices matched owners; deleted cycle 1 then remaining 3\n")
