/* Read/step a valid iterator while its instance stripe is held by another
 * thread. No competing field mutation or access to a displaced borrow. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern PyObject *py_range_to(PyObject *);
extern PyObject *py_range_iter(PyObject *);
extern PyObject *py_zip_of_two(PyObject *,PyObject *);
extern void pcc_container_lock(PyObject *);
extern void pcc_container_unlock(PyObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);

struct Job {PyObject *iterator,*result; int kind,ready,go,entered,done;};
static void *step(void *arg) {
    struct Job *job=arg;
    __atomic_store_n(&job->ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&job->go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    __atomic_store_n(&job->entered,1,__ATOMIC_RELEASE);
    job->result=job->kind?py_obj_iter_next(job->iterator):py_range_iter_next(job->iterator);
    __atomic_store_n(&job->done,1,__ATOMIC_RELEASE);
    return NULL;
}
static int wait_word(int *word,int64_t window) {
    int64_t end=pcc_runtime_monotonic_us()+window;
    while(!__atomic_load_n(word,__ATOMIC_ACQUIRE)&&pcc_runtime_monotonic_us()<end)
        pcc_thread_safepoint_turn();
    return __atomic_load_n(word,__ATOMIC_ACQUIRE);
}
static PyObject *controlled_step(PyObject *iterator,int kind,int *premature) {
    struct Job job={.iterator=iterator,.kind=kind};
    void *thread=NULL;
    if(pcc_thread_start(&thread,step,&job)||!wait_word(&job.ready,3000000))return NULL;
    pcc_container_lock(iterator);
    __atomic_store_n(&job.go,1,__ATOMIC_RELEASE);
    int entered=wait_word(&job.entered,3000000);
    *premature=entered?wait_word(&job.done,100000):0;
    pcc_container_unlock(iterator);
    if(pcc_thread_join(thread,NULL)||!entered||!job.done)return NULL;
    return job.result;
}
static int is_int(PyObject *value,int64_t expected) {
    PyObject *other=py_int_from_i64(expected);
    int same=value&&py_obj_eq(value,other);
    py_decref(other);
    return same;
}
static int is_pair(PyObject *value,int64_t n) {
    if(!value||py_tuple_len(value)!=2)return 0;
    PyObject *a=py_tuple_get(value,0),*b=py_tuple_get(value,1);
    int same=is_int(a,n)&&is_int(b,n);
    py_decref(a);py_decref(b);
    return same;
}
int main(void) {
    py_gc_init();py_gc_disable();
    pcc_gc_cycle_full_set_concurrent(0);
    PyObject *r[9]={0};int32_t map=9;
    pcc_gc_frame_enter(&map,r);
    r[0]=py_int_from_i64(3);
    r[1]=py_range_to(r[0]);r[2]=py_range_iter(r[1]);
    if(!r[1]||!r[2])return 1;
    int range_early=-1,zip_early=-1;
    r[3]=controlled_step(r[2],0,&range_early);
    if(!is_int(r[3],0))return 2;
    r[4]=py_range_iter_next(r[2]);
    if(!is_int(r[4],1))return 3;
    r[5]=py_zip_of_two(r[1],r[1]);
    if(!r[5])return 4;
    r[6]=controlled_step(r[5],1,&zip_early);
    if(!is_pair(r[6],0))return 5;
    r[7]=py_obj_iter_next(r[5]);
    if(!is_pair(r[7],1))return 6;
    py_gc_collect();
    r[8]=py_obj_iter_next(r[5]);
    if(!is_pair(r[8],2)||py_err_occurred())return 7;
#ifdef PCC_GC_ITER_BASELINE
    if(range_early!=1||zip_early!=1)return 8;
#else
    if(range_early!=0||zip_early!=0)return 8;
#endif
    printf("range writer premature=%d; zip reader premature=%d; values preserved across GC\n",range_early,zip_early);
    pcc_gc_frame_leave(r);
    return 42;
}
