"""Direct-value extension edges survive concurrent handoff and collect automatically."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

PROGRAM = r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_granule_is_object_start(void *);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern void pcc_gc_young_request_set(int64_t);
extern int32_t pcc_gc_full_finished;
typedef struct {PyObject_HEAD PyObject *child;} Probe;
static int cleared, retired, bad;
static int traverse(PyObject *obj,visitproc visit,void *arg) {
    Probe *p=(Probe*)obj;
    if(!pcc_thread_owns_stopped_world())bad=1;
    return p->child?visit(p->child,arg):0;
}
static int clear(PyObject *obj) {
    Probe *p=(Probe*)obj;
    if(pcc_thread_owns_stopped_world()||pcc_thread_no_park_depth())bad=2;
    cleared++;Py_CLEAR(p->child);return 0;
}
static void dealloc(PyObject *obj) {
    Probe *p=(Probe*)obj;retired++;Py_XDECREF(p->child);p->child=0;
    PyObject_GC_Del(obj);
}
static PyTypeObject Type={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.AutomaticDirect",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,};
static int cycle(int concurrent,int64_t *collected) {
    pcc_gc_backend0_full_set_concurrent(concurrent);
    pcc_gc_backend0_full_set_slice_us(100);
    int64_t initial=pcc_gc_backend0_full_counter(0),batches=pcc_gc_backend0_full_counter(4);
    if(!pcc_gc_backend0_full_begin())return 1;
    for(int i=0;i<1000000;i++){
        int64_t r=0;
        if(!concurrent||!pcc_gc_backend0_full_counter(5)){
            if(pcc_gc_backend0_full_counter(3))r=pcc_gc_backend0_full_step();
        }else pcc_thread_safepoint();
        if(r==2||(concurrent&&__atomic_exchange_n(&pcc_gc_full_finished,0,__ATOMIC_ACQ_REL))){
            __atomic_store_n(&pcc_gc_full_finished,0,__ATOMIC_RELEASE);
            pcc_gc_young_request_set(3);
            *collected+=pcc_gc_collect(pcc_gc_backend0_full_counter(3)==0?2:0);
            pcc_gc_young_request_set(0);
        }
        if(!pcc_gc_backend0_full_counter(3)&&pcc_gc_backend0_full_counter(0)!=initial){
            pcc_gc_backend0_full_set_concurrent(0);
            if(concurrent&&pcc_gc_backend0_full_counter(4)<=batches)return 3;
            return 0;
        }
    }
    return 2;
}
int self_cycle(int mode) {
    int64_t collected=0;
    Probe *o=(Probe*)PyType_GenericAlloc(&Type,0);
    if(!o)return 10;
    if(!py_gc_is_tracked((PyObject*)o))PyObject_GC_Track(o);
    pcc_gc_store_ptr((PyObject*)o,&o->child,(PyObject*)o);
    if(mode&&py_gc_collect())return 11;
    Py_DECREF((PyObject*)o);
    py_gc_enable();
    if(mode==0){
        pcc_gc_young_request_set(1);collected=pcc_gc_collect(0);pcc_gc_young_request_set(0);
    }else if(cycle(mode==2,&collected))return 12;
    py_gc_disable();
    if(collected!=1||cleared!=1||retired!=1||bad||pcc_gc_granule_is_object_start(o)==1)
       return 13;
    printf("mode=%d collected=1 clear=1 retired=1\n",mode);
    cleared=retired=bad=0;
    return 0;
}
int main(void) {
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&Type))return 1;
    for(int i=0;i<3;i++){int rc=self_cycle(i);if(rc)return rc;}
    Probe *o=(Probe*)PyType_GenericAlloc(&Type,0);
    PyObject *child=py_list_new(0);
    if(!o||!child)return 2;
    py_list_append(child,child);
    py_list_append(child,(PyObject*)o);
    pcc_gc_store_ptr((PyObject*)o,&o->child,child);
    py_decref(child); /* only the direct extension edge reaches the cyclic child */
    if(py_gc_collect()||bad)return 3;
    py_gc_enable();
    int64_t kept=0;if(cycle(1,&kept))return 4;
    if(kept||bad||cleared||retired||py_list_len(child)!=2||o->child!=child||
       pcc_gc_granule_is_object_start(child)!=1||pcc_gc_granule_is_object_start(o)!=1)return 5;
    Py_DECREF((PyObject*)o); /* remove the last external owner */
    int64_t dead=0;if(cycle(1,&dead))return 6;
    if(dead!=2||bad||cleared!=1||retired!=1||pcc_gc_granule_is_object_start(child)==1||
       pcc_gc_granule_is_object_start(o)==1){
       printf("dead=%lld bad=%d clear=%d retired=%d livechild=%lld liveext=%lld\n",
         (long long)dead,bad,cleared,retired,(long long)pcc_gc_granule_is_object_start(child),(long long)pcc_gc_granule_is_object_start(o));
       return 7;
    }
    if(py_gc_collect()!=0)return 8;
    printf("rooted child retained; after drop collected=%lld clear=%d retired=%d\n",(long long)dead,cleared,retired);
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_direct_value_concurrent_root_and_reclaim(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"gc-auto-rooted-direct",PROGRAM,pcc_runtime_archive)==(
        b"mode=0 collected=1 clear=1 retired=1\n"
        b"mode=1 collected=1 clear=1 retired=1\n"
        b"mode=2 collected=1 clear=1 retired=1\n"
        b"rooted child retained; after drop collected=2 clear=1 retired=1\n")
