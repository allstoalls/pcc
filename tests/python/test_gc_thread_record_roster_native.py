"""Actual record-list identities must match stopped-world live threads."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE=r'''
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_current_thread_id(void);
extern int64_t pcc_stop_the_world(void);
extern int64_t pcc_resume_world(void);
extern void pcc_thread_safepoint(void);
extern void pcc_thread_safepoint_turn(void);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern void *pcc_thread_records_head_py;
extern int64_t pcc_live_thread_count_py;

enum { WORKERS=4, ROUNDS=3 };
static int ready,release;
static int64_t ids[WORKERS];
static void *worker(void *arg) {
    int i=(int)(uintptr_t)arg;
    ids[i]=pcc_current_thread_id();
    __atomic_add_fetch(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&release,__ATOMIC_ACQUIRE)) pcc_thread_safepoint_turn();
    return NULL;
}
static int inspect(int64_t self,int workers) {
    int found[WORKERS+1]={0},count=0;
    for(void *p=pcc_thread_records_head_py;p;p=*(void**)p) {
        if(count>WORKERS) return 1;
        int64_t id=*(int64_t*)((char*)p+8);
        if(id==self) found[0]++;
        else {
            int matched=0;
            for(int i=0;i<workers;i++) if(ids[i]==id) {found[i+1]++;matched=1;}
            if(!matched) return 2;
        }
        count++;
    }
    if(count!=workers+1 || pcc_live_thread_count_py!=count) return 3;
    for(int i=0;i<=workers;i++) if(found[i]!=1) return 4;
    return 0;
}
int main(void) {
    int64_t self=pcc_current_thread_id();
    if(self<=0) return 10;
    for(int round=0;round<ROUNDS;round++) {
        ready=0;release=0;
        void *threads[WORKERS];
        for(int i=0;i<WORKERS;i++) if(pcc_thread_start(&threads[i],worker,(void*)(uintptr_t)i)) return 11;
        while(__atomic_load_n(&ready,__ATOMIC_ACQUIRE)!=WORKERS) pcc_thread_safepoint_turn();
        if(pcc_stop_the_world()!=0) return 12;
        if(inspect(self,WORKERS)) return 13;
        if(pcc_stop_the_world()!=0 || inspect(self,WORKERS)) return 14;
        if(pcc_resume_world()!=0 || inspect(self,WORKERS)) return 15;
        __atomic_store_n(&release,1,__ATOMIC_RELEASE);
        if(pcc_resume_world()!=0) return 16;
        for(int i=0;i<WORKERS;i++) if(pcc_thread_join(threads[i],NULL)) return 17;
        if(pcc_stop_the_world()!=0 || inspect(self,0) || pcc_resume_world()!=0) return 18;
    }
    printf("thread roster %d %d\n",WORKERS,ROUNDS);
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_real_live_thread_roster_before_and_after_departure(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"thread-record-roster",SOURCE,pcc_runtime_archive)==b"thread roster 4 3\n"
