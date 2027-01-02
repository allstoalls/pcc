"""Actual full-view identity invalidation while a graph reader retains a hold."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE=r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern void *pcc_gc_cycle_full_find(PyObject *,int64_t);
extern int64_t pcc_gc_cycle_full_hold(void *,PyObject *);
extern void pcc_gc_cycle_full_release(PyObject *);
extern int64_t pcc_gc_cycle_full_begin(void);
extern int64_t pcc_gc_cycle_full_step(void);
extern int64_t pcc_gc_cycle_full_counter(int64_t);
extern int64_t pcc_gc_cycle_full_set_slice_us(int64_t);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);
extern void pcc_gc_young_request_set(int64_t);
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
static int stage,answer;
static PyObject *target;
static void *mutator(void *unused) {
    (void)unused;
    while(__atomic_load_n(&stage,__ATOMIC_ACQUIRE)<1)pcc_thread_safepoint_turn();
    py_gc_untrack(target);
    if(py_gc_is_tracked(target))answer=1;
    __atomic_store_n(&stage,2,__ATOMIC_RELEASE);
    while(__atomic_load_n(&stage,__ATOMIC_ACQUIRE)<3)pcc_thread_safepoint_turn();
    py_gc_track(target);
    if(!py_gc_is_tracked(target))answer=2;
    __atomic_store_n(&stage,4,__ATOMIC_RELEASE);
    return 0;
}
int main(void) {
    py_gc_init();py_gc_disable();
    PyObject *root=py_list_new(0);
    target=py_list_new(0);py_list_append(root,target);
    for(int i=0;i<2000;i++) {
        PyObject *item=py_list_new(0);
        py_list_append(root,item);py_decref(item);
    }
    if(py_gc_collect()!=0||Py_REFCNT(target)!=2)return 2;
    py_gc_set_threshold(1000000000,1000000000,1000000000);
    pcc_gc_cycle_full_set_concurrent(0);
    pcc_gc_cycle_full_set_slice_us(0);
    py_gc_enable();
    if(!pcc_gc_cycle_full_begin())return 3;
    void *node=0;
    for(int i=0;i<20000&&!node;i++){
        if(pcc_gc_cycle_full_counter(3)!=1)return 4;
        if(pcc_gc_cycle_full_step()!=1)return 5;
        node=pcc_gc_cycle_full_find(target,0);
    }
    if(!node || __atomic_load_n((uintptr_t*)node,__ATOMIC_ACQUIRE)!=(uintptr_t)target ||
       !(__atomic_load_n((int32_t*)((char*)node+16),__ATOMIC_ACQUIRE)&64))return 6;
    void *thread=0,*result=0;
    if(pcc_thread_start(&thread,mutator,0)!=0)return 7;
    pcc_py_gc_minor_graph_lock();
    if(pcc_gc_cycle_full_find(target,1)!=node||
       pcc_gc_cycle_full_hold(node,target)!=1||Py_REFCNT(target)!=3)return 8;
    __atomic_store_n(&stage,1,__ATOMIC_RELEASE);
    while(__atomic_load_n(&stage,__ATOMIC_ACQUIRE)<2){}
    if(pcc_gc_cycle_full_find(target,1)!=0||
       __atomic_load_n((uintptr_t*)node,__ATOMIC_ACQUIRE)!=0||
       pcc_gc_cycle_full_hold(node,target)!=0||Py_REFCNT(target)!=3)return 9;
    __atomic_store_n(&stage,3,__ATOMIC_RELEASE);
    while(__atomic_load_n(&stage,__ATOMIC_ACQUIRE)<4){}
    if(pcc_gc_cycle_full_find(target,1)!=0||!py_gc_is_tracked(target))return 10;
    pcc_gc_cycle_full_release(target);
    pcc_py_gc_minor_graph_unlock();
    if(pcc_thread_join(thread,&result)!=0||result||answer||Py_REFCNT(target)!=2)return 11;
    for(int i=0;i<20000&&pcc_gc_cycle_full_counter(3)!=0;i++){
        if(pcc_gc_cycle_full_step()==2){
            pcc_gc_young_request_set(3);
            if(pcc_gc_collect(0)!=0)return 12;
            pcc_gc_young_request_set(0);
        }
    }
    if(pcc_gc_cycle_full_counter(3)!=0||!py_gc_is_tracked(target)||Py_REFCNT(target)!=2)return 13;
    py_gc_disable();py_decref(target);py_decref(root);py_gc_collect();
    puts("published, held, invalidated, retracked without stale view");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_full_view_publication_then_concurrent_untrack(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"full-view-publication",SOURCE,pcc_runtime_archive)==(
        b"published, held, invalidated, retracked without stale view\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_subset_candidates_do_not_steal_full_view_nodes(tmp_path,pcc_runtime_archive):
    declaration = 'extern void *pcc_gc_cycle_full_find(PyObject *,int64_t);'
    source = SOURCE.replace(declaration, declaration + '\nextern int64_t pcc_gc_cycle_collect_candidates(void *,int64_t);')
    anchor = '    void *thread=0,*result=0;'
    assert source.count(anchor) == 1
    check = r'''
    struct {void *node;PyObject *obj;} duplicates[2]={{node,target},{node,target}};
    int32_t before_bits=__atomic_load_n((int32_t*)((char*)node+16),__ATOMIC_ACQUIRE);
    // An actual full-view node is not eligible for a stopped subset:
    // neither duplicate may overwrite its phase bits or index identity.
    if(pcc_gc_cycle_collect_candidates(duplicates,2)!=0||
       pcc_gc_cycle_full_find(target,0)!=node||
       __atomic_load_n((int32_t*)((char*)node+16),__ATOMIC_ACQUIRE)!=before_bits||
       Py_REFCNT(target)!=2)return 14;
'''
    source = source.replace(anchor, check + anchor)
    assert run_witness(tmp_path,"subset-rejects-full-view",source,pcc_runtime_archive)==(
        b"published, held, invalidated, retracked without stale view\n")
