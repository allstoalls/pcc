/* Cold shared C integer publications: concurrent legal C-API callers all
 * receive one permanent address. No caller observes a private loser. */
#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern void *pcc_capi_shared_ints[1030];
enum { WORKERS=8, VALUES=64, FIRST=640 };
static int arrived[VALUES],done;
static uintptr_t seen[WORKERS][VALUES];
typedef struct {int id,failed;} Job;

static void *worker(void *arg) {
    Job *j=arg;
    for(int i=0;i<VALUES;++i) {
        __atomic_fetch_add(&arrived[i],1,__ATOMIC_ACQ_REL);
        int64_t deadline=pcc_runtime_monotonic_us()+5000000;
        while(__atomic_load_n(&arrived[i],__ATOMIC_ACQUIRE)<WORKERS &&
              pcc_runtime_monotonic_us()<deadline)pcc_thread_safepoint_turn();
        if(__atomic_load_n(&arrived[i],__ATOMIC_ACQUIRE)<WORKERS){j->failed=1;break;}
        long n=FIRST+i;
        PyObject *a=PyLong_FromLong(n),*b=PyLong_FromSsize_t(n);
        if(!a||!b||a!=b||((uintptr_t)a&1)||PyLong_AsLong(a)!=n||py_err_occurred()){
            j->failed=2;break;
        }
        PyObjectHeader *header=(PyObjectHeader*)a;
        if(!(__atomic_load_n(&header->flags,__ATOMIC_ACQUIRE)&1)){
            j->failed=3;break;
        }
        seen[j->id][i]=(uintptr_t)a;
        Py_DECREF(a);Py_DECREF(b);
        if(__atomic_load_n(&header->refcount,__ATOMIC_ACQUIRE)!=1){j->failed=4;break;}
    }
    __atomic_fetch_add(&done,1,__ATOMIC_ACQ_REL);
    return NULL;
}

int main(void) {
    py_gc_init();py_gc_disable();
    for(int i=0;i<VALUES;++i)
        if(__atomic_load_n(&pcc_capi_shared_ints[FIRST+i+5],__ATOMIC_ACQUIRE))return 1;
    Job jobs[WORKERS]={0};void *threads[WORKERS]={0};
    for(int j=0;j<WORKERS;++j){
        jobs[j].id=j;if(pcc_thread_start(&threads[j],worker,&jobs[j]))return 2;
    }
    for(int i=0;i<30&&__atomic_load_n(&done,__ATOMIC_ACQUIRE)<WORKERS;++i) {
        py_gc_collect();pcc_thread_safepoint();
    }
    for(int j=0;j<WORKERS;++j)if(pcc_thread_join(threads[j],NULL)||jobs[j].failed)return 3;
    py_gc_collect();py_gc_collect();
    for(int i=0;i<VALUES;++i) {
        PyObject *object=(PyObject*)__atomic_load_n(&pcc_capi_shared_ints[FIRST+i+5],__ATOMIC_ACQUIRE);
        if(!object||PyLong_AsLong(object)!=FIRST+i||((PyObjectHeader*)object)->refcount!=1)return 4;
        for(int j=0;j<WORKERS;++j)if(seen[j][i]!=(uintptr_t)object)return 5;
        PyObject *again=PyLong_FromLong(FIRST+i);
        if(again!=object)return 6;
        Py_DECREF(again);
    }
    if(py_err_occurred())return 7;
    puts("64 cold shared integers, 512 concurrent identities, retained after GC");
    return 42;
}
