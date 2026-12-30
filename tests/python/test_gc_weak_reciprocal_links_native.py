"""Observe actual ordinary weakref and directory rows only under graph lease."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
extern void *pcc_gc_index_py_find(void **,int64_t *,void *,int64_t);
extern void *py_weakref_head;
extern void *pcc_weak_target_slots;
extern void *pcc_weak_reverse_slots;
extern int64_t pcc_weak_target_cap,pcc_weak_reverse_cap;
static int calls=0;
static PyObject *entry(PyObject *captures,PyObject *args) {
    (void)captures;(void)args;
    ++calls;
    return py_int_from_i64(0);
}
static void *at(void *base,int off) {
    void *value=0;
    memcpy(&value,(char *)base+off,sizeof(value));
    return value;
}
static int check_main(void **refs,int n) {
    void *row=py_weakref_head,*previous=0;
    for(int i=0;i<n;i++) {
        if(!row || row!=refs[i] || at(row,32)!=previous) return 0;
        previous=row;row=at(row,40);
    }
    if(row) return 0;
    row=previous;
    for(int i=n-1;i>=0;i--) {
        if(row!=refs[i]) return 0;
        row=at(row,32);
    }
    return row==0;
}
static int check_bucket(void *target,void **refs,int n) {
    void *row=pcc_gc_index_py_find(&pcc_weak_target_slots,&pcc_weak_target_cap,target,1);
    void *previous=0;
    for(int i=0;i<n;i++) {
        if(!row || at(row,0)!=refs[i] || at(row,8)!=target || at(row,16)!=previous)
            return 0;
        if(pcc_gc_index_py_find(&pcc_weak_reverse_slots,&pcc_weak_reverse_cap,refs[i],1)!=row)
            return 0;
        previous=row;row=at(row,24);
    }
    if(row) return 0;
    row=previous;
    for(int i=n-1;i>=0;i--) {
        if(!row || at(row,0)!=refs[i]) return 0;
        row=at(row,16);
    }
    return row==0;
}
int main(void) {
    py_gc_init();
    py_gc_disable();
    int32_t map=8;
    PyObject *roots[8]={0};
    pcc_gc_frame_enter(&map,roots);
    pcc_gc_store_root_take(&roots[0],py_tuple_new(0));
    pcc_gc_store_root_take(&roots[1],py_func_new_named((void *)entry,roots[0],"target-a"));
    pcc_gc_store_root_take(&roots[2],py_func_new_named((void *)entry,roots[0],"target-b"));
    pcc_gc_store_root_take(&roots[3],py_func_new_named((void *)entry,roots[0],"callback"));
    if(!roots[0]||!roots[1]||!roots[2]||!roots[3]) return 10;
    pcc_gc_store_root_take(&roots[4],py_weakref_new(roots[1],roots[3]));
    pcc_gc_store_root_take(&roots[5],py_weakref_new(roots[1],0));
    pcc_gc_store_root_take(&roots[6],py_weakref_new(roots[1],roots[3]));
    pcc_gc_store_root_take(&roots[7],py_weakref_new(roots[2],roots[3]));
    if(!roots[4]||!roots[5]||!roots[6]||!roots[7]||py_err_occurred()) return 11;
    void *a=roots[1],*b=roots[2];
    pcc_py_gc_minor_graph_lock();
    int ok=check_main((void *[]){roots[7],roots[6],roots[5],roots[4]},4)
           && check_bucket(a,(void *[]){roots[5],roots[6],roots[4]},3)
           && check_bucket(b,(void *[]){roots[7]},1);
    pcc_py_gc_minor_graph_unlock();
    if(!ok) return 12;
    pcc_gc_store_root(&roots[6],0);
    pcc_py_gc_minor_graph_lock();
    ok=check_main((void *[]){roots[7],roots[5],roots[4]},3)
        && check_bucket(a,(void *[]){roots[5],roots[4]},2);
    pcc_py_gc_minor_graph_unlock();
    if(!ok) return 13;
    pcc_gc_store_root(&roots[5],0);
    pcc_py_gc_minor_graph_lock();
    ok=check_main((void *[]){roots[7],roots[4]},2)
        && check_bucket(a,(void *[]){roots[4]},1);
    pcc_py_gc_minor_graph_unlock();
    if(!ok) return 14;
    pcc_gc_store_root(&roots[2],0);
    pcc_py_gc_minor_graph_lock();
    ok=check_main((void *[]){roots[7],roots[4]},2)
        && check_bucket(b,0,0) && check_bucket(a,(void *[]){roots[4]},1)
        && !pcc_gc_index_py_find(&pcc_weak_reverse_slots,&pcc_weak_reverse_cap,roots[7],1);
    pcc_py_gc_minor_graph_unlock();
    if(!ok||calls!=1) return 15;
    pcc_gc_store_root(&roots[1],0);
    if(calls!=2||py_err_occurred()) return 16;
    pcc_gc_store_root(&roots[7],0);
    pcc_gc_store_root(&roots[4],0);
    pcc_py_gc_minor_graph_lock();
    ok=check_main(0,0)&&check_bucket(a,0,0)&&check_bucket(b,0,0);
    pcc_py_gc_minor_graph_unlock();
    if(!ok) return 17;
    pcc_gc_store_root(&roots[3],0);
    pcc_gc_store_root(&roots[0],0);
    pcc_gc_frame_leave(roots);
    printf("weak-reciprocal-links-ok\n");
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_weak_reciprocal_physical_links(tmp_path,threaded_pcc_runtime_archive):
    assert run_witness(tmp_path,"weak-reciprocal-links",SOURCE,threaded_pcc_runtime_archive)==b"weak-reciprocal-links-ok\n"
