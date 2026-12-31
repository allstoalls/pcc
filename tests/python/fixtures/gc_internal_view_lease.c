#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern PyObject *py_memoryview_over_memory(PyObject *,const void *,int64_t,int64_t);
extern int64_t py_memoryview_release(PyObject *);
extern PyObject *py_memoryview_new(PyObject *);
extern PyObject *py_bytearray_payload(PyObject *);
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
typedef struct { PyObject_HEAD PyObject *target; } Forward;
static int forward_releases,forward_retired;
static int callback_opened,callback_bad,callback_retired;
static Py_buffer callback_lease;
static PyObject *callback_view_ref,*callback_target_ref;
extern int64_t pcc_gc_tracked_table_owned_by_current(void);
extern int64_t pcc_py_gc_minor_graph_lock_depth(void);
typedef struct { PyObject_HEAD PyObject *self,*target; } CallbackOwner;
static int callback_traverse(PyObject *o,visitproc visit,void *arg) {
    CallbackOwner *x=(CallbackOwner*)o;
    if(x->self){int result=visit(x->self,arg);if(result)return result;}
    return x->target?visit(x->target,arg):0;
}
static int callback_clear(PyObject *o) {
    CallbackOwner *x=(CallbackOwner*)o;
    if(x->target&&!callback_opened) {
        if(pcc_thread_owns_stopped_world()||pcc_gc_tracked_table_owned_by_current()
           ||pcc_py_gc_minor_graph_lock_depth())callback_bad=1;
        if(PyObject_GetBuffer(x->target,&callback_lease,PyBUF_SIMPLE))callback_bad=2;
        else callback_opened=1;
    }
    Py_CLEAR(x->self);Py_CLEAR(x->target);return 0;
}
static void callback_dealloc(PyObject *o) {++callback_retired;callback_clear(o);PyObject_GC_Del(o);}
static PyTypeObject CallbackType={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.LeaseCallback",.tp_basicsize=sizeof(CallbackOwner),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=callback_traverse,.tp_clear=callback_clear,.tp_dealloc=callback_dealloc,.tp_new=PyType_GenericNew};
static int acquire(PyObject *o,Py_buffer *v,int flags) {
    return PyObject_GetBuffer(((Forward*)o)->target,v,flags);
}
static void release(PyObject *o,Py_buffer *v) {(void)o;(void)v;++forward_releases;}
static int traverse(PyObject *o,visitproc visit,void *arg) {
    PyObject *x=((Forward*)o)->target;return x?visit(x,arg):0;
}
static int clear(PyObject *o) {Py_CLEAR(((Forward*)o)->target);return 0;}
static void dealloc(PyObject *o) {++forward_retired;clear(o);PyObject_GC_Del(o);}
static PyBufferProcs slots={.bf_getbuffer=acquire,.bf_releasebuffer=release};
static PyTypeObject Type={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_probe.ViewForward",.tp_basicsize=sizeof(Forward),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_as_buffer=&slots,.tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dealloc,.tp_new=PyType_GenericNew};

static PyObject *forward(PyObject **temporary,PyObject *owner) {
    Forward *f=(Forward*)PyType_GenericAlloc(&Type,0);
    if(!f)return NULL;
    *temporary=(PyObject*)f;
    if(!py_gc_is_tracked(*temporary))PyObject_GC_Track(f);
    pcc_gc_store_ptr(*temporary,&f->target,owner);
    return PyMemoryView_FromObject(*temporary);
}
static int64_t exports(PyObject *v) {return *(int64_t*)((char*)v+72);}
static int weak_points(PyObject *weak,PyObject *target) {
    PyObject *actual=py_weakref_call(weak);
    if(!actual)return 0;
    int same=actual==target;
    py_decref(actual);
    return same;
}
static PyObject *weak_acquire(PyObject *captures,PyObject *args) {
    (void)captures;
    if(pcc_thread_owns_stopped_world()||pcc_gc_tracked_table_owned_by_current()
       ||pcc_py_gc_minor_graph_lock_depth())callback_bad=3;
    PyObject *wr=py_tuple_get(args,0);
    if(wr!=callback_target_ref||!weak_points(wr,py_None))callback_bad=4;
    if(wr)py_decref(wr);
    PyObject *target=py_weakref_call(callback_view_ref);
    if(!target||target==py_None||PyObject_GetBuffer(target,&callback_lease,PyBUF_SIMPLE))
        callback_bad=5;
    else callback_opened=1;
    if(target)py_decref(target);
    return py_None;
}

/* Inspect only currently linked, known records under a stable stopped view.
   The expected row identity must match before dereferencing its manager. */
typedef struct LeaseRow {
    int64_t shape,stride;
    PyObject *leaf,*owner;
    struct LeaseRow *next;
    uintptr_t manager;
} LeaseRow;
extern LeaseRow *pcc_capi_buffer_lease_head;
typedef struct ExpectedLease {
    LeaseRow *row;
    PyObject *owner,*manager;
} ExpectedLease;
static int check_roster(ExpectedLease *rows,int n,PyObject **views,int nv) {
    int seen[8]={0},ok=1,visited=0;
    if(n>8||pcc_stop_the_world()!=0)return 0;
    for(LeaseRow *row=pcc_capi_buffer_lease_head;row;row=row->next) {
        int j=0;
        while(j<n&&rows[j].row!=row)++j;
        if(j==n||seen[j]++||++visited>n){ok=0;break;}
        if(row->owner!=rows[j].owner||row->manager!=(uintptr_t)rows[j].manager){ok=0;break;}
        if(rows[j].manager) {
            PyObject *base=rows[j].manager;
            Py_buffer *record=*(Py_buffer**)((char*)base+24);
            if(*(LeaseRow**)((char*)base+32)!=row||
               *(PyObject**)((char*)base+16)!=row->owner||
               !record||record->obj!=row->owner||record->internal!=row){ok=0;break;}
        }
    }
    if(visited!=n)ok=0;
    for(int i=0;i<n;++i)if(seen[i]!=1)ok=0;
    for(int i=0;i<nv;++i) {
        int expected=0;
        for(int j=0;j<n;++j)if(rows[j].owner==views[i])++expected;
        if(exports(views[i])!=expected)ok=0;
    }
    if(pcc_resume_world()!=0)return 0;
    return ok;
}
int main(int argc,char **argv) {
    if(argc!=3)return 1;int fixed=atoi(argv[1]),callback=atoi(argv[2]);
    py_gc_init();py_gc_disable();if(PyType_Ready(&Type)||PyType_Ready(&CallbackType))return 2;
    PyObject *r[7]={0};int32_t map=7;pcc_gc_frame_enter(&map,r);
    r[0]=py_list_new(0);r[1]=py_bytes_new("abc",3);
    if(!r[0]||!r[1])return 3;
    py_list_append(r[0],r[1]);
    r[2]=py_memoryview_over_memory(r[0],py_bytes_data_ptr(r[1]),3,1);
    if(!r[2])return 4;
    r[3]=forward(&r[6],r[2]);if(!r[3])return 5;
    pcc_gc_store_root(&r[6],NULL);
    r[4]=forward(&r[6],r[3]);if(!r[4])return 6;
    pcc_gc_store_root(&r[6],NULL);
    r[5]=forward(&r[6],r[2]);if(!r[5])return 7;
    pcc_gc_store_root(&r[6],NULL);
    PyObject *list=r[0],*a=r[2],*b=r[3],*c=r[4],*d=r[5];
    PyObject *weak[4]={0};int32_t weak_map=4;pcc_gc_frame_enter(&weak_map,weak);
    weak[0]=py_weakref_new(a,NULL);
    weak[1]=py_weakref_new(c,NULL);
    weak[2]=py_weakref_new(d,NULL);
    if(!weak[0]||!weak[1]||!weak[2])return 29;
    PyObject *ma=*(PyObject**)((char*)b+16),*mb=*(PyObject**)((char*)c+16),*mc=*(PyObject**)((char*)d+16);
    if(PyMemoryView_GET_BASE(b)!=a||PyMemoryView_GET_BASE(c)!=b||PyMemoryView_GET_BASE(d)!=a)return 8;
    if(exports(a)!=2||exports(b)!=1||exports(c)!=0||exports(d)!=0)return 9;

    ExpectedLease rows[5]={
        {*(LeaseRow**)((char*)ma+32),a,ma},
        {*(LeaseRow**)((char*)mb+32),b,mb},
        {*(LeaseRow**)((char*)mc+32),a,mc},
        {NULL,NULL,NULL},{NULL,NULL,NULL}};
    PyObject *views[4]={a,b,c,d};
    if(!check_roster(rows,3,views,4))return 21;
    if(py_memoryview_release(a)!=-1||!PyErr_ExceptionMatches(PyExc_BufferError))return 10;
    PyErr_Clear();
    py_list_append(list,b);py_list_append(list,c);py_list_append(list,d);
    Py_buffer ext_a,ext_c;
    if(PyObject_GetBuffer(a,&ext_a,PyBUF_SIMPLE)||PyObject_GetBuffer(c,&ext_c,PyBUF_SIMPLE))return 11;
    if(!ext_a.buf||!ext_c.buf||exports(a)!=3||exports(c)!=1)return 12;

    rows[3]=(ExpectedLease){ext_a.internal,a,NULL};
    rows[4]=(ExpectedLease){ext_c.internal,c,NULL};
    if(!check_roster(rows,5,views,4))return 22;
    for(int i=0;i<7;++i)pcc_gc_store_root(&r[i],NULL);
    if(forward_retired!=3||forward_releases||py_gc_collect()!=0||((char*)ext_a.buf)[1]!='b'||((char*)ext_c.buf)[2]!='c')return 13;
    if(!check_roster(rows,5,views,4))return 23;
    if(!weak_points(weak[0],a)||!weak_points(weak[1],c)||!weak_points(weak[2],d))return 30;
    PyBuffer_Release(&ext_c);
    if(py_gc_collect()!=0||((char*)ext_a.buf)[1]!='b'||exports(c)!=0||exports(a)!=3)return 14;
    if(!check_roster(rows,4,views,4))return 24;
    PyBuffer_Release(&ext_a);
    if(!check_roster(rows,3,views,4))return 25;
    if(callback) {
        if(!pcc_gc_pointer_is_managed(a))return 17;
        CallbackOwner *x=(CallbackOwner*)PyType_GenericAlloc(&CallbackType,0);
        if(!x)return 18;
        r[6]=(PyObject*)x;if(!py_gc_is_tracked(r[6]))PyObject_GC_Track(x);
        pcc_gc_store_ptr(r[6],&x->self,r[6]);
        if(callback==1) {
            pcc_gc_store_ptr(r[6],&x->target,a);
        } else if(callback==2) {
            PyObject *captures=py_tuple_new(0);
            PyObject *fn=py_func_new((void*)weak_acquire,captures);
            py_decref(captures);
            if(!fn)return 33;
            weak[3]=py_weakref_new(r[6],fn);
            py_decref(fn);
            if(!weak[3])return 34;
            callback_view_ref=weak[0];
            callback_target_ref=weak[3];
        } else return 35;
        pcc_gc_store_root(&r[6],NULL);
        /* In the early weakref route the same collection must retain the
           callback's graph while still preparing an unrelated dead view.
           Keep only its payload and basic weakref rooted. */
        PyObject *dead[8]={0};int32_t dead_map=8;
        PyObject *dead_owner=NULL,*dead_list=NULL,*dead_view=NULL;
        if(callback==2) {
            pcc_gc_frame_enter(&dead_map,dead);
            PyClassObject *bases[1]={(PyClassObject*)py_builtin_type_for_tag(18)};
            const char *fields[1]={"cycle"};
            dead[0]=(PyObject*)py_class_new("DisjointViewOwner",bases,1,fields,1);
            dead[1]=py_tuple_new(1);dead[2]=py_bytes_new("xyz",3);
            if(!dead[0]||!dead[1]||!dead[2])return 41;
            py_tuple_set_item(dead[1],0,dead[2]);
            dead[3]=py_obj_call(dead[0],dead[1],NULL);if(!dead[3])return 42;
            dead[4]=py_bytearray_payload(dead[3]);if(!dead[4])return 43;py_incref(dead[4]);
            dead[5]=py_list_new(0);dead[6]=py_memoryview_new(dead[3]);
            if(!dead[5]||!dead[6]||*(int64_t*)((char*)dead[4]+40)!=1)return 44;
            py_list_append(dead[5],dead[6]);
            if(py_obj_setattr(dead[3],"cycle",dead[5]))return 45;
            dead[7]=py_weakref_new(dead[6],NULL);if(!dead[7])return 46;
            dead_owner=dead[3];dead_list=dead[5];dead_view=dead[6];
            pcc_gc_store_root(&dead[3],NULL);pcc_gc_store_root(&dead[5],NULL);
            pcc_gc_store_root(&dead[6],NULL);
        }
        int64_t first=py_gc_collect();
        if(first!=(callback==2?4:1)||!callback_opened||callback_bad||callback_retired!=1||
           !callback_lease.buf||((char*)callback_lease.buf)[1]!='b')return 19;
        if(!pcc_gc_pointer_is_managed(list)||!pcc_gc_pointer_is_managed(d))return 20;
        if(callback==2) {
            if(pcc_gc_pointer_is_managed(dead_owner)||pcc_gc_pointer_is_managed(dead_list)||
               pcc_gc_pointer_is_managed(dead_view)||*(int64_t*)((char*)dead[4]+40)!=0||
               !weak_points(dead[7],py_None))return 47;
            PyObject *grown=py_bytearray_append(dead[4],py_int_from_i64(33));
            if(!grown||py_bytes_len(dead[4])!=4)return 48;
            py_decref(grown);
            for(int i=0;i<8;i++)pcc_gc_store_root(&dead[i],NULL);
            pcc_gc_frame_leave(dead);
            puts("early rescue and disjoint dead view prepared");
        }
        rows[3]=(ExpectedLease){callback_lease.internal,a,NULL};
        if(!check_roster(rows,4,views,4))return 26;
        /* A weak callback runs before the silent late-ref cut, so a
           newly retained graph keeps its basic weakrefs. The tp_clear
           resource callback, by contrast, runs after that cut. It may
           rescue storage but does not reopen already-cleared weak refs. */
        if(callback==2) {
            if(!weak_points(weak[0],a)||!weak_points(weak[1],c)||!weak_points(weak[2],d))return 31;
        } else {
            if(!weak_points(weak[0],py_None)||!weak_points(weak[1],py_None)||!weak_points(weak[2],py_None))return 36;
        }
        PyBuffer_Release(&callback_lease);
        if(!check_roster(rows,3,views,4))return 27;
    }
    int64_t n=py_gc_collect();
    int live=pcc_gc_pointer_is_managed(list)+pcc_gc_pointer_is_managed(a)+
        pcc_gc_pointer_is_managed(b)+pcc_gc_pointer_is_managed(c)+
        pcc_gc_pointer_is_managed(d)+pcc_gc_pointer_is_managed(ma)+
        pcc_gc_pointer_is_managed(mb)+pcc_gc_pointer_is_managed(mc);
    printf("collected=%lld live=%d forward_retired=%d forward_released=%d callback=%d\n",
           (long long)n,live,forward_retired,forward_releases,callback);
    if(fixed?(n!=8||live!=0):(n!=0||live!=8))return 15;
    if(py_gc_collect()!=0||forward_retired!=3||forward_releases)return 16;
    if(callback_opened!=(callback!=0)||callback_bad||callback_retired!=(callback!=0))return 37;
    if(!check_roster(rows,0,NULL,0))return 28;
    if(!weak_points(weak[0],py_None)||!weak_points(weak[1],py_None)||!weak_points(weak[2],py_None))return 32;
    for(int i=0;i<4;++i)pcc_gc_store_root(&weak[i],NULL);
    pcc_gc_frame_leave(weak);
    pcc_gc_frame_leave(r);
    return 0;
}
