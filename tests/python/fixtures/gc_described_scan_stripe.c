/* Compare actual scan admission while a valid described v1 field stripe is held. */
#include "py_runtime.h"
#include "pcc_described_layout.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern void *pcc_gc_full_state;
extern void *pcc_gc_cycle_full_find(PyObject *,int64_t);
extern int64_t pcc_gc_cycle_full_scan(void *,void *,int64_t,int64_t,int64_t);
extern int64_t pcc_gc_cycle_full_begin(void);
extern int64_t pcc_gc_cycle_full_step(void);
extern int64_t pcc_gc_cycle_full_counter(int64_t);
extern int64_t pcc_gc_cycle_full_set_slice_us(int64_t);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
extern void pcc_container_lock(PyObject *);
extern void pcc_container_unlock(PyObject *);
extern void pcc_gc_store_field_ptr(PyObject *,PyObject **,PyObject *);
extern int64_t pcc_gc_store_field_ptr_if_empty(PyObject *,PyObject **,PyObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
static int ready,go,entered,done;
static int64_t route;
static PyObject *child;
static int conditional;
static const int64_t desc[]={1,40,0,1,0,32};
static void *scan(void *context) {
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    pcc_py_gc_minor_graph_lock();
    void *node=pcc_gc_cycle_full_find(context,1);
    __atomic_store_n(&entered,1,__ATOMIC_RELEASE);
    route=node?pcc_gc_cycle_full_scan(pcc_gc_full_state,node,0,0,1):-99;
    pcc_py_gc_minor_graph_unlock();
    __atomic_store_n(&done,1,__ATOMIC_RELEASE);
    return NULL;
}
static void *write_field(void *context) {
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    PyObject *owner=context;
    PyObject **slot=(PyObject **)((char*)owner+32);
    __atomic_store_n(&entered,1,__ATOMIC_RELEASE);
    if(conditional)route=pcc_gc_store_field_ptr_if_empty(owner,slot,child);
    else {pcc_gc_store_field_ptr(owner,slot,child);route=1;}
    __atomic_store_n(&done,1,__ATOMIC_RELEASE);
    return NULL;
}
static int wait_for(int *word,int64_t timeout) {
    int64_t end=pcc_runtime_monotonic_us()+timeout;
    while(!__atomic_load_n(word,__ATOMIC_ACQUIRE)&&pcc_runtime_monotonic_us()<end)
        pcc_thread_safepoint_turn();
    return __atomic_load_n(word,__ATOMIC_ACQUIRE);
}
int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled())return 1;
    int fixed=atoi(argv[1]);
    py_gc_init();py_gc_disable();py_gc_set_threshold(1000000,1000000,1000000);
    PyObject *r[2]={0};int32_t map=2;pcc_gc_frame_enter(&map,r);
    if(!pcc_gc_described_alloc_into_root(r,desc,sizeof(desc),0))return 2;
    r[1]=py_list_new(0);
    if(!r[1])return 3;
    PyObject **slot=(PyObject **)((char*)r[0]+32);
    pcc_gc_store_field_ptr(r[0],slot,r[1]);
    if(py_gc_collect())return 4;
    pcc_gc_cycle_full_set_concurrent(0);pcc_gc_cycle_full_set_slice_us(0);py_gc_enable();
    if(!pcc_gc_cycle_full_begin())return 5;
    for(int i=0;i<20000&&pcc_gc_cycle_full_counter(3)==1;++i)pcc_gc_cycle_full_step();
    if(pcc_gc_cycle_full_counter(3)!=2)return 6;
    void *thread=NULL;
    if(pcc_thread_start(&thread,scan,r[0])||!wait_for(&ready,3000000))return 7;
    pcc_container_lock(r[0]);
    __atomic_store_n(&go,1,__ATOMIC_RELEASE);
    int started=wait_for(&entered,3000000);
    int premature=started?wait_for(&done,100000):0;
    pcc_container_unlock(r[0]);
    if(pcc_thread_join(thread,NULL)||!started||!done)return 8;
    printf("described premature=%d scan=%lld\n",premature,(long long)route);
    if(fixed?(premature||route!=-1):(!premature||route!=-1))return 9;
    if(*slot!=r[1])return 10;
    child=r[1];
    for(conditional=0;conditional<=1;conditional++){
        pcc_gc_store_field_ptr(r[0],slot,NULL);
        ready=go=entered=done=0;route=-99;thread=NULL;
        if(pcc_thread_start(&thread,write_field,r[0])||!wait_for(&ready,3000000))return 11;
        pcc_container_lock(r[0]);
        __atomic_store_n(&go,1,__ATOMIC_RELEASE);
        started=wait_for(&entered,3000000);
        premature=started?wait_for(&done,100000):0;
        pcc_container_unlock(r[0]);
        if(pcc_thread_join(thread,NULL)||!started||!done||premature||route!=1||*slot!=r[1])return 12;
        printf("writer=%d waited=1\n",conditional);
    }
    pcc_gc_store_field_ptr(r[0],slot,NULL);
    if(*slot||py_gc_collect()!=0||py_err_occurred())return 13;
    pcc_gc_frame_leave(r);
    return 0;
}
