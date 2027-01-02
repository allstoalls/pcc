/* A tracked destination's payload publication must take its instance stripe.
 * The main thread does not read the destination while the writer runs. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern void *pcc_class_instance_builtin_payload_slot(void *,void *);
extern void pcc_gc_store_field_ptr(void *,void *,void *);
extern void py_instance_copy_builtin_payload(PyObject *,PyObject *);
extern PyObject *py_bytearray_payload(PyObject *);
extern void pcc_container_lock(PyObject *);
extern void pcc_container_unlock(PyObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);
struct Job {PyObject *source,*dest; int ready,go,entered,done;};
static void *copy_worker(void *arg) {
    struct Job *j=arg;
    __atomic_store_n(&j->ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&j->go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    __atomic_store_n(&j->entered,1,__ATOMIC_RELEASE);
    py_instance_copy_builtin_payload(j->source,j->dest);
    __atomic_store_n(&j->done,1,__ATOMIC_RELEASE);
    return NULL;
}
static int wait_word(int *p,int64_t window) {
    int64_t end=pcc_runtime_monotonic_us()+window;
    while(!__atomic_load_n(p,__ATOMIC_ACQUIRE)&&pcc_runtime_monotonic_us()<end)
        pcc_thread_safepoint_turn();
    return __atomic_load_n(p,__ATOMIC_ACQUIRE);
}
static int stripe(void *p) {
    uintptr_t a=(uintptr_t)p;
    return (int)(((a>>4)^(a>>13))&63);
}
int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled())return 1;
    int fixed=atoi(argv[1]);
    py_gc_init();py_gc_disable();py_gc_set_threshold(1000000,1000000,1000000);
    pcc_gc_cycle_full_set_concurrent(0);
    PyObject *r[40]={0};int32_t map=40;
    pcc_gc_frame_enter(&map,r);
    r[0]=py_bytes_new("payload",7);
    r[1]=py_bytearray_from_obj(r[0]);
    r[2]=py_type_builtin(r[1]);
    PyClassObject *bases[1]={(PyClassObject*)r[2]};
    r[3]=(PyObject*)py_class_new("PayloadCopy",bases,1,NULL,0);
    if(!r[0]||!r[1]||!r[2]||!r[3])return 2;
    r[4]=py_instance_new((PyClassObject*)r[3]);
    if(!r[4])return 3;
    void *slot=pcc_class_instance_builtin_payload_slot(r[4],r[3]);
    if(!slot)return 4;
    pcc_gc_store_field_ptr(r[4],slot,r[1]);
    PyObject *dest=NULL;
    for(int i=5;i<39;i++){
        r[i]=py_instance_new((PyClassObject*)r[3]);
        if(!r[i])return 5;
        if(stripe(r[i])!=stripe(r[4])&&stripe(r[i])!=stripe(r[1])&&stripe(r[i])!=stripe(r[0])){
            dest=r[i];break;
        }
    }
    if(!dest||py_bytearray_payload(dest))return 6;
    struct Job j={.source=r[4],.dest=dest};
    void *thread=NULL;
    if(pcc_thread_start(&thread,copy_worker,&j)||!wait_word(&j.ready,3000000))return 7;
    pcc_container_lock(dest);
    __atomic_store_n(&j.go,1,__ATOMIC_RELEASE);
    int entered=wait_word(&j.entered,3000000);
    int premature=entered?wait_word(&j.done,100000):0;
    pcc_container_unlock(dest);
    if(pcc_thread_join(thread,NULL)||!entered||!j.done)return 8;
    if(premature!=!fixed)return 9;
    PyObject *copy=py_bytearray_payload(dest);
    if(!copy||copy==r[1]||py_bytes_len(copy)!=7)return 10;
    r[39]=py_bytes_from_obj(copy);
    if(!r[39]||py_obj_eq(r[39],r[0])==0||py_bytearray_payload(r[4])!=r[1])return 11;
    if(py_err_occurred())return 12;
    py_gc_collect();
    if(py_err_occurred()||py_bytearray_payload(dest)!=copy||py_bytearray_payload(r[4])!=r[1]||py_bytes_len(copy)!=7)return 12;
    printf("destination stripe premature=%d; distinct retained payload and equal bytes\n",premature);
    pcc_gc_frame_leave(r);
    return 42;
}
