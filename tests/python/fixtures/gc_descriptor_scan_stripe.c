/* Real incremental scan must wait for each exact descriptor's field stripe. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern void *pcc_gc_full_state;
extern void *pcc_gc_backend0_full_find(PyObject *,int64_t);
extern int64_t pcc_gc_backend0_full_scan(void *,void *,int64_t,int64_t,int64_t);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
extern void pcc_container_lock(PyObject *);
extern void pcc_container_unlock(PyObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
static int ready,go,entered,done;
static int64_t route;
static void *scan(void *context) {
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&go,__ATOMIC_ACQUIRE))pcc_thread_safepoint();
    pcc_py_gc_minor_graph_lock();
    void *node=pcc_gc_backend0_full_find(context,1);
    __atomic_store_n(&entered,1,__ATOMIC_RELEASE);
    route=node?pcc_gc_backend0_full_scan(pcc_gc_full_state,node,0,0,1):-99;
    pcc_py_gc_minor_graph_unlock();
    __atomic_store_n(&done,1,__ATOMIC_RELEASE);
    return NULL;
}
static int wait_for(int *word,int64_t timeout) {
    int64_t end=pcc_runtime_monotonic_us()+timeout;
    while(!__atomic_load_n(word,__ATOMIC_ACQUIRE)&&pcc_runtime_monotonic_us()<end)
        pcc_thread_safepoint();
    return __atomic_load_n(word,__ATOMIC_ACQUIRE);
}
static PyObject *dummy(PyObject *captures,PyObject *args) {(void)captures;(void)args;return py_None;}
int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled())return 1;
    int fixed=atoi(argv[1]);
    py_gc_init();py_gc_disable();py_gc_set_threshold(1000000,1000000,1000000);
    PyObject *r[4]={0};int32_t map=4;pcc_gc_frame_enter(&map,r);
    r[0]=py_func_new((void*)dummy,NULL);
    r[1]=py_property_new(r[0],NULL,NULL);
    r[2]=py_classmethod_new(r[0]);r[3]=py_staticmethod_new(r[0]);
    if(!r[0]||!r[1]||!r[2]||!r[3]||py_gc_collect())return 2;
    pcc_gc_backend0_full_set_concurrent(0);pcc_gc_backend0_full_set_slice_us(0);py_gc_enable();
    if(!pcc_gc_backend0_full_begin())return 3;
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3)==1;++i)pcc_gc_backend0_full_step();
    if(pcc_gc_backend0_full_counter(3)!=2)return 4;
    for(int i=1;i<=3;++i) {
        ready=go=entered=done=0;route=-99;
        void *thread=NULL;
        if(pcc_thread_start(&thread,scan,r[i])||!wait_for(&ready,3000000))return 5;
        pcc_container_lock(r[i]);
        __atomic_store_n(&go,1,__ATOMIC_RELEASE);
        int started=wait_for(&entered,3000000);
        int premature=started?wait_for(&done,100000):0;
        pcc_container_unlock(r[i]);
        if(pcc_thread_join(thread,NULL)||!started||!done)return 6;
        printf("descriptor=%d premature=%d scan=%lld\n",i,premature,(long long)route);
        if(fixed?(premature||route!=-1):(!premature||route!=(i==1?-2:-1)))return 7;
    }
    if(py_gc_collect()!=0||py_err_occurred())return 8;
    pcc_gc_frame_leave(r);
    return 0;
}
