"""A collection borrowing a stopped-world table must release it for user code."""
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
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
extern int64_t pcc_gc_tracked_materialize(void);
extern void pcc_gc_tracked_dematerialize(int64_t);
extern int64_t pcc_gc_backend0_collect_candidates(void *, int64_t);
extern void *py_gc_index_find(PyObject *);
extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
typedef struct { void *node; PyObject *object; } Candidate;
static int called, table_owned, world_owned, park_depth, worker_done;
static void *worker(void *unused) {
    (void)unused;
    pcc_gc_default_table_lock();
    if(pcc_gc_tracked_table_owned_by_current() && pcc_thread_no_park_depth()==1)
        worker_done=1;
    pcc_gc_default_table_unlock();
    return 0;
}
static PyObject *finalize(PyObject *self) {
    (void)self;
    called++;
    table_owned=pcc_gc_tracked_table_owned_by_current();
    world_owned=pcc_thread_owns_stopped_world();
    park_depth=pcc_thread_no_park_depth();
    if(!table_owned && !world_owned && !park_depth) {
        void *thread=0, *result=0;
        if(pcc_thread_start(&thread,worker,0)!=0 ||
           pcc_thread_join(thread,&result)!=0 || result) worker_done=0;
    }
    printf("callback borrowed-table=%d world=%d no-park=%d worker=%d\n",
           table_owned,world_owned,park_depth,worker_done);
    return py_None;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    const char *fields[1]={"self"};
    PyClassObject *cls=py_class_new("BorrowedTableCallback",0,0,fields,1);
    if(!cls) return 2;
    py_class_add_method(cls,"__del__",(PyObject*)(uintptr_t)finalize);
    PyObject *obj=py_instance_new(cls);
    if(!obj) return 3;
    py_instance_set_field((PyInstanceObject*)obj,0,obj);
    while(pcc_stop_the_world()!=0) pcc_thread_safepoint();
    if(pcc_stop_the_world()!=0) return 10;
    pcc_gc_default_table_lock();
    pcc_gc_default_table_lock();
    if(pcc_gc_tracked_materialize()<0) return 4;
    Candidate candidate={py_gc_index_find(obj),obj};
    if(!candidate.node) return 5;
    py_decref(obj);
    int64_t found=pcc_gc_backend0_collect_candidates(&candidate,1);
    if(found!=1||called!=1||!pcc_thread_owns_stopped_world()||
       !pcc_gc_tracked_table_owned_by_current()||pcc_thread_no_park_depth()!=1) return 6;
    pcc_gc_tracked_dematerialize(1);
    pcc_gc_default_table_unlock();
    if(!pcc_gc_tracked_table_owned_by_current()||pcc_thread_no_park_depth()!=1) return 7;
    pcc_gc_default_table_unlock();
    if(pcc_gc_tracked_table_owned_by_current()||pcc_thread_no_park_depth()!=0) return 8;
    if(pcc_resume_world()!=0 || !pcc_thread_owns_stopped_world()) return 11;
    if(pcc_resume_world()!=0 || pcc_thread_owns_stopped_world()) return 12;
    py_decref((PyObject*)cls);
    if(table_owned || world_owned || park_depth || !worker_done) return 9;
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_borrowed_table_released_before_callback(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"borrowed-table-callback",SOURCE,pcc_runtime_archive)==(
        b"callback borrowed-table=0 world=0 no-park=0 worker=1\n"
    )
