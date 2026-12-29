/* Diagnostic: valid tp_traverse direct-value versus Py_VISIT slot traversal.
 * The raw-value path must eventually collect the same self-cycle.
 * On failure clean up the intentionally retained cycle and exit 1.
 * Not an acceptance test that treats retaining a cycle as success.
 */
#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_gc_granule_is_object_start(void *);
typedef struct { PyObject_HEAD PyObject *child; } Probe;
static int direct,retired;
static int traverse(PyObject *self,visitproc visit,void *arg) {
    Probe *p=(Probe *)self;
    if(direct) return p->child ? visit(p->child,arg):0;
    Py_VISIT(p->child);
    return 0;
}
static int clear(PyObject *self) { Probe *p=(Probe *)self; Py_CLEAR(p->child); return 0; }
static void dealloc(PyObject *self) {
    Probe *p=(Probe *)self;
    retired++;
    Py_XDECREF(p->child);p->child=0;
}
static PyTypeObject Type={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.VisitContract",
    .tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,
};
int main(void) {
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&Type)!=0)return 2;
    int mismatch=0;
    for(direct=0;direct<2;direct++){
        Probe *o=(Probe *)PyType_GenericAlloc(&Type,0);
        if(!o)return 3;
        if(!py_gc_is_tracked((PyObject *)o))PyObject_GC_Track(o);
        pcc_gc_store_ptr((PyObject *)o,&o->child,(PyObject *)o);
        Py_DECREF((PyObject *)o);
        int before=retired;
        int64_t count=py_gc_collect();
        int live=pcc_gc_granule_is_object_start(o)==1;
        printf("direct=%d collected=%lld retired=%d live=%d\n",direct,(long long)count,retired-before,live);
        if(!direct){if(count!=1||live)return 4;}
        else if(live){
            mismatch=1;
            Py_INCREF((PyObject *)o);
            pcc_gc_store_ptr((PyObject *)o,&o->child,NULL);
            Py_DECREF((PyObject *)o);
            if(pcc_gc_granule_is_object_start(o)==1)return 5;
        } else if(count!=1 || retired-before!=1) mismatch=1;
    }
    return mismatch;
}
