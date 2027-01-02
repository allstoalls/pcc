/* The immediate range transaction waits for the actual selected field lease,
 * and the small-int pair returns each element once with concurrent callers.
 * No heap-int concurrent-next semantics are claimed. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern PyObject *py_range_to(PyObject *);
extern PyObject *py_range_iter(PyObject *);
extern int32_t pcc_gc_list_container_mode;
extern void pcc_py_gc_minor_graph_lock_for(int64_t);
extern void pcc_py_gc_minor_graph_unlock(void);
extern void pcc_container_lock(PyObject *);
extern void pcc_container_unlock(PyObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);

enum { WORKERS=4, PER_WORKER=1000, TOTAL=WORKERS*PER_WORKER };
static int seen[TOTAL+1];
struct Job {PyObject *iterator; int count,ready,go,entered,done,failed;};
static void *run(void *arg) {
    struct Job *job=arg;
    __atomic_store_n(&job->ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&job->go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    __atomic_store_n(&job->entered,1,__ATOMIC_RELEASE);
    for(int i=0;i<job->count;i++) {
        PyObject *value=py_range_iter_next(job->iterator);
        uintptr_t bits=(uintptr_t)value;
        int64_t n=(int64_t)bits>>1;
        if(!value||!(bits&1)||n<0||n>TOTAL) {
            job->failed=1;
            py_decref(value);
            break;
        }
        __atomic_fetch_add(&seen[n],1,__ATOMIC_RELAXED);
        py_decref(value);
    }
    if(py_err_occurred())job->failed=1;
    __atomic_store_n(&job->done,1,__ATOMIC_RELEASE);
    return NULL;
}
static int wait_word(int *word,int64_t window) {
    int64_t end=pcc_runtime_monotonic_us()+window;
    while(!__atomic_load_n(word,__ATOMIC_ACQUIRE)&&pcc_runtime_monotonic_us()<end)
        pcc_thread_safepoint_turn();
    return __atomic_load_n(word,__ATOMIC_ACQUIRE);
}
int main(void) {
    py_gc_init();py_gc_disable();pcc_gc_cycle_full_set_concurrent(0);
    PyObject *roots[3]={0};int32_t map=3;
    pcc_gc_frame_enter(&map,roots);
    roots[0]=py_int_from_i64(TOTAL+1);
    roots[1]=py_range_to(roots[0]);roots[2]=py_range_iter(roots[1]);
    if(!roots[1]||!roots[2])return 1;
    int mode=pcc_gc_list_container_mode;
    struct Job first={.iterator=roots[2],.count=1};
    void *thread=NULL;
    if(pcc_thread_start(&thread,run,&first)||!wait_word(&first.ready,3000000))return 2;
    if(mode)pcc_container_lock(roots[2]);
    else pcc_py_gc_minor_graph_lock_for(3);
    __atomic_store_n(&first.go,1,__ATOMIC_RELEASE);
    int entered=wait_word(&first.entered,3000000);
    int premature=entered?wait_word(&first.done,100000):0;
    if(mode)pcc_container_unlock(roots[2]);
    else pcc_py_gc_minor_graph_unlock();
    if(pcc_thread_join(thread,NULL)||!entered||premature||first.failed||seen[0]!=1)return 3;
    struct Job jobs[WORKERS]={0};
    void *threads[WORKERS]={0};
    for(int i=0;i<WORKERS;i++){
        jobs[i].iterator=roots[2];jobs[i].count=PER_WORKER;
        if(pcc_thread_start(&threads[i],run,&jobs[i])||!wait_word(&jobs[i].ready,3000000))return 4;
    }
    for(int i=0;i<WORKERS;i++)__atomic_store_n(&jobs[i].go,1,__ATOMIC_RELEASE);
    for(int i=0;i<WORKERS;i++)if(pcc_thread_join(threads[i],NULL)||jobs[i].failed)return 5;
    for(int i=0;i<=TOTAL;i++)if(seen[i]!=1)return 6;
    if(py_range_iter_next(roots[2])||py_err_occurred())return 7;
    py_gc_collect();
    if(py_range_iter_next(roots[2])||py_err_occurred())return 8;
    printf("mode=%d premature=0 unique=%d exhausted=1\n",mode,TOTAL+1);
    pcc_gc_frame_leave(roots);
    return 42;
}
