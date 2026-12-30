"""Last owned edge transferred out of a stopped-world disposal cannot run user code."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_gc_granule_is_object_start(void *);
static int called, bad, worker_done, mode;
static int order[8];
typedef struct { PyObject_HEAD int kind; } Probe;
static void *worker(void *ignored) {
    (void)ignored;
    pcc_gc_default_table_lock();
    worker_done=pcc_gc_tracked_table_owned_by_current() && pcc_thread_no_park_depth()==1;
    pcc_gc_default_table_unlock();
    if(py_gc_collect()!=0) worker_done=0;
    return 0;
}
static void observe(int kind) {
    int table=pcc_gc_tracked_table_owned_by_current();
    int world=pcc_thread_owns_stopped_world();
    int park=pcc_thread_no_park_depth();
    if(called<8) order[called]=kind;
    called++;
    worker_done=0;
    if(!table && !world && !park) {
        void *thread=0,*result=0;
        if(pcc_thread_start(&thread,worker,0)!=0 ||
            pcc_thread_join(thread,&result)!=0 || result) worker_done=0;
    }
    if(table||world||park||!worker_done) bad=1;
    printf("mode=%d kind=%d table=%d world=%d no-park=%d worker=%d\n",
        mode,kind,table,world,park,worker_done);
}
static void probe_dealloc(PyObject *self) { observe(((Probe*)self)->kind);PyObject_GC_Del(self);}
static PyTypeObject ProbeType={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.LastEdge",
    .tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_dealloc=probe_dealloc,
    .tp_new=PyType_GenericNew,
};
int main(void) {
    py_gc_init(); py_gc_disable();
    if(PyType_Ready(&ProbeType)!=0) return 2;
    for(mode=0;mode<3;++mode) {
        called=bad=0;
        PyObject *o=PyType_GenericAlloc(&ProbeType,0);
        PyObject *list=py_list_new(0);
        PyObject *second=PyType_GenericAlloc(&ProbeType,0);
        if(!o||!list||!second||py_gc_is_tracked(o)||py_gc_is_tracked(second)) return 3;
        ((Probe*)o)->kind=1;
        ((Probe*)second)->kind=2;
        py_list_append(list,list);
        py_list_append(list,o);
        py_list_append(list,second);
        if(mode!=1) Py_DECREF(o);
        Py_DECREF(second);
        Py_DECREF(list);
        if(mode==2) {
            while(pcc_stop_the_world()!=0) pcc_thread_safepoint();
            if(pcc_stop_the_world()!=0) return 4;
            pcc_gc_default_table_lock(); pcc_gc_default_table_lock();
        }
        int64_t found=py_gc_collect();
        printf("mode=%d found=%lld callbacks=%d\n",mode,(long long)found,called);
        if(found!=1||bad||called!=(mode==1?1:2)) return 5;
        if(mode==1) {
            if(order[0]!=2||Py_REFCNT(o)!=1) return 6;
            Py_DECREF(o);
            if(called!=2||bad||order[1]!=1) return 7;
        } else if(order[0]!=1||order[1]!=2) return 8;
        if(mode==2) {
            if(!pcc_gc_tracked_table_owned_by_current()||!pcc_thread_owns_stopped_world()) return 9;
            pcc_gc_default_table_unlock();
            if(!pcc_gc_tracked_table_owned_by_current()||pcc_thread_no_park_depth()!=1) return 10;
            pcc_gc_default_table_unlock();
            if(pcc_gc_tracked_table_owned_by_current()||pcc_thread_no_park_depth()!=0) return 11;
            if(pcc_resume_world()!=0||!pcc_thread_owns_stopped_world()) return 12;
            if(pcc_resume_world()!=0||pcc_thread_owns_stopped_world()) return 13;
        }
    }
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_last_edge_callbacks_run_after_all_borrowed_locks(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"deferred-last-edge",SOURCE,pcc_runtime_archive)==(
        b"mode=0 kind=1 table=0 world=0 no-park=0 worker=1\n"
        b"mode=0 kind=2 table=0 world=0 no-park=0 worker=1\n"
        b"mode=0 found=1 callbacks=2\n"
        b"mode=1 kind=2 table=0 world=0 no-park=0 worker=1\n"
        b"mode=1 found=1 callbacks=1\n"
        b"mode=1 kind=1 table=0 world=0 no-park=0 worker=1\n"
        b"mode=2 kind=1 table=0 world=0 no-park=0 worker=1\n"
        b"mode=2 kind=2 table=0 world=0 no-park=0 worker=1\n"
        b"mode=2 found=1 callbacks=2\n"
    )
