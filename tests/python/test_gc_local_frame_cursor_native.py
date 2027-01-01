"""Real nested stopped walks cannot recycle a removed next descriptor."""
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
extern void *pcc_thread_local_root_arena_get(void);
extern int64_t pcc_gc_local_frame_visit_stopped(void*,void*,void*,int64_t);

typedef struct {
    void *arena, *a, *b, *c;
    int32_t *map;
    int outer_a, outer_b, outer_c, nested_a, nested_b, nested_c, error;
} Probe;

static void *frame_slot(void *frame) {
    void *range=*(void**)((char*)frame+8);
    return *(void**)range;
}
static void nested(void *frame, Probe *p) {
    void *slot=frame_slot(frame);
    if(slot==p->a) p->nested_a++;
    if(slot==p->b) p->nested_b++;
    if(slot==p->c) p->nested_c++;
}
static void outer(void *frame, Probe *p) {
    void *slot=frame_slot(frame);
    if(slot==p->b) p->outer_b++;
    if(slot==p->c) p->outer_c++;
    if(slot!=p->a) return;
    p->outer_a++;
    if(pcc_gc_local_frame_leave(p->b,0)!=1) {p->error=1;return;}
    pcc_thread_no_park_enter();
    if(pcc_gc_local_frame_enter(p->map,p->c,1,0,1)!=1) p->error=2;
    pcc_thread_no_park_exit();
    if(pcc_gc_local_frame_visit_stopped(p->arena,(void*)nested,p,0)<2) p->error=3;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    int32_t map=1;
    PyObject *a=0,*b=0,*c=0;
    pcc_thread_no_park_enter();
    if(pcc_gc_local_frame_enter(&map,&b,1,0,1)!=1 ||
       pcc_gc_local_frame_enter(&map,&a,1,0,1)!=1) return 10;
    pcc_thread_no_park_exit();
    Probe p={pcc_thread_local_root_arena_get(),&a,&b,&c,&map,0,0,0,0,0,0,0};
    if(!p.arena || pcc_stop_the_world()!=0) return 11;
    int64_t seen=pcc_gc_local_frame_visit_stopped(p.arena,(void*)outer,&p,0);
    if(pcc_resume_world()!=0) return 12;
    if(p.error || seen<1 || p.outer_a!=1 || p.outer_b || p.outer_c ||
       p.nested_a!=1 || p.nested_b || p.nested_c!=1) return 13;
    if(pcc_gc_local_frame_leave(&a,0)!=1 || pcc_gc_local_frame_leave(&c,0)!=1) return 14;
    /* The withdrawn address is safely registerable after the outer walk. */
    pcc_thread_no_park_enter();
    int64_t again=pcc_gc_local_frame_enter(&map,&b,1,0,1);
    pcc_thread_no_park_exit();
    if(again!=1 || pcc_gc_local_frame_leave(&b,0)!=1) return 15;
    printf("local cursor outer %d nested %d %d\n",p.outer_a,p.nested_a,p.nested_c);
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_nested_local_frame_cursor_retirement(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"local-frame-cursor",SOURCE,pcc_runtime_archive)==b"local cursor outer 1 nested 1 1\n"
