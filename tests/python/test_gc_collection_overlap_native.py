"""Both full-collector entry paths are excluded during actual user callbacks."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern void py_class_add_method(PyClassObject *, const char *, PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);
extern int64_t pcc_gc_backend0_full_begin(void);
extern void pcc_gc_young_request_set(int64_t);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_concurrent_batch(void);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
extern int32_t pcc_gc_full_phase;
extern void *pcc_gc_full_state;
extern int64_t pcc_gc_full_work_done;
static int mode, called, bad;
static PyObject *finalize(PyObject *self) {
    (void)self;
    ++called;
    if(pcc_thread_owns_stopped_world() || pcc_gc_tracked_table_owned_by_current()) bad=1;
    int32_t phase=pcc_gc_full_phase;
    void *state=pcc_gc_full_state;
    int64_t work=pcc_gc_full_work_done;
    if((phase!=0)!=mode) bad=2;
    int64_t begin=pcc_gc_backend0_full_begin();
    int64_t step=pcc_gc_backend0_full_step();
    int64_t worker=pcc_gc_backend0_full_concurrent_batch();
    if(begin || step!=mode || worker || phase!=pcc_gc_full_phase ||
       state!=pcc_gc_full_state || work!=pcc_gc_full_work_done) bad=3;
    if(pcc_thread_owns_stopped_world() || pcc_gc_tracked_table_owned_by_current()) bad=4;
    printf("callback active=%d begin=%lld step=%lld worker=%lld unchanged=%d\n",
        mode,(long long)begin,(long long)step,(long long)worker,
        phase==pcc_gc_full_phase && state==pcc_gc_full_state && work==pcc_gc_full_work_done);
    return py_None;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    pcc_gc_backend0_full_set_concurrent(0);
    pcc_gc_backend0_full_set_slice_us(0);
    py_gc_set_threshold(1000000,1000000,1000000);
    const char *fields[1]={"self"};
    PyClassObject *cls=py_class_new("CollectionOverlap",0,0,fields,1);
    if(!cls) return 2;
    py_class_add_method(cls,"__del__",(PyObject*)(uintptr_t)finalize);
    for(mode=0;mode<2;++mode) {
        called=bad=0;
        if(mode) {
            py_gc_enable();
            if(!pcc_gc_backend0_full_begin() || !pcc_gc_full_phase) return 3;
            py_gc_disable();
        }
        PyObject *obj=py_instance_new(cls);
        if(!obj) return 4;
        py_instance_set_field((PyInstanceObject*)obj,0,obj);
        py_decref(obj);
        // A complete view intentionally aborts the active bounded cycle.
        // The ordinary young-request path may collect concurrently with a
        // dormant full cycle; its callback must not advance that cycle.
        if(mode) pcc_gc_young_request_set(1);
        int64_t freed=py_gc_collect();
        if(mode) pcc_gc_young_request_set(0);
        if(freed!=1 || called!=1 || bad || py_err_occurred()) {
            printf("failure freed=%lld called=%d bad=%d phase=%d\n",(long long)freed,called,bad,pcc_gc_full_phase);
            return 5;
        }
        if(mode) {
            for(int i=0;i<20000&&pcc_gc_full_phase;++i) pcc_gc_backend0_full_step();
            if(pcc_gc_full_phase) return 6;
        }
    }
    py_decref((PyObject*)cls);
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_callback_blocks_stopped_and_concurrent_full_progress(tmp_path, pcc_runtime_archive):
    out = run_witness(tmp_path, "collection-overlap", SOURCE, pcc_runtime_archive)
    assert out == (
        b"callback active=0 begin=0 step=0 worker=0 unchanged=1\n"
        b"callback active=1 begin=0 step=1 worker=0 unchanged=1\n"
    )
