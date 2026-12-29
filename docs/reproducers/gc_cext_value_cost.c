#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_platform_monotonic_us(void);
typedef struct {PyObject_HEAD PyObject *child;} Probe;
static int direct,clears,retired;
static int traverse(PyObject *self,visitproc visit,void *arg){
    Probe *p=(Probe *)self;
    if(direct) return p->child?visit(p->child,arg):0;
    Py_VISIT(p->child);return 0;
}
static int clear(PyObject *self){
    Probe *p=(Probe *)self;clears++;Py_CLEAR(p->child);return 0;
}
static void dealloc(PyObject *self){
    Probe *p=(Probe *)self;retired++;Py_XDECREF(p->child);p->child=0;
}
static PyTypeObject Type={
    PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.DirectClearCost",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,
};
int main(void){
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&Type)!=0)return 1;
    for(int n=16;n<=512;n*=2){
      for(int rep=0;rep<5;rep++){
        for(int order=0;order<2;order++){
          direct=(rep+order)%2;clears=retired=0;
          for(int i=0;i<n;i++){
            Probe *o=(Probe *)PyType_GenericAlloc(&Type,0);
            if(!o)return 2;
            if(!py_gc_is_tracked((PyObject *)o))PyObject_GC_Track(o);
            pcc_gc_store_ptr((PyObject *)o,&o->child,(PyObject *)o);
            Py_DECREF((PyObject *)o);
          }
          int64_t start=pcc_platform_monotonic_us();
          int64_t got=py_gc_collect();
          int64_t elapsed=pcc_platform_monotonic_us()-start;
          if(got!=n||retired!=n||clears!=(direct?n:0))return 3;
          printf("%d,%d,%d,%lld,%lld,%d\n",n,rep,direct,(long long)elapsed,(long long)got,clears);
        }
      }
    }
    return 42;
}
