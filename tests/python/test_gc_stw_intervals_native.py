"""Native exact-collector pauses exclude actual unlocked callback time."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_platform_monotonic_us(void);
extern int64_t pcc_gc_telemetry(int64_t);
typedef struct {PyObject_HEAD PyObject *child;} Probe;
static int mode,violation,callbacks;
static int64_t callback_us;
static void callback_wait(void){
    callbacks++;
    if(pcc_thread_owns_stopped_world()||pcc_thread_no_park_depth())violation=1;
    int64_t t=pcc_platform_monotonic_us();
    while(pcc_platform_monotonic_us()-t<50000){}
    callback_us+=pcc_platform_monotonic_us()-t;
}
static int traverse(PyObject *self,visitproc visit,void *arg){
    Probe *p=(Probe *)self;
    if(mode==0||mode==3)return p->child?visit(p->child,arg):0;
    Py_VISIT(p->child);return 0;
}
static int clear(PyObject *self){
    callback_wait();
    if(mode==3)return 0;  /* successful but nonbreaking clear */
    Probe *p=(Probe *)self;Py_CLEAR(p->child);return 0;
}
static void finalize(PyObject *self){(void)self;callback_wait();}
static void dealloc(PyObject *self){
    Probe *p=(Probe *)self;Py_XDECREF(p->child);p->child=0;
    PyObject_GC_Del(self);
}
static PyTypeObject ClearType={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.ClearTiming",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,};
static PyTypeObject FinalizeType={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.FinalizeTiming",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_finalize=finalize,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,};
static PyTypeObject QuietType={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.QuietTiming",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,};
int main(void){
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&ClearType)||PyType_Ready(&FinalizeType)||PyType_Ready(&QuietType))return 1;
    for(mode=0;mode<4;mode++){
        callback_us=callbacks=violation=0;
        Probe *o=(Probe *)PyType_GenericAlloc(mode==1?&FinalizeType:mode==2?&QuietType:&ClearType,0);
        if(!o)return 2;
        if(!py_gc_is_tracked((PyObject *)o))PyObject_GC_Track(o);
        pcc_gc_store_ptr((PyObject *)o,&o->child,(PyObject *)o);Py_DECREF((PyObject *)o);
        int64_t count=pcc_gc_telemetry(119),sum=pcc_gc_telemetry(120),start=pcc_platform_monotonic_us();
        int64_t n=py_gc_collect(),elapsed=pcc_platform_monotonic_us()-start;
        int64_t samples=pcc_gc_telemetry(119)-count, stopped=pcc_gc_telemetry(120)-sum;
        printf("%d %lld %d %lld %lld %lld %lld %d\n",mode,(long long)n,callbacks,
               (long long)callback_us,(long long)elapsed,(long long)samples,(long long)stopped,violation);
        if(n!=(mode==3?0:1)||violation||samples!=(mode==2?1:2)||callbacks!=(mode==2?0:1))return 3;
        if(mode!=2&&callback_us<50000)return 4;
        // Even on a slow machine, the measured stopped intervals must fit
        // outside the *actual measured* unlocked callback. Clamp adds at
        // most one microsecond per sample. No absolute-duration gate.
        if(stopped>elapsed-callback_us+samples||stopped<samples)return 5;
        if(mode==3){
            Py_INCREF((PyObject *)o);
            pcc_gc_store_ptr((PyObject *)o,&o->child,NULL);Py_DECREF((PyObject *)o);
        }
    }
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_native_collection_stw_interval_ledger(tmp_path,pcc_runtime_archive):
    output=run_witness(tmp_path,"collection-stw-intervals",SOURCE,pcc_runtime_archive)
    rows=[tuple(map(int,line.split())) for line in output.splitlines()]
    assert len(rows)==4
    for mode,n,callbacks,callback_us,elapsed,samples,stopped,violation in rows:
        assert n==(0 if mode==3 else 1) and violation==0
        assert samples==(1 if mode==2 else 2)
        assert callbacks==(0 if mode==2 else 1)
        assert samples<=stopped<=elapsed-callback_us+samples
