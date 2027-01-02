/* Obtain an ordinary instance's real C API dictionary slot, while the
 * owner stripe controls publication. No external writes occur in this test. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern PyObject *py_instance_vars(PyObject *);
extern PyObject **_PyObject_GetDictPtr(PyObject *);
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
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
static int ready,go,entered,done;
static PyObject **slot;
static void *expose(void *context) {
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    __atomic_store_n(&entered,1,__ATOMIC_RELEASE);
    slot=_PyObject_GetDictPtr(context);
    __atomic_store_n(&done,1,__ATOMIC_RELEASE);
    return NULL;
}
static int wait_word(int *p,int64_t timeout) {
    int64_t end=pcc_runtime_monotonic_us()+timeout;
    while(!__atomic_load_n(p,__ATOMIC_ACQUIRE)&&pcc_runtime_monotonic_us()<end)pcc_thread_safepoint_turn();
    return __atomic_load_n(p,__ATOMIC_ACQUIRE);
}
static int64_t probe(PyObject *obj) {
    pcc_py_gc_minor_graph_lock();
    void *node=pcc_gc_cycle_full_find(obj,1);
    int64_t route=node?pcc_gc_cycle_full_scan(pcc_gc_full_state,node,0,0,1):-99;
    pcc_py_gc_minor_graph_unlock();
    return route;
}
int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled())return 1;
    int fixed=atoi(argv[1]);
    py_gc_init();py_gc_disable();py_gc_set_threshold(1000000,1000000,1000000);
    pcc_gc_cycle_full_set_concurrent(0);
    PyObject *roots[6]={0};int32_t map=6;pcc_gc_frame_enter(&map,roots);
    roots[0]=(PyObject*)py_class_new("DictProbe",NULL,0,NULL,0);
    roots[1]=py_instance_new((PyClassObject*)roots[0]);
    roots[2]=py_instance_new((PyClassObject*)roots[0]);
    if(!roots[0]||!roots[1]||!roots[2])return 2;
    roots[3]=py_instance_vars(roots[1]);
    roots[4]=py_instance_vars(roots[2]);
    if(!roots[3]||!roots[4])return 3;
    if(py_gc_collect()!=0||py_err_occurred())return 4;
    void *thread=NULL;
    if(pcc_thread_start(&thread,expose,roots[2])||!wait_word(&ready,3000000))return 5;
    pcc_container_lock(roots[2]);
    __atomic_store_n(&go,1,__ATOMIC_RELEASE);
    int started=wait_word(&entered,3000000);
    int premature=started?wait_word(&done,100000):0;
    pcc_container_unlock(roots[2]);
    if(pcc_thread_join(thread,NULL)||!started||!done||!slot||*slot!=roots[4])return 6;
    pcc_gc_cycle_full_set_slice_us(0);py_gc_enable();
    if(!pcc_gc_cycle_full_begin())return 7;
    for(int i=0;i<20000&&pcc_gc_cycle_full_counter(3)==1;++i)pcc_gc_cycle_full_step();
    if(pcc_gc_cycle_full_counter(3)!=2)return 8;
    int64_t normal=probe(roots[1]),exposed=probe(roots[2]);
    printf("exposure premature=%d; ordinary route=%lld; exposed route=%lld\n",premature,(long long)normal,(long long)exposed);
    if(normal!=-1||exposed!=(fixed?-2:-1)||premature!=!fixed)return 9;
    if(py_gc_collect()!=0||py_err_occurred()||*slot!=roots[4])return 10;
    roots[5]=py_list_new(0);
    py_list_append(roots[5],roots[5]);
    pcc_gc_store_root(&roots[5],NULL);
    if(py_gc_collect()!=1||py_gc_collect()!=0||py_err_occurred())return 11;
    pcc_gc_frame_leave(roots);
    return 42;
}
