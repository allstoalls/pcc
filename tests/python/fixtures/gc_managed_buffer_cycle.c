/* One actual C Py_buffer shared by two views, through a distinct forwarder. */
#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef struct { PyObject_HEAD PyObject *first,*second; char data[4]; } Export;
extern int64_t pcc_py_gc_minor_graph_lock_depth(void);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
static int releases,retired,forward_releases,forward_retired,callback_bad,rescue;
static PyObject *saved_view;
static PyObject **rescued_slot;
static int acquire(PyObject *obj,Py_buffer *v,int flags) {
    return PyBuffer_FillInfo(v,obj,((Export*)obj)->data,4,1,flags);
}
static void release(PyObject *obj,Py_buffer *v) {
    ++releases;
    if(v->obj!=obj||pcc_thread_owns_stopped_world()||pcc_gc_tracked_table_owned_by_current()
       ||pcc_py_gc_minor_graph_lock_depth()||py_gc_collect()!=0)callback_bad=1;
    if(rescue==1) {
        Py_buffer denied;
        if(PyObject_GetBuffer(saved_view,&denied,PyBUF_SIMPLE)!=-1||
           !PyErr_ExceptionMatches(PyExc_ValueError))callback_bad=2;
        PyErr_Clear();
        if(PyMemoryView_GET_BASE(saved_view)!=NULL)callback_bad=3;
        if(PyMemoryView_GET_BUFFER(saved_view)!=NULL||
           !PyErr_ExceptionMatches(PyExc_ValueError))callback_bad=4;
        PyErr_Clear();
        pcc_gc_store_root(rescued_slot,saved_view);
    } else if(rescue==2) {
        pcc_gc_store_root(rescued_slot,obj);
    }
}
static int traverse(PyObject *obj,visitproc visit,void *arg) {
    Export *e=(Export*)obj;
    if(e->first){int status=visit(e->first,arg);if(status)return status;}
    if(e->second)return visit(e->second,arg);
    return 0;
}
static int clear(PyObject *obj) {
    Py_CLEAR(((Export*)obj)->first);Py_CLEAR(((Export*)obj)->second);return 0;
}
static void dealloc(PyObject *obj) {++retired;clear(obj);PyObject_GC_Del(obj);}
static PyBufferProcs buffer={.bf_getbuffer=acquire,.bf_releasebuffer=release};
static PyTypeObject Type={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.ExporterCycle",.tp_basicsize=sizeof(Export),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_as_buffer=&buffer,.tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew};
static int forward_acquire(PyObject *obj,Py_buffer *v,int flags) {
    return PyObject_GetBuffer(((Export*)obj)->first,v,flags);
}
static void forward_release(PyObject *obj,Py_buffer *v) {(void)obj;(void)v;++forward_releases;}
static void forward_dealloc(PyObject *obj) {++forward_retired;clear(obj);PyObject_GC_Del(obj);}
static PyBufferProcs forward_buffer={.bf_getbuffer=forward_acquire,.bf_releasebuffer=forward_release};
static PyTypeObject ForwardType={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.Forwarder",.tp_basicsize=sizeof(Export),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_as_buffer=&forward_buffer,.tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=forward_dealloc,.tp_new=PyType_GenericNew};
int main(int argc,char **argv) {
    if(argc!=3)return 1;
    int fixed=atoi(argv[1]);rescue=atoi(argv[2]);
    py_gc_init();py_gc_disable();if(PyType_Ready(&Type)||PyType_Ready(&ForwardType))return 2;
    PyObject *r[5]={0};int32_t map=5;pcc_gc_frame_enter(&map,r);rescued_slot=&r[4];
    Export *e=(Export*)PyType_GenericAlloc(&Type,0);if(!e)return 3;
    r[0]=(PyObject*)e;
    if(!py_gc_is_tracked(r[0]))PyObject_GC_Track(e);
    e->data[0]='a';e->data[1]='b';e->data[2]='c';e->data[3]='d';
    Export *f=(Export*)PyType_GenericAlloc(&ForwardType,0);if(!f)return 4;
    r[1]=(PyObject*)f;
    if(!py_gc_is_tracked(r[1]))PyObject_GC_Track(f);
    pcc_gc_store_ptr(r[1],&f->first,r[0]);
    r[2]=PyMemoryView_FromObject(r[1]);if(!r[2])return 5;
    if(PyMemoryView_GET_BASE(r[2])!=r[0])return 6;
    r[3]=PyMemoryView_FromObject(r[2]);if(!r[3])return 7;
    if(PyMemoryView_GET_BASE(r[3])!=r[0])return 8;
    pcc_gc_store_ptr(r[0],&e->first,r[2]);pcc_gc_store_ptr(r[0],&e->second,r[3]);
    saved_view=r[2];
    if(!PyMemoryView_GET_BUFFER(saved_view))return 9;
    /* A rooted second view must keep both the resource and its exporter. */
    pcc_gc_store_root(&r[0],NULL);pcc_gc_store_root(&r[1],NULL);pcc_gc_store_root(&r[2],NULL);
    if(forward_retired!=1||forward_releases||releases||retired||py_gc_collect()!=0)return 10;
    /* An external C lease must keep the bytes after the last Python root. */
    Py_buffer live;
    if(PyObject_GetBuffer(r[3],&live,PyBUF_SIMPLE)||!live.buf||live.len!=4||((char*)live.buf)[2]!='c')return 11;
    pcc_gc_store_root(&r[3],NULL);
    if(py_gc_collect()!=0||releases||retired||((char*)live.buf)[2]!='c')return 12;
    PyBuffer_Release(&live);
    int64_t collected=py_gc_collect();
    printf("collected=%lld released=%d retired=%d forward_released=%d forward_retired=%d rescued=%d callback_bad=%d\n",
        (long long)collected,releases,retired,forward_releases,forward_retired,r[4]!=NULL,callback_bad);
    if(fixed) {
        if(releases!=1||retired!=(rescue==2?0:1)||forward_releases||forward_retired!=1||callback_bad)return 13;
        if((r[4]!=NULL)!=(rescue!=0))return 14;
        if(rescue==1) {
            Py_buffer denied;
            if(PyObject_GetBuffer(r[4],&denied,PyBUF_SIMPLE)!=-1||
               !PyErr_ExceptionMatches(PyExc_ValueError))return 15;
            PyErr_Clear();pcc_gc_store_root(&r[4],NULL);
        } else if(rescue==2) {
            if(r[4]!=(PyObject*)e||((Export*)r[4])->data[1]!='b')return 18;
            pcc_gc_store_root(&r[4],NULL);
        }
        if(py_gc_collect()!=0||releases!=1||retired!=1)return 16;
    } else if(collected||releases||retired||r[4])return 17;
    pcc_gc_frame_leave(r);
    return 0;
}
