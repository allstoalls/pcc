/* Observe admission of a tracked object created after a full cycle starts.
 * Single carrier only; no timing claim or artificial scheduler races. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_cycle_full_begin(void);
extern int64_t pcc_gc_cycle_full_step(void);
extern int64_t pcc_gc_cycle_full_counter(int64_t);
extern int64_t pcc_gc_cycle_full_set_slice_us(int64_t);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);
extern void pcc_gc_young_request_set(int64_t);
extern void *py_gc_index_find(PyObject *);
extern void pcc_gc_tracked_count_flush(void);
extern int32_t pcc_gc_tracking_young_bit;
extern int32_t py_gc_tracked_count;

static uint32_t flags(PyObject *o) {
    return __atomic_load_n((uint32_t *)((unsigned char *)o+12),__ATOMIC_ACQUIRE);
}
int main(void) {
    py_gc_init(); py_gc_disable();
    PyObject *root=py_list_new(0);
    if(!root) return 2;
    for(int i=0;i<4096;i++){
        PyObject *obj=py_list_new(0);
        if(!obj)return 3;
        py_list_append(root,obj); py_decref(obj);
    }
    if(py_gc_collect()!=0)return 4;
    py_gc_set_threshold(1000000000,1000000000,1000000000);
    pcc_gc_cycle_full_set_concurrent(0);
    pcc_gc_cycle_full_set_slice_us(0);
    py_gc_enable();
    pcc_gc_tracked_count_flush();
    int begin_count=py_gc_tracked_count;
    int64_t start_cycle=pcc_gc_cycle_full_counter(0);
    if(!pcc_gc_cycle_full_begin()||pcc_gc_cycle_full_counter(3)!=1)return 5;
    PyObject *fresh=py_list_new(0);
    if(!fresh)return 6;
    py_list_append(fresh,fresh);
    py_list_append(root,fresh);
    int young_before=(flags(fresh)&pcc_gc_tracking_young_bit)!=0;
    int before=py_gc_index_find(fresh)!=0;
    pcc_gc_young_request_set(1);
    int64_t retired=pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    int64_t phase_after_young=pcc_gc_cycle_full_counter(3);
    int young_after=(flags(fresh)&pcc_gc_tracking_young_bit)!=0;
    int loops=0,admitted=0;
    while(pcc_gc_cycle_full_counter(3)==1 && loops++<100000){
        pcc_gc_cycle_full_step();
        if(py_gc_index_find(fresh)!=0){admitted=1;break;}
    }
    printf("begin_count=%d young_before=%d index_before=%d young_after=%d retired=%ld phase_after_young=%ld admitted=%d steps=%d phase=%ld cycles_delta=%ld\n",
           begin_count,young_before,before,young_after,(long)retired,(long)phase_after_young,admitted,loops,
           (long)pcc_gc_cycle_full_counter(3),(long)(pcc_gc_cycle_full_counter(0)-start_cycle));
    py_gc_disable(); py_decref(fresh); py_decref(root); py_gc_collect();
    return 0;
}
