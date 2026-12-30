/* Bounded same-host cost check for immediate range steps, no concurrent
 * next() on the same object. This is not a GC pause-bound benchmark. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern PyObject *py_range_to(PyObject *);
extern PyObject *py_range_iter(PyObject *);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);
extern int64_t pcc_gc_counts_alone(void);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
static void *noop(void *arg) {return arg;}

int main(int argc,char **argv) {
    py_gc_init();py_gc_disable();pcc_gc_cycle_full_set_concurrent(0);
    if(argc==2) {
        void *thread=NULL;
        if(pcc_thread_start(&thread,noop,NULL)||pcc_thread_join(thread,NULL))return 1;
    }
    const int64_t count=200000;
    PyObject *limit=py_int_from_i64(count);
    PyObject *range=py_range_to(limit);
    PyObject *iter=py_range_iter(range);
    if(!range||!iter)return 2;
    int64_t start=pcc_runtime_monotonic_us();
    int64_t sum=0;
    for(int64_t i=0;i<count;i++) {
        PyObject *value=py_range_iter_next(iter);
        if(!value)return 3;
        /* Immediate values encode signed small ints as odd words. */
        uintptr_t bits=(uintptr_t)value;
        if(!(bits&1))return 4;
        sum+=(int64_t)bits>>1;
        py_decref(value);
    }
    int64_t elapsed=pcc_runtime_monotonic_us()-start;
    if(sum!=count*(count-1)/2||py_err_occurred())return 5;
    printf("alone=%lld steps=%lld elapsed_us=%lld sum=%lld\n",(long long)pcc_gc_counts_alone(),
        (long long)count,(long long)elapsed,(long long)sum);
    py_decref(iter);py_decref(range);py_decref(limit);
    return 42;
}
