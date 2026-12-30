"""Incremental collector releases counted owners only at an unlocked gate."""
from pathlib import Path

import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE=r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
extern int64_t pcc_py_gc_minor_graph_lock_depth(void);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern void pcc_gc_backend0_full_release(PyObject *);
extern int64_t pcc_gc_backend0_full_drain_releases(void);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int32_t pcc_gc_backend4_auto_step_pending;
static int called,bad,worker_done,order[16],mode;
typedef struct {PyObject_HEAD int id;} Probe;
static PyTypeObject ProbeType;
static PyObject *make(int id) {
    PyObject *o=PyType_GenericAlloc(&ProbeType,0);
    if(o) ((Probe*)o)->id=id;
    return o;
}
static void *worker(void *ignored) {
    (void)ignored;
    pcc_gc_default_table_lock();
    if(pcc_gc_tracked_table_owned_by_current() && pcc_thread_no_park_depth()==1)
        worker_done++;
    pcc_gc_default_table_unlock();
    return 0;
}
static void dealloc(PyObject *self) {
    int id=((Probe*)self)->id;
    int graph=pcc_py_gc_minor_graph_lock_depth(), world=pcc_thread_owns_stopped_world(), park=pcc_thread_no_park_depth();
    order[called++]=id;
    if(graph||world||park) {bad=1;return;}
    void *thread=0,*result=0;
    if(pcc_thread_start(&thread,worker,0)!=0||pcc_thread_join(thread,&result)!=0||result) bad=1;
    if(id==2) {
        // While the old chain is detached, recursively publish and drain
        // a separate record. The old next record remains private.
        PyObject *fresh=make(3);
        if(!fresh) {bad=1;return;}
        pcc_py_gc_minor_graph_lock();
        pcc_gc_backend0_full_release(fresh);
        pcc_py_gc_minor_graph_unlock();
        if(pcc_gc_backend0_full_drain_releases()!=1) bad=1;
    }
    PyObject_GC_Del(self);
}
static PyTypeObject ProbeType={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.IncrementalRelease",
    .tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_dealloc=dealloc,
    .tp_new=PyType_GenericNew,
};
int main(void) {
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&ProbeType)!=0) return 2;
    for(mode=0;mode<3;mode++) {
        called=bad=worker_done=0;
        PyObject *a=make(1),*b=make(2);
        if(!a||!b||Py_REFCNT(a)!=1||Py_REFCNT(b)!=1) return 3;
        // Publish two real counted holds and preserve a separate request bit.
        pcc_gc_backend4_auto_step_pending=2;
        if(mode==0) pcc_py_gc_minor_graph_lock();
        else if(mode==1) {while(pcc_stop_the_world()!=0)pcc_thread_safepoint();}
        else pcc_gc_default_table_lock();
        pcc_gc_backend0_full_release(a);
        pcc_gc_backend0_full_release(b);
        if(pcc_gc_backend4_auto_step_pending!=3) return 4;
        int64_t blocked=pcc_gc_backend0_full_drain_releases();
        if(blocked!=0||called!=0||Py_REFCNT(a)!=1||Py_REFCNT(b)!=1) return 5;
        if(mode==0) pcc_py_gc_minor_graph_unlock();
        else if(mode==1) {if(pcc_resume_world()!=0)return 6;}
        else pcc_gc_default_table_unlock();
        int64_t released=pcc_gc_backend0_full_drain_releases();
        if(released!=2||called!=3||bad||worker_done!=3||order[0]!=2||order[1]!=3||order[2]!=1) return 7;
        printf("mode=%d refused=0 detached=2 callbacks=3 workers=3\n",mode);
        if(pcc_gc_backend0_full_drain_releases()!=0) return 8;
        PyObject *owner=make(4);
        if(!owner) return 9;
        Py_INCREF(owner);
        pcc_gc_backend0_full_release(owner);
        if(Py_REFCNT(owner)!=1||pcc_gc_backend0_full_drain_releases()!=0||called!=3) return 10;
        Py_DECREF(owner);
        if(called!=4||bad||order[3]!=4||worker_done!=4) return 11;
    }
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_incremental_release_guard_and_nested_detach(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"incremental-release",SOURCE,pcc_runtime_archive)==(
        b"mode=0 refused=0 detached=2 callbacks=3 workers=3\n"
        b"mode=1 refused=0 detached=2 callbacks=3 workers=3\n"
        b"mode=2 refused=0 detached=2 callbacks=3 workers=3\n")


def test_actual_oom_is_fail_stop_not_terminal_drop():
    from tests.python.runtime_body_model import load_functions
    runtime=Path(__file__).resolve().parents[2]/"pcc/runtime/py/freestanding_gc_backend0_incremental.py"
    class Abort(Exception):
        pass
    def abort():
        raise Abort
    ns=dict(malloc=lambda size:0,ptr_is_null=lambda p:int(p==0),
            pcc_platform_abort=abort,py_decref=lambda obj:pytest.fail("user code under graph lock"))
    load_functions(runtime,{"_queue_release"},ns,local_helpers=False)
    with pytest.raises(Abort):
        ns["_queue_release"](42)
