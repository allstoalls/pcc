/* Actual terminal raw allocation release: exact registry membership and
   physical release are observed at the same allocation identity. Retired
   addresses are used only as numeric keys, never dereferenced. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_managed_pointer_index_contains(PyObject *);
extern int64_t pcc_gc_granule_is_object_start(void *);
extern void pcc_allocator_set_trace_function(void (*)(void *, int64_t));
static uintptr_t retiring;
static int release_count;
static void trace_release(void *block,int64_t size){
    if((uintptr_t)block==retiring&&size==-1)++release_count;
}
int main(void){
    py_gc_init();py_gc_disable();
    PyObject *a=pcc_gc_alloc(32768,PY_TYPE_LIST,0);
    PyObject *b=pcc_gc_alloc(32768,PY_TYPE_LIST,0);
    if(!a||!b||a==b)return 1;
    if(pcc_gc_granule_is_object_start(a)==1||pcc_gc_granule_is_object_start(b)==1)return 2;
    if(!pcc_gc_managed_pointer_index_contains(a)||!pcc_gc_managed_pointer_index_contains(b))return 3;
    retiring=(uintptr_t)a;
    pcc_allocator_set_trace_function(trace_release);
    py_decref(a);
    pcc_allocator_set_trace_function(NULL);
    if(release_count!=1||pcc_gc_managed_pointer_index_contains((PyObject*)retiring)||
       !pcc_gc_managed_pointer_index_contains(b))return 4;
    retiring=(uintptr_t)b;release_count=0;
    pcc_allocator_set_trace_function(trace_release);
    py_decref(b);
    pcc_allocator_set_trace_function(NULL);
    if(release_count!=1||pcc_gc_managed_pointer_index_contains((PyObject*)retiring))return 5;
    puts("two exact raw keys removed; two allocations released once");
    return 0;
}
