"""Actual C-extension terminal callback and resurrection after cycle cleanup."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
extern int64_t pcc_gc_granule_is_object_start(void *);
extern int64_t pcc_capi_cext_release_hold(PyObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
static int mode,worker_done;
static PyObject *saved;
static void *worker(void *ignored) {
    (void)ignored;
    extern void pcc_gc_default_table_lock(void);
    extern void pcc_gc_default_table_unlock(void);
    pcc_gc_default_table_lock();
    worker_done=pcc_gc_tracked_table_owned_by_current() && pcc_thread_no_park_depth()==1;
    pcc_gc_default_table_unlock();
    // A real nested GC must admit while the callback waits. Any other
    // pending extension still has its original positive collection hold.
    if(py_gc_collect()!=0) worker_done=0;
    return 0;
}
typedef struct {
    PyObject_HEAD
    PyObject *child;
} Probe;
static int called, table_owned, world_owned, park_depth, child_nonnull;
static int probe_traverse(PyObject *self, visitproc visit, void *arg) {
    Probe *p=(Probe*)self; Py_VISIT(p->child); return 0;
}
static void probe_dealloc(PyObject *self) {
    Probe *p=(Probe*)self;
    called++;
    table_owned=pcc_gc_tracked_table_owned_by_current();
    world_owned=pcc_thread_owns_stopped_world();
    park_depth=pcc_thread_no_park_depth();
    child_nonnull=p->child!=0;
    worker_done=0;
    if(!table_owned&&!world_owned&&!park_depth) {
        void *thread=0,*result=0;
        if(pcc_thread_start(&thread,worker,0)!=0 ||
           pcc_thread_join(thread,&result)!=0 || result) worker_done=0;
    }
    printf("cext dealloc mode=%d table=%d world=%d no-park=%d child=%d worker=%d\n",
        mode,table_owned,world_owned,park_depth,child_nonnull,worker_done);
    Py_XDECREF(p->child);
    p->child=0;
    if(mode==1||mode==3) {
        // A legacy/custom C deallocator may resurrect its terminal owner.
        Py_SET_REFCNT(self,1);
        saved=self;
    }
    PyObject_GC_Del(self);
}
static PyTypeObject ProbeType={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.GCDispose",
    .tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=probe_traverse,
    .tp_dealloc=probe_dealloc,
    .tp_new=PyType_GenericNew,
};
int main(void) {
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&ProbeType)!=0) return 2;
    for(mode=0;mode<2;++mode) {
        called=0;
        Probe *o=(Probe*)PyType_GenericAlloc(&ProbeType,0);
        if(!o || pcc_gc_granule_is_object_start(o)!=1) return 3;
        if(!py_gc_is_tracked((PyObject*)o)) PyObject_GC_Track(o);
        pcc_gc_store_ptr((PyObject*)o,&o->child,(PyObject*)o);
        if(!py_gc_is_tracked((PyObject*)o)) return 4;
        Py_DECREF((PyObject*)o);
        int64_t found=py_gc_collect();
        printf("cext found=%lld dealloc=%d resurrected=%d\n",
               (long long)found,called,saved!=0);
        if(called!=1||child_nonnull) return 5;
        if(table_owned||world_owned||park_depth||!worker_done) return 9;
        if(mode==0 && (found!=1||saved||pcc_gc_granule_is_object_start(o)==1)) return 6;
        if(mode==1) {
            if(found!=0||saved!=(PyObject*)o||Py_REFCNT(saved)!=1||
               !py_gc_is_tracked(saved)) return 7;
            mode=2;
            PyObject *release=saved; saved=0;
            Py_DECREF(release);
            if(called!=2||table_owned||world_owned||park_depth||!worker_done||saved) return 8;
        }
    }
    mode=3; called=0;
    Probe *o=(Probe*)PyType_GenericAlloc(&ProbeType,0);
    PyObject *list=py_list_new(0);
    if(!o||!list) return 10;
    if(!py_gc_is_tracked((PyObject*)o)) PyObject_GC_Track(o);
    pcc_gc_store_ptr((PyObject*)o,&o->child,list);
    py_list_append(list,(PyObject*)o);
    Py_DECREF((PyObject*)o);
    Py_DECREF(list);
    int64_t found=py_gc_collect();
    printf("mixed found=%lld dealloc=%d resurrected=%d\n",(long long)found,called,saved!=0);
    if(found!=1||called!=1||saved!=(PyObject*)o||Py_REFCNT(saved)!=1||
       !py_gc_is_tracked(saved)||pcc_gc_granule_is_object_start(list)==1||
       table_owned||world_owned||park_depth||child_nonnull||!worker_done) return 11;
    mode=4;
    PyObject *release=saved; saved=0;
    Py_DECREF(release);
    if(called!=2||table_owned||world_owned||park_depth||!worker_done||saved||
       pcc_gc_granule_is_object_start(o)==1) return 12;
    mode=5; called=0;
    Probe *other=(Probe*)PyType_GenericAlloc(&ProbeType,0);
    if(!other) return 13;
    Py_INCREF((PyObject*)other);
    int64_t status=pcc_capi_cext_release_hold((PyObject*)other);
    if(status!=0||called||Py_REFCNT((PyObject*)other)!=1||
       pcc_gc_granule_is_object_start(other)!=1) return 14;
    printf("extension hold status=%lld owners=%lld\n",(long long)status,(long long)Py_REFCNT((PyObject*)other));
    Py_DECREF((PyObject*)other);
    if(called!=1||table_owned||world_owned||park_depth||!worker_done||
       pcc_gc_granule_is_object_start(other)==1) return 15;
    mode=6; called=0;
    Probe *a=(Probe*)PyType_GenericAlloc(&ProbeType,0);
    Probe *b=(Probe*)PyType_GenericAlloc(&ProbeType,0);
    if(!a||!b) return 16;
    if(!py_gc_is_tracked((PyObject*)a)) PyObject_GC_Track(a);
    if(!py_gc_is_tracked((PyObject*)b)) PyObject_GC_Track(b);
    pcc_gc_store_ptr((PyObject*)a,&a->child,(PyObject*)b);
    pcc_gc_store_ptr((PyObject*)b,&b->child,(PyObject*)a);
    Py_DECREF((PyObject*)a); Py_DECREF((PyObject*)b);
    if(py_gc_collect()!=2||called!=2||!worker_done||saved||
       pcc_gc_granule_is_object_start(a)==1||pcc_gc_granule_is_object_start(b)==1) return 17;
    printf("two extensions retired exactly once\n");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_cext_terminal_callback_runs_unlocked(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"cext-terminal-callback",SOURCE,pcc_runtime_archive)==(
        b"cext dealloc mode=0 table=0 world=0 no-park=0 child=0 worker=1\n"
        b"cext found=1 dealloc=1 resurrected=0\n"
        b"cext dealloc mode=1 table=0 world=0 no-park=0 child=0 worker=1\n"
        b"cext found=0 dealloc=1 resurrected=1\n"
        b"cext dealloc mode=2 table=0 world=0 no-park=0 child=0 worker=1\n"
        b"cext dealloc mode=3 table=0 world=0 no-park=0 child=0 worker=1\n"
        b"mixed found=1 dealloc=1 resurrected=1\n"
        b"cext dealloc mode=4 table=0 world=0 no-park=0 child=0 worker=1\n"
        b"extension hold status=0 owners=1\n"
        b"cext dealloc mode=5 table=0 world=0 no-park=0 child=0 worker=1\n"
        b"cext dealloc mode=6 table=0 world=0 no-park=0 child=0 worker=1\n"
        b"cext dealloc mode=6 table=0 world=0 no-park=0 child=0 worker=1\n"
        b"two extensions retired exactly once\n"
    )
