"""A finalizer installed by a callback must be reconsidered before clearing."""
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
extern PyObject *py_instance_get_field(PyInstanceObject *, int32_t);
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
static PyClassObject *classes[3];
static int called[3], bad, worker_done;
static PyObject *rescued;

static void *worker(void *unused) {
    (void)unused;
    pcc_gc_default_table_lock();
    if(pcc_gc_tracked_table_owned_by_current() && pcc_thread_no_park_depth()==1)
        worker_done++;
    pcc_gc_default_table_unlock();
    return 0;
}
static void check(PyObject *self, int which) {
    called[which]++;
    PyObject *field=py_instance_get_field((PyInstanceObject *)self,0);
    if(field!=self) bad=1;
    if(field) py_decref(field);
    int table=pcc_gc_tracked_table_owned_by_current();
    int world=pcc_thread_owns_stopped_world(), park=pcc_thread_no_park_depth();
    printf("finalizer %d table=%d world=%d no-park=%d\n",which,table,world,park);
    if(table||world||park) {bad=1;return;}
    void *thread=0,*result=0;
    if(pcc_thread_start(&thread,worker,0)!=0||pcc_thread_join(thread,&result)!=0||result) bad=1;
}
static PyObject *first(PyObject *self) {
    check(self,0);
    if(RESURRECT) {py_incref(self);rescued=self;}
    return py_None;
}
static PyObject *second(PyObject *self) {
    check(self,1);
    py_class_add_method(classes[0],"__del__",(PyObject *)(uintptr_t)first);
    return py_None;
}
static PyObject *third(PyObject *self) {
    check(self,2);
    py_class_add_method(classes[1],"__del__",(PyObject *)(uintptr_t)second);
    return py_None;
}

int main(void) {
    py_gc_init(); py_gc_disable();
    const char *fields[1]={"self"};
    const char *names[3]={"LateFirst","LateSecond","Installer"};
    PyObject *items[3];
    for(int i=0;i<3;i++) {
        classes[i]=py_class_new(names[i],0,0,fields,1);
        items[i]=py_instance_new(classes[i]);
        py_instance_set_field((PyInstanceObject *)items[i],0,items[i]);
    }
    py_class_add_method(classes[2],"__del__",(PyObject *)(uintptr_t)third);
    while(pcc_stop_the_world()!=0) pcc_thread_safepoint();
    if(pcc_stop_the_world()!=0) return 3;
    pcc_gc_default_table_lock(); pcc_gc_default_table_lock();
    if(pcc_gc_tracked_materialize()<0) return 4;
    Candidate candidates[3];
    for(int i=0;i<3;i++) {
        candidates[i].node=py_gc_index_find(items[i]); candidates[i].object=items[i];
        if(!candidates[i].node) return 5;
        py_decref(items[i]);
    }
    int64_t found=pcc_gc_backend0_collect_candidates(candidates,3);
    if(found!=3-RESURRECT || bad || called[0]!=1 || called[1]!=1 || called[2]!=1 ||
       worker_done!=3 || !pcc_thread_owns_stopped_world() ||
       !pcc_gc_tracked_table_owned_by_current() || pcc_thread_no_park_depth()!=1) return 6;
    pcc_gc_tracked_dematerialize(1);
    pcc_gc_default_table_unlock();
    if(!pcc_gc_tracked_table_owned_by_current()) return 7;
    pcc_gc_default_table_unlock();
    if(pcc_gc_tracked_table_owned_by_current() || pcc_thread_no_park_depth()!=0) return 8;
    if(pcc_resume_world()!=0 || !pcc_thread_owns_stopped_world()) return 9;
    if(pcc_resume_world()!=0 || pcc_thread_owns_stopped_world()) return 10;
    if(RESURRECT) {
        if(!rescued||!py_gc_is_tracked(rescued)) return 11;
        PyObject *v=py_instance_get_field((PyInstanceObject*)rescued,0);
        if(v!=rescued) return 12;
        py_decref(v); py_decref(rescued); rescued=0;
        if(py_gc_collect()!=1||called[0]!=1) return 13;
    }
    for(int i=0;i<3;i++) py_decref((PyObject*)classes[i]);
    printf("retired=3 finalizers=3 worker=%d\n",worker_done);
    return 42;
}
'''


@pytest.mark.parametrize("resurrect",[0,1])
@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_late_finalizers_rechecked_before_clear(tmp_path,pcc_runtime_archive,resurrect):
    source="#define RESURRECT "+str(resurrect)+"\n"+SOURCE
    assert run_witness(tmp_path,"late-finalizer",source,pcc_runtime_archive)==(
        b"finalizer 2 table=0 world=0 no-park=0\n"
        b"finalizer 1 table=0 world=0 no-park=0\n"
        b"finalizer 0 table=0 world=0 no-park=0\n"
        b"retired=3 finalizers=3 worker=3\n")


def test_actual_bounded_retry_keeps_unsettled_graph():
    """Adversarial window: the selected finalizer disappears every retry."""
    from tests.python.test_gc0_late_weakref_clear import LateWeakrefCollection
    model=LateWeakrefCollection()
    objects=[model.target(finalizable=True) for _ in range(3)]
    # The three target helpers each have one graph node. Add the first's
    # child to model the actual monotone mark footprint.
    model.edges[objects[0]].append(objects[1])
    unreachable=model.malloc(24)
    for i,obj in enumerate(objects):
        model.store(unreachable,i*8,model.index[obj])
        model.store(model.index[obj],16,0)
        model.finalizers[obj]=lambda: None
    records=model.malloc(48)
    for i,obj in enumerate(objects):
        model.store(records,i*16,obj)
    scope=model.stack_alloc(16)
    model.stopped=True
    model.lock_table()
    model.ns["_open_deferred_drops"](scope)
    attempts=[]
    def vanished(record,count):
        assert not model.stopped and model.table_depth==0 and count==1
        attempts.append(model.load(record,0))
        return 0
    model.ns["_maybe_finalize_unreachable"]=vanished
    # This isolated test exercises the retry controller. Simulate a current
    # valid batch after each window, with the same pending class state.
    model.ns["_revalidate_callback_holds"]=lambda *args: None
    model.ns["_recheck_batch"]=lambda *args: None
    assert model.ns["_settle_late_finalizers"](records,unreachable,3,scope,1,0)==1
    assert attempts==[objects[0]]*3
    assert all(model.load(model.index[obj],16)&1 for obj in objects)
    assert model.stopped and model.table_depth==1
    model.ns["_close_deferred_drops"](scope)
    model.unlock_table()
