#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_platform_monotonic_us(void);
extern int64_t pcc_gc_telemetry(int64_t);
typedef struct {PyObject_HEAD PyObject *child;} Probe;
static int64_t callback_us;
static int traverse(PyObject *self,visitproc visit,void *arg){
    Probe *p=(Probe *)self;
    return p->child?visit(p->child,arg):0;
}
static int clear(PyObject *self){
    if(pcc_thread_owns_stopped_world()||pcc_thread_no_park_depth())return -1;
    int64_t t=pcc_platform_monotonic_us();
    while(pcc_platform_monotonic_us()-t<50000){}
    callback_us=pcc_platform_monotonic_us()-t;
    Probe *p=(Probe *)self;Py_CLEAR(p->child);return 0;
}
static void dealloc(PyObject *self){Probe *p=(Probe *)self;Py_XDECREF(p->child);p->child=0;}
static PyTypeObject Type={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.Timing",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,};
int main(void){
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&Type)!=0)return 1;
    Probe *o=(Probe *)PyType_GenericAlloc(&Type,0);
    if(!o)return 2;
    if(!py_gc_is_tracked((PyObject *)o))PyObject_GC_Track(o);
    pcc_gc_store_ptr((PyObject *)o,&o->child,(PyObject *)o);Py_DECREF((PyObject *)o);
    int64_t count=pcc_gc_telemetry(119),sum=pcc_gc_telemetry(120),start=pcc_platform_monotonic_us();
    int64_t n=py_gc_collect(),elapsed=pcc_platform_monotonic_us()-start;
    printf("collected=%lld unlocked_callback_us=%lld elapsed_us=%lld stw_count=%lld stw_sum_us=%lld stw_max_us=%lld\n",(long long)n,(long long)callback_us,(long long)elapsed,(long long)(pcc_gc_telemetry(119)-count),(long long)(pcc_gc_telemetry(120)-sum),(long long)pcc_gc_telemetry(121));
    if(n!=1||callback_us<50000)return 3;
    return 42;
}
