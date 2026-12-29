#include "Python.h"
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
extern int64_t pcc_platform_monotonic_us(void);
extern int64_t pcc_gc_granule_is_object_start(void *);
typedef struct {PyObject_HEAD PyObject *child;} Probe;
static int clears;
static int traverse(PyObject *self,visitproc visit,void *arg){Probe *p=(Probe *)self;return p->child?visit(p->child,arg):0;}
static int clear(PyObject *self){Probe *p=(Probe *)self;clears++;Py_CLEAR(p->child);return 0;}
static void dealloc(PyObject *self){Probe *p=(Probe *)self;Py_XDECREF(p->child);p->child=0;}
static PyTypeObject Type={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.RootedValue",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,};
int main(int argc,char **argv){
    if(argc!=2)return 1;
    int n=atoi(argv[1]);if(n<1)return 2;
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&Type))return 3;
    Probe *root=(Probe *)PyType_GenericAlloc(&Type,0);
    if(!root)return 4;
    if(!py_gc_is_tracked((PyObject *)root))PyObject_GC_Track(root);
    pcc_gc_store_ptr((PyObject *)root,&root->child,(PyObject *)root);
    // Keep this genuine external counted owner alive: its direct callback
    // can be recognized during discovery but must never be cleared.
    for(int i=0;i<n;i++){
        PyObject *o=py_list_new(0);py_list_append(o,o);Py_DECREF(o);
    }
    int64_t start=pcc_platform_monotonic_us(),got=py_gc_collect(),elapsed=pcc_platform_monotonic_us()-start;
    if(got!=n||clears||root->child!=(PyObject *)root||pcc_gc_granule_is_object_start(root)!=1)return 5;
    printf("%d,%lld,%lld,%d\n",n,(long long)elapsed,(long long)got,clears);
    pcc_gc_store_ptr((PyObject *)root,&root->child,NULL);Py_DECREF((PyObject *)root);
    return 42;
}
