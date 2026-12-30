"""Native direct-value C extension closure, callback handoff and retention."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_granule_is_object_start(void *);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
typedef struct {PyObject_HEAD PyObject *child;} Probe;
static int mode,clears,retired,violation,worker_ok,finalizers;
static PyObject *saved, *first, *second, *untracked;
static void *worker(void *ignored) {
    (void)ignored;
    extern void pcc_gc_default_table_lock(void);
    extern void pcc_gc_default_table_unlock(void);
    pcc_gc_default_table_lock();
    worker_ok=pcc_gc_tracked_table_owned_by_current() && pcc_thread_no_park_depth()==1;
    pcc_gc_default_table_unlock();
    if(py_gc_collect()!=0)worker_ok=0; // outer exact owner must exclude nested collect
    return 0;
}
static int traverse(PyObject *self,visitproc visit,void *arg){
    Probe *p=(Probe *)self;
    if(mode) return p->child?visit(p->child,arg):0;
    Py_VISIT(p->child);return 0;
}
static int clear(PyObject *self){
    Probe *p=(Probe *)self;
    clears++;
    if(pcc_gc_tracked_table_owned_by_current()||pcc_thread_owns_stopped_world()||pcc_thread_no_park_depth())violation=1;
    if(!violation){
        void *t=0,*r=0;
        if(pcc_thread_start(&t,worker,0)!=0||pcc_thread_join(t,&r)!=0||r||!worker_ok)violation=1;
    }
    if(mode==3){Py_INCREF(self);saved=self;}
    if(mode==4)return -1;
    if(mode==7)return 0; /* success is not evidence that an opaque edge vanished */
    if(mode==6){
        if(clears!=1){violation=1;return -1;}
        untracked=self==first?second:first;
        PyObject_GC_UnTrack(untracked);
    }
    if(mode==5){PyObject_GC_UnTrack(self);return 0;}
    Py_CLEAR(p->child);
    return 0;
}
static void dealloc(PyObject *self){
    Probe *p=(Probe *)self;
    retired++;
    Py_XDECREF(p->child);p->child=0;
    PyObject_GC_Del(self);
}
static void finalize(PyObject *self){(void)self;finalizers++;}
static PyTypeObject Type={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.DirectClear",
    .tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,
};
static PyTypeObject NoClearType={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.NoClear",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,
};
static PyTypeObject FinalizerType={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.Finalizer",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_finalize=finalize,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,
};
extern PyObject *py_weakref_new(PyObject *,PyObject *);
extern PyObject *py_weakref_call(PyObject *);
int main(void){
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&Type)!=0||PyType_Ready(&NoClearType)!=0||PyType_Ready(&FinalizerType)!=0)return 1;
    for(mode=0;mode<12;mode++){
        clears=retired=violation=worker_ok=finalizers=0;saved=0;
        Probe *o=(Probe *)PyType_GenericAlloc(mode==8?&NoClearType:(mode==9?&FinalizerType:&Type),0);
        if(!o)return 2;
        if(!py_gc_is_tracked((PyObject *)o))PyObject_GC_Track(o);
        PyObject *list=NULL;
        if(mode==6){
            first=(PyObject *)o;
            second=PyType_GenericAlloc(&Type,0);
            if(!second)return 10;
            if(!py_gc_is_tracked(second))PyObject_GC_Track(second);
            pcc_gc_store_ptr(second,&((Probe *)second)->child,second);
            Py_DECREF(second);
            untracked=NULL;
        }
        if(mode==2){
            list=py_list_new(0);
            pcc_gc_store_ptr((PyObject *)o,&o->child,list);
            py_list_append(list,(PyObject *)o);
            Py_DECREF(list);
        }else pcc_gc_store_ptr((PyObject *)o,&o->child,(PyObject *)o);
        PyObject *wr=NULL;
        if(mode==10){wr=py_weakref_new((PyObject *)o,NULL);if(!wr)return 13;}
        if(mode!=11)Py_DECREF((PyObject *)o);
        int64_t n=py_gc_collect();
        int live=pcc_gc_granule_is_object_start(o)==1;
        printf("mode=%d collected=%lld clears=%d retired=%d live=%d violation=%d\n",mode,(long long)n,clears,retired,mode==6?pcc_gc_granule_is_object_start(untracked)==1:live,violation);
        if(mode==0){if(n!=1||retired!=1||live)return 3;}
        if(mode==1){if(n!=1||clears!=1||retired!=1||live||violation||!worker_ok)return 4;}
        if(mode==2){if(n!=2||clears!=1||retired!=1||live||violation||!worker_ok||pcc_gc_granule_is_object_start(list)==1)return 5;}
        if(mode==3){
            if(n||clears!=1||retired||!live||violation||!worker_ok||saved!=(PyObject *)o)return 6;
            Py_DECREF(saved);saved=0;
            if(retired!=1||pcc_gc_granule_is_object_start(o)==1)return 7;
        }
        if(mode==4||mode==5||mode==7){
            if(n||clears!=1||retired||!live||violation||!worker_ok)return 8;
            Py_INCREF((PyObject *)o);
            pcc_gc_store_ptr((PyObject *)o,&o->child,NULL);
            Py_DECREF((PyObject *)o);
            if(retired!=1||pcc_gc_granule_is_object_start(o)==1)return 9;
        }
        if(mode==9||mode==10){
            if(n!=1||clears!=1||retired!=1||live||violation||finalizers!=(mode==9?1:0))return 14;
            if(wr){
                PyObject *target=py_weakref_call(wr);
                if(target!=Py_None)return 15;
                Py_DECREF(target);Py_DECREF(wr);
            }
        }
        if(mode==8||mode==11){
            if(n||clears||retired||!live||violation||finalizers)return 14;
            if(wr){
                PyObject *target=py_weakref_call(wr);
                if(target!=(PyObject *)o)return 15;
                Py_DECREF(target);
                Py_DECREF(wr);
            }
            if(mode!=11)Py_INCREF((PyObject *)o);
            pcc_gc_store_ptr((PyObject *)o,&o->child,NULL);
            Py_DECREF((PyObject *)o);
            if(retired!=1||pcc_gc_granule_is_object_start(o)==1)return 16;
        }
        if(mode==6){
            if(n!=1||clears!=1||retired!=1||violation||!untracked||
               pcc_gc_granule_is_object_start(untracked)!=1||py_gc_is_tracked(untracked)) return 11;
            Py_INCREF(untracked);
            pcc_gc_store_ptr(untracked,&((Probe *)untracked)->child,NULL);
            Py_DECREF(untracked);
            if(retired!=2||pcc_gc_granule_is_object_start(untracked)==1)return 12;
        }
    }
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_cext_direct_clear(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,"cext-value-clear",SOURCE,pcc_runtime_archive)==(
        b'mode=0 collected=1 clears=0 retired=1 live=0 violation=0\n'
        b'mode=1 collected=1 clears=1 retired=1 live=0 violation=0\n'
        b'mode=2 collected=2 clears=1 retired=1 live=0 violation=0\n'
        b'mode=3 collected=0 clears=1 retired=0 live=1 violation=0\n'
        b'mode=4 collected=0 clears=1 retired=0 live=1 violation=0\n'
        b'mode=5 collected=0 clears=1 retired=0 live=1 violation=0\n'
        b'mode=6 collected=1 clears=1 retired=1 live=1 violation=0\n'
        b'mode=7 collected=0 clears=1 retired=0 live=1 violation=0\n'
        b'mode=8 collected=0 clears=0 retired=0 live=1 violation=0\n'
        b'mode=9 collected=1 clears=1 retired=1 live=0 violation=0\n'
        b'mode=10 collected=1 clears=1 retired=1 live=0 violation=0\n'
        b'mode=11 collected=0 clears=0 retired=0 live=1 violation=0\n'
    )
