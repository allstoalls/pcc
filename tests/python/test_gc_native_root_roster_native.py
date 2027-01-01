"""Actual per-thread native root walk: owned locals, explicit, borrowed."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern void pcc_thread_no_park_enter(void);
extern void pcc_thread_no_park_exit(void);
extern int64_t pcc_gc_local_frame_enter(void*,void*,int64_t,int64_t,int64_t);
extern int64_t pcc_gc_local_frame_leave(void*,int64_t);
extern int64_t pcc_gc_native_frame_enter(void*,void*,int64_t);
extern int64_t pcc_gc_native_frame_leave(void*);
extern void *pcc_gc_native_root_bind_range(void*,int64_t);
extern void pcc_gc_native_root_unbind_slots(void*);
extern int64_t pcc_thread_visit_native_root_frames(void*,void*);
typedef struct {void *owned,*explicit_,*borrowed; char order[4]; int seen,error;} Probe;

static void observe(void *frame, Probe *p) {
    void *ranges=*(void**)((char*)frame+8);
    int64_t used=*(int64_t*)((char*)frame+16);
    for(int64_t i=0;i<used;i++) {
        void *slot=*(void**)((char*)ranges+i*16);
        int64_t count=*(int64_t*)((char*)ranges+i*16+8);
        char kind=0;
        if(slot==p->owned) {kind='O';if(count!=2) p->error=1;}
        if(slot==p->explicit_) {kind='E';if(count!=1) p->error=2;}
        if(slot==p->borrowed) {kind='B';if(count!=-2) p->error=3;}
        if(kind) {
            if(p->seen>=3) {p->error=4;return;}
            p->order[p->seen++]=kind;
        }
    }
}
int main(void) {
    py_gc_init(); py_gc_disable();
    int32_t owned_map=2,borrowed_map=-2;
    PyObject *owned[2]={0,0},*borrowed[2]={0,0},*explicit_[1]={0};
    uint64_t frame[5]={0},ranges[2]={0};
    pcc_thread_no_park_enter();
    if(pcc_gc_local_frame_enter(&owned_map,owned,2,0,1)!=1 ||
       pcc_gc_local_frame_enter(&borrowed_map,borrowed,2,0,1)!=1 ||
       pcc_gc_native_frame_enter(frame,ranges,1)!=0) return 10;
    pcc_gc_native_root_bind_range(explicit_,1);
    pcc_thread_no_park_exit();
    Probe p={owned,explicit_,borrowed,{0,0,0,0},0,0};
    if(pcc_stop_the_world()!=0) return 11;
    int64_t seen=pcc_thread_visit_native_root_frames((void*)observe,&p);
    if(pcc_resume_world()!=0) return 12;
    if(seen<3 || p.seen!=3 || p.error || p.order[0]!='O' ||
       p.order[1]!='E' || p.order[2]!='B') return 13;
    pcc_gc_native_root_unbind_slots(explicit_);
    if(pcc_gc_native_frame_leave(frame)!=0 || pcc_gc_local_frame_leave(borrowed,0)!=1 ||
       pcc_gc_local_frame_leave(owned,0)!=1) return 14;
    printf("native roots %s\n",p.order);
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_native_root_order_and_signed_ranges(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"native-root-roster",SOURCE,pcc_runtime_archive)==b"native roots OEB\n"
