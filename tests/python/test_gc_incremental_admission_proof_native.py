"""Real stopped slices restart after growth without duplicating live nodes."""
import re
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

PROGRAM=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
extern void *pcc_allocator_granule_table;
extern void pcc_allocator_lock_acquire(void);
extern void pcc_allocator_lock_release(void);
extern int64_t pcc_allocator_granule_grow(int64_t);
extern void *pcc_gc_full_state;
extern int pcc_gc_full_phase;
extern void *py_gc_index_find(PyObject *);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
#define ROOTS 130

static PyObject *entry(PyObject *captures, PyObject *args) {
    (void)args;
    return py_tuple_get(captures,0);
}

/* Read only the current private, still-owned graph during build/subtract.
   No stale table or freed graph pointers are dereferenced. */
static int observe(PyObject *target,void **found_node,int64_t *total) {
    if(!pcc_gc_full_state || (pcc_gc_full_phase!=1 && pcc_gc_full_phase!=2)) return -1;
    void *block=0;
    memcpy(&block,pcc_gc_full_state,8);
    int matches=0, blocks=0;
    *total=0;
    *found_node=0;
    while(block) {
        if(++blocks>100) return -1;
        int64_t used=0;
        memcpy(&used,(char*)block+8,8);
        if(used<0 || used>1020)return -1;
        *total+=used;
        for(int64_t j=0;j<used;j++) {
            void *node=(char*)block+16+40*j;
            PyObject *object=0;
            memcpy(&object,node,8);
            if(object==target) {matches++;*found_node=node;}
        }
        void *next=0;
        memcpy(&next,block,8);
        block=next;
    }
    return matches;
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    int32_t map=ROOTS;
    PyObject *roots[ROOTS]={0};
    pcc_gc_frame_enter(&map,roots);
    pcc_gc_store_root_take(&roots[0],py_tuple_new(1));
    PyObject *value=py_int_from_i64(42);
    if(!roots[0]||!value)return 10;
    py_tuple_set_item(roots[0],0,value);
    py_decref(value);
    for(int i=1;i<ROOTS;i++) {
        pcc_gc_store_root_take(&roots[i],py_func_new_named((void*)entry,roots[0],"kept"));
        if(!roots[i]||!py_gc_is_tracked(roots[i])||py_err_occurred())return 11;
    }
    if(py_gc_collect()!=0)return 12; /* Age retained graph under real collection. */
    py_gc_set_threshold(1000000,1000000,1000000);
    pcc_gc_backend0_full_set_slice_us(0);
    pcc_gc_backend0_full_set_concurrent(0);
    py_gc_enable();
    int64_t completed=pcc_gc_backend0_full_counter(0);
    if(!pcc_gc_backend0_full_begin())return 13;
    int target_index=0;
    for(int step=0;step<10000 && pcc_gc_full_phase==1 && !target_index;++step) {
        pcc_gc_backend0_full_step();
        if(pcc_gc_full_phase!=1)break;
        for(int j=1;j<ROOTS;j++)if(py_gc_index_find(roots[j])){target_index=j;break;}
    }
    if(!target_index||pcc_gc_full_phase!=1)return 14;
    PyObject *target=roots[target_index];
    void *node=py_gc_index_find(target),*observed=0;
    int64_t total_before=0;
    if(observe(target,&observed,&total_before)!=1 || node!=observed)return 15;
    void *prior=pcc_allocator_granule_table;
    void *cursor_table=0;
    memcpy(&cursor_table,(char*)pcc_gc_full_state+32,8);
    if(!prior||cursor_table!=prior)return 16;
    /* Isolated production growth, using the same lock/stop contract as the
       existing allocator rehash witness. All target objects remain rooted. */
    if(pcc_stop_the_world()!=0)return 17;
    pcc_allocator_lock_acquire();
    int64_t cap=0;
    memcpy(&cap,prior,8);
    int grow_ok=cap>=256 && cap<=8192 && pcc_allocator_granule_grow(cap*2)==0;
    pcc_allocator_lock_release();
    pcc_resume_world();
    if(!grow_ok||pcc_allocator_granule_table==prior)return 18;
    void *fresh=pcc_allocator_granule_table;
    int restart=0;
    int64_t total_after=0;
    for(int step=0;step<10000&&pcc_gc_full_phase==1;step++) {
        pcc_gc_backend0_full_step();
        if(pcc_gc_full_phase!=1&&pcc_gc_full_phase!=2)return 19;
        memcpy(&cursor_table,(char*)pcc_gc_full_state+32,8);
        if(cursor_table==fresh)restart=1;
        if(observe(target,&observed,&total_after)!=1||observed!=node||py_gc_index_find(target)!=node)return 20;
    }
    if(!restart||pcc_gc_full_phase!=2||total_after<total_before)return 21;
    for(int j=1;j<ROOTS;j++) {
        void *one=0;
        int64_t counted=0;
        if(observe(roots[j],&one,&counted)!=1||py_gc_index_find(roots[j])!=one||counted!=total_after)return 25;
    }
    /* Complete normal collector cycle before releasing objects. */
    for(int step=0;step<20000&&pcc_gc_full_phase;step++)pcc_gc_backend0_full_step();
    if(pcc_gc_full_phase||pcc_gc_backend0_full_counter(0)!=completed+1)return 22;
    PyObject *empty=py_tuple_new(0);
    PyObject *answer=py_func_call(target,empty);
    if(!answer||py_err_occurred())return 23;
    int overflow=0;
    int64_t got=py_int_to_i64(answer,&overflow);
    py_decref(answer);py_decref(empty);
    if(overflow||got!=42)return 24;
    for(int i=0;i<ROOTS;i++)pcc_gc_store_root(&roots[i],0);
    pcc_gc_frame_leave(roots);
    printf("incremental-restart-single-admission %lld %lld %lld\n",
        (long long)cap,(long long)total_before,(long long)total_after);
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_incremental_restart_keeps_single_node(tmp_path,pcc_runtime_archive):
    out=run_witness(tmp_path,"incremental-restart-single-admission",PROGRAM,pcc_runtime_archive)
    match=re.fullmatch(rb"incremental-restart-single-admission (\d+) (\d+) (\d+)\n",out)
    assert match,out
    cap,before,after=map(int,match.groups())
    assert 256<=cap<=8192 and 0<before<=after
    print(out.decode().strip())
