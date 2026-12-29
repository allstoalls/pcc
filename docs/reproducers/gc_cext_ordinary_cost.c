#include "Python.h"
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_platform_monotonic_us(void);
typedef struct {PyObject_HEAD PyObject *child;} Probe;
static int retired;
static int traverse(PyObject *self,visitproc visit,void *arg){Probe *p=(Probe *)self;Py_VISIT(p->child);return 0;}
static void dealloc(PyObject *self){Probe *p=(Probe *)self;retired++;Py_XDECREF(p->child);p->child=0;}
static PyTypeObject Type={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.SlotCost",.tp_basicsize=sizeof(Probe),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew,};
int main(int argc,char **argv){
    py_gc_init();py_gc_disable();
    int ext=argc>1;
    if(ext&&PyType_Ready(&Type)!=0)return 1;
    int n=8192;
    for(int rep=0;rep<9;rep++){
        retired=0;
        for(int i=0;i<n;i++){
            if(!ext){
                PyObject *o=py_list_new(0);py_list_append(o,o);Py_DECREF(o);
            }else{
                Probe *o=(Probe *)PyType_GenericAlloc(&Type,0);
                if(!o)return 2;
                if(!py_gc_is_tracked((PyObject *)o))PyObject_GC_Track(o);
                pcc_gc_store_ptr((PyObject *)o,&o->child,(PyObject *)o);Py_DECREF((PyObject *)o);
            }
        }
        int64_t start=pcc_platform_monotonic_us(),got=py_gc_collect(),elapsed=pcc_platform_monotonic_us()-start;
        if(got!=n||(ext&&retired!=n))return 3;
        if(rep>=2)printf("%lld\n",(long long)elapsed);
    }
    return 42;
}
