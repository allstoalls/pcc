/* Check the owned descriptor snapshot across an ordinary field replacement.
 * No reader accesses a displaced borrowed reference, and no mutation races. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_class_mark_builtin_container_subclass(PyClassObject *);
extern void *pcc_class_instance_builtin_payload_slot(void *,void *);
extern void pcc_gc_store_field_ptr(void *,void *,void *);
#ifdef PCC_GC_DESCRIPTOR_BASELINE
extern PyObject *pcc_descriptor_held(PyObject *,int64_t);
#else
extern PyObject *pcc_descriptor_owned(PyObject *,int64_t);
extern PyObject *pcc_descriptor_behind_owned(PyObject *,PyObject *);
#endif
extern void pcc_container_lock(PyObject *);
extern void pcc_container_unlock(PyObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);

static int64_t refs(PyObject *o) {
    return __atomic_load_n(&((PyObjectHeader *)o)->refcount,__ATOMIC_RELAXED);
}

struct Reader {
    PyObject *receiver,*expected;
    int ready,go,entered,done,matched;
};
static void *read_worker(void *arg) {
    struct Reader *job=arg;
    __atomic_store_n(&job->ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&job->go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    __atomic_store_n(&job->entered,1,__ATOMIC_RELEASE);
#ifdef PCC_GC_DESCRIPTOR_BASELINE
    /* The old contract returns a borrow. No replacement or release is
     * performed while this control uses that borrowed pointer. */
    PyObject *value=pcc_descriptor_held(job->receiver,PY_TYPE_PROPERTY);
    job->matched=(value==job->expected);
#else
    PyObject *value=pcc_descriptor_owned(job->receiver,PY_TYPE_PROPERTY);
    job->matched=(value==job->expected);
    py_decref(value);
#endif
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
    py_gc_init();
    py_gc_disable();
    PyObject *r[10]={0};
    int32_t map=10;
    pcc_gc_frame_enter(&map,r);
    r[0]=py_property_new(NULL,NULL,NULL);
    if(!r[0])return 1;
    r[1]=py_type_builtin(r[0]);
    PyClassObject *bases[1]={(PyClassObject*)r[1]};
    r[2]=(PyObject*)py_class_new("PropertyPayload",bases,1,NULL,0);
    if(!r[2])return 2;
    py_class_mark_builtin_container_subclass((PyClassObject*)r[2]);
    if(py_err_occurred())return 2;
    r[3]=py_instance_new((PyClassObject*)r[2]);
    if(!r[3])return 3;
    void *slot=pcc_class_instance_builtin_payload_slot(r[3],r[2]);
    if(!slot)return 4;
#ifdef PCC_GC_DESCRIPTOR_BASELINE
    pcc_gc_store_field_ptr(r[3],slot,r[0]);
#else
    r[4]=pcc_descriptor_owned(r[3],PY_TYPE_PROPERTY);
    if(!r[4]||refs(r[4])!=2)return 5; /* caller + slot */
    r[5]=pcc_descriptor_owned(r[3],PY_TYPE_PROPERTY);
    if(r[5]!=r[4]||refs(r[4])!=3)return 6;
    r[6]=pcc_descriptor_behind_owned(r[1],r[3]);
    if(r[6]!=r[4]||refs(r[4])!=4)return 7;
    pcc_gc_store_field_ptr(r[3],slot,r[0]);
    if(refs(r[4])!=3)return 8; /* only slot owner displaced */
    r[7]=pcc_descriptor_owned(r[3],PY_TYPE_PROPERTY);
    if(r[7]!=r[0]||refs(r[0])!=3)return 9;
    py_gc_collect();
    if(refs(r[4])!=3||refs(r[0])!=3||py_err_occurred())return 10;
#endif
    struct Reader job={.receiver=r[3],.expected=r[0]};
    void *thread=NULL;
    if(pcc_thread_start(&thread,read_worker,&job)||!wait_word(&job.ready,3000000))return 11;
    pcc_container_lock(r[3]);
    __atomic_store_n(&job.go,1,__ATOMIC_RELEASE);
    int entered=wait_word(&job.entered,3000000);
    int premature=entered?wait_word(&job.done,100000):0;
    pcc_container_unlock(r[3]);
    if(pcc_thread_join(thread,NULL)||!entered||!job.matched)return 12;
#ifdef PCC_GC_DESCRIPTOR_BASELINE
    if(!premature||refs(r[0])!=2)return 13;
    printf("baseline reader completed while stripe held\n");
#else
    if(premature||refs(r[0])!=3)return 13;
    printf("lazy identity: one; replaced payload: 3 reader owners; current payload: 3 owners; reader waited\n");
#endif
    pcc_gc_frame_leave(r);
    return 42;
}
