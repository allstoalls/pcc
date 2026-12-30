"""Actual direct-value extension weakref, finalizer and late-ref ordering."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_granule_is_object_start(void *);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
extern PyObject *py_weakref_new(PyObject *, PyObject *);
extern PyObject *py_weakref_call(PyObject *);
typedef struct {PyObject_HEAD PyObject *child;} Probe;
static int mode,weak_calls,finalizers,clears,retired,violation;
static PyObject *plain,*callback_ref,*callback_func,*saved,*late_ref;
static void check_unlocked(void){
    if(pcc_thread_owns_stopped_world()||pcc_thread_no_park_depth()||pcc_gc_tracked_table_owned_by_current())violation=1;
}
static int refers_to(PyObject *wr,PyObject *target){
    if(!wr)return 0;
    PyObject *v=py_weakref_call(wr);
    int ok=v==target;
    Py_XDECREF(v);
    return ok;
}
static PyObject *weak_callback(PyObject *unused, PyObject *ref){
    (void)unused;check_unlocked();weak_calls++;
    if(ref!=callback_ref||!refers_to(ref,Py_None)||finalizers||clears)violation=2;
    Py_INCREF(Py_None);return Py_None;
}
static PyMethodDef WeakMethod={"weak_callback",weak_callback,METH_O,NULL};
static int traverse(PyObject *self,visitproc visit,void *arg){
    Probe *p=(Probe *)self;
    return p->child?visit(p->child,arg):0;
}
static void finalize(PyObject *self){
    check_unlocked();finalizers++;
    if(mode==1||mode==2||mode==3){
        if(weak_calls!=1||!refers_to(plain,self)||!refers_to(callback_ref,Py_None)||clears)violation=3;
    }
    if(mode==2){Py_INCREF(self);saved=self;}
    if(mode==3){late_ref=py_weakref_new(self,callback_func);if(!late_ref)violation=4;}
}
static int clear(PyObject *self){
    check_unlocked();clears++;
    if(mode==0&&!refers_to(plain,Py_None))violation=5;
    if(mode==1||mode==3){
        if(finalizers!=1||weak_calls!=1||!refers_to(plain,Py_None)||!refers_to(callback_ref,Py_None))violation=6;
    }
    if(mode==3&&!refers_to(late_ref,Py_None))violation=7;
    Probe *p=(Probe *)self;
    if(mode==4){
        if(clears==1){
            late_ref=py_weakref_new(p->child,callback_func);
            if(!late_ref)violation=8;
        }else if(clears==2){
            if(!refers_to(late_ref,Py_None)||weak_calls)violation=9;
        }
    }
    Py_CLEAR(p->child);return 0;
}
static void dealloc(PyObject *self){Probe *p=(Probe *)self;retired++;Py_XDECREF(p->child);p->child=0;PyObject_GC_Del(self);}
static PyTypeObject PlainType={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.PlainDirect",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,};
static PyTypeObject FinalizeType={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.FinalizedDirect",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_finalize=finalize,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,};
int main(void){
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&PlainType)||PyType_Ready(&FinalizeType))return 1;
    callback_func=PyCFunction_New(&WeakMethod,NULL);
    if(!callback_func)return 2;
    int bad=0;
    for(mode=0;mode<4;mode++){
        weak_calls=finalizers=clears=retired=violation=0;
        saved=late_ref=callback_ref=NULL;
        Probe *o=(Probe *)PyType_GenericAlloc(mode==0?&PlainType:&FinalizeType,0);
        if(!o)return 3;
        if(!py_gc_is_tracked((PyObject *)o))PyObject_GC_Track(o);
        pcc_gc_store_ptr((PyObject *)o,&o->child,(PyObject *)o);
        plain=py_weakref_new((PyObject *)o,NULL);if(!plain)return 4;
        if(mode!=0){callback_ref=py_weakref_new((PyObject *)o,callback_func);if(!callback_ref)return 5;}
        Py_DECREF((PyObject *)o);
        int64_t n=py_gc_collect();
        int live=pcc_gc_granule_is_object_start(o)==1;
        printf("mode=%d collected=%lld weak=%d final=%d clear=%d retired=%d live=%d violation=%d\n",
          mode,(long long)n,weak_calls,finalizers,clears,retired,live,violation);
        if(mode==2){
            if(n||weak_calls!=1||finalizers!=1||clears||retired||!live||violation||
               saved!=(PyObject *)o||!refers_to(plain,saved)||!refers_to(callback_ref,Py_None))bad=1;
        }else{
            if(n!=1||weak_calls!=(mode?1:0)||finalizers!=(mode?1:0)||clears!=1||retired!=1||live||violation||
               !refers_to(plain,Py_None)||(mode&&!refers_to(callback_ref,Py_None)))bad=1;
        }
        // Test cleanup of any deliberately retained or resurrected object.
        if(live){
            Py_INCREF((PyObject *)o);
            pcc_gc_store_ptr((PyObject *)o,&o->child,NULL);
            Py_DECREF((PyObject *)o);
            if(saved){Py_DECREF(saved);saved=NULL;}
        }
        Py_XDECREF(late_ref);Py_XDECREF(callback_ref);Py_DECREF(plain);
    }
    mode=4;weak_calls=finalizers=clears=retired=violation=0;late_ref=NULL;
    Probe *left=(Probe *)PyType_GenericAlloc(&PlainType,0);
    Probe *right=(Probe *)PyType_GenericAlloc(&PlainType,0);
    if(!left||!right)return 7;
    if(!py_gc_is_tracked((PyObject *)left))PyObject_GC_Track(left);
    if(!py_gc_is_tracked((PyObject *)right))PyObject_GC_Track(right);
    pcc_gc_store_ptr((PyObject *)left,&left->child,(PyObject *)right);
    pcc_gc_store_ptr((PyObject *)right,&right->child,(PyObject *)left);
    Py_DECREF((PyObject *)left);Py_DECREF((PyObject *)right);
    int64_t two=py_gc_collect();
    printf("mode=4 collected=%lld weak=%d final=%d clear=%d retired=%d live=%d violation=%d\n",
      (long long)two,weak_calls,finalizers,clears,retired,
      pcc_gc_granule_is_object_start(left)==1||pcc_gc_granule_is_object_start(right)==1,violation);
    if(two!=2||weak_calls||finalizers||clears!=2||retired!=2||violation||
       !refers_to(late_ref,Py_None)||pcc_gc_granule_is_object_start(left)==1||
       pcc_gc_granule_is_object_start(right)==1)bad=1;
    Py_XDECREF(late_ref);
    Py_DECREF(callback_func);
    return bad?6:42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_native_raw_extension_weak_and_finalizer_order(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"cext-weak-finalizer",SOURCE,pcc_runtime_archive)==(
        b'mode=0 collected=1 weak=0 final=0 clear=1 retired=1 live=0 violation=0\n'
        b'mode=1 collected=1 weak=1 final=1 clear=1 retired=1 live=0 violation=0\n'
        b'mode=2 collected=0 weak=1 final=1 clear=0 retired=0 live=1 violation=0\n'
        b'mode=3 collected=1 weak=1 final=1 clear=1 retired=1 live=0 violation=0\n'
        b'mode=4 collected=2 weak=0 final=0 clear=2 retired=2 live=0 violation=0\n'
    )
