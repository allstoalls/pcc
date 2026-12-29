/* A legal C exporter with non-contiguous shape/strides and shared clones. */
#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef struct {PyObject_HEAD char data[6];} Export;
static Py_ssize_t shape=3, stride=2;
static int releases,retired;
static int acquire(PyObject *obj,Py_buffer *v,int flags){
    if(PyBuffer_FillInfo(v,obj,((Export*)obj)->data,3,1,flags)!=0)return -1;
    v->ndim=1;v->itemsize=1;v->format="B";v->shape=&shape;v->strides=&stride;
    return 0;
}
static void release(PyObject *obj,Py_buffer *v){if(v->obj==obj)++releases;}
static void dealloc(PyObject *obj){(void)obj;++retired;}
static PyBufferProcs buffer={.bf_getbuffer=acquire,.bf_releasebuffer=release};
static PyTypeObject Type={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.StridedExport",.tp_basicsize=sizeof(Export),
    .tp_flags=Py_TPFLAGS_DEFAULT|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_as_buffer=&buffer,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew};
extern PyObject *py_memoryview_new(PyObject *);
extern PyObject *py_memoryview_tobytes(PyObject *);
extern int64_t py_memoryview_release(PyObject *);
int main(int argc,char **argv) {
    if(argc!=2)return 1;
    int fixed=atoi(argv[1]);
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&Type))return 2;
    Export *e=(Export*)PyType_GenericAlloc(&Type,0);if(!e)return 3;
    for(int i=0;i<6;++i)e->data[i]='a'+i;
    PyObject *v=PyMemoryView_FromObject((PyObject*)e);
    if(!v||py_gc_is_tracked(v)!=fixed||PyMemoryView_GET_BASE(v)!=(PyObject*)e)return 4;
    Py_buffer *cached=PyMemoryView_GET_BUFFER(v);
    if(!cached||cached->len!=3||cached->shape[0]!=3||cached->strides[0]!=2)return 5;
    PyObject *clone=py_memoryview_new(v);if(!clone||py_gc_is_tracked(clone)!=fixed)return 6;
    Py_DECREF((PyObject*)e);
    if(py_memoryview_release(v)!=0||releases||retired)return 7;
    Py_DECREF(v);
    PyObject *bytes=py_memoryview_tobytes(clone);if(!bytes||py_bytes_len(bytes)!=3)return 8;
    const char *d=py_bytes_data_ptr(bytes);if(d[0]!='a'||d[1]!='c'||d[2]!='e')return 9;
    Py_DECREF(bytes);
    if(py_memoryview_release(clone)!=0||releases!=1||retired!=1)return 10;
    Py_DECREF(clone);
    if(pcc_gc_collect(0)!=0)return 11;
    printf("strided tracked=%d release=%d retired=%d\n",fixed,releases,retired);
    return 0;
}
