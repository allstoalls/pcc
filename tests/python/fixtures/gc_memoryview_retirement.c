/* Real views owning a cycle and the bytearray subclass's resize exclusion. */
#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern PyObject *py_memoryview_over_memory(PyObject *,const void *,int64_t,int64_t);
extern PyObject *py_memoryview_new(PyObject *);
extern PyObject *py_bytearray_payload(PyObject *);
extern int64_t py_memoryview_release(PyObject *);
extern void *pcc_gc_full_state;
extern void *pcc_gc_backend0_full_find(PyObject *,int64_t);
extern int64_t pcc_gc_backend0_full_scan(void *,void *,int64_t,int64_t,int64_t);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
static int64_t exports(PyObject *o) { return *(int64_t *)((char *)o+40); }
int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled())return 1;
    int fixed=atoi(argv[1]);
    py_gc_init();py_gc_disable();py_gc_set_threshold(1000000,1000000,1000000);
    PyObject *r[8]={0};int32_t map=8;pcc_gc_frame_enter(&map,r);
    r[0]=py_list_new(0);r[1]=py_bytes_new("abc",3);
    if(!r[0]||!r[1])return 2;
    py_list_append(r[0],r[1]);
    r[2]=py_memoryview_over_memory(r[0],py_bytes_data_ptr(r[1]),3,1);
    if(!r[2])return 3;
    py_list_append(r[0],r[2]);
    PyObject *view=r[2];
    int tracked=py_gc_is_tracked(view);
    Py_buffer buf;
    if(PyObject_GetBuffer(view,&buf,PyBUF_SIMPLE)||buf.len!=3)return 4;
    for(int i=0;i<3;++i)pcc_gc_store_root(&r[i],NULL);
    if(pcc_gc_collect(0)!=0||!pcc_gc_pointer_is_managed(view)||!buf.buf||((char*)buf.buf)[1]!='b')return 5;
    PyBuffer_Release(&buf);
    int64_t dead=pcc_gc_collect(0);
    printf("view tracked=%d collected=%lld managed=%lld\n",tracked,(long long)dead,(long long)pcc_gc_pointer_is_managed(view));
    if(tracked!=fixed||dead!=(fixed?2:0)||pcc_gc_pointer_is_managed(view)!=!fixed)return 6;
    if(!fixed) {py_gc_track(view);if(pcc_gc_collect(0)!=2)return 7;}
    /* Keep actual subclass payload independently rooted to observe the
       resize exclusion after the subclass/view cycle is reclaimed. */
    PyClassObject *bases[1]={(PyClassObject *)py_builtin_type_for_tag(18)};
    const char *fields[1]={"cycle"};
    r[3]=(PyObject*)py_class_new("ViewOwner",bases,1,fields,1);
    if(!r[3])return 8;
    r[4]=py_tuple_new(1);r[5]=py_bytes_new("xyz",3);
    py_tuple_set_item(r[4],0,r[5]);
    r[6]=py_obj_call(r[3],r[4],NULL);
    if(!r[6])return 9;
    r[7]=py_bytearray_payload(r[6]);if(!r[7])return 10;py_incref(r[7]);
    view=py_memoryview_new(r[6]);if(!view)return 11;
    r[0]=view;
    if(exports(r[7])!=1||py_obj_setattr(r[6],"cycle",view)!=0)return 12;
    tracked=py_gc_is_tracked(view);
    if(!fixed)py_gc_track(view);
    pcc_gc_store_root(&r[0],NULL);pcc_gc_store_root(&r[6],NULL);
    dead=pcc_gc_collect(0);
    printf("subclass tracked=%d collected=%lld exports=%lld\n",tracked,(long long)dead,(long long)exports(r[7]));
    if(tracked!=fixed||dead!=2||exports(r[7])!=(fixed?0:1)||pcc_gc_collect(0)!=0)return 13;
    if(fixed) {
        PyObject *v=py_bytearray_append(r[7],py_int_from_i64(33));
        if(!v||py_bytes_len(r[7])!=4)return 14;py_decref(v);
    }
    if(fixed) {
        r[0]=py_list_new(0);
        r[1]=py_memoryview_new(r[7]);
        if(!r[0]||!r[1])return 15;
        for(int i=0;i<4096;++i){PyObject *x=py_list_new(0);if(!x)return 16;py_list_append(r[0],x);py_decref(x);}
        if(exports(r[7])!=1||pcc_gc_collect(0)!=0)return 17;
        pcc_gc_backend0_full_set_concurrent(0);pcc_gc_backend0_full_set_slice_us(0);py_gc_enable();
        if(!pcc_gc_backend0_full_begin())return 18;
        for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3)==1;++i)pcc_gc_backend0_full_step();
        if(pcc_gc_backend0_full_counter(3)!=2)return 19;
        pcc_py_gc_minor_graph_lock();
        void *node=pcc_gc_backend0_full_find(r[1],1);
        int64_t route=node?pcc_gc_backend0_full_scan(pcc_gc_full_state,node,0,0,1):-99;
        pcc_py_gc_minor_graph_unlock();
        if(route!=-1||pcc_gc_collect(0)!=0)return 20;
        pcc_gc_backend0_full_set_concurrent(1);pcc_gc_backend0_full_set_slice_us(0);
        if(!pcc_gc_backend0_full_begin())return 21;
        for(int i=0;i<1000000&&!pcc_gc_backend0_full_counter(4);++i)pcc_thread_safepoint();
        if(!pcc_gc_backend0_full_counter(4))return 22;
        if(py_memoryview_release(r[1])!=0||exports(r[7])!=0)return 23;
        for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3);++i){pcc_gc_backend0_full_step();pcc_thread_safepoint();}
        if(pcc_gc_backend0_full_counter(3)||pcc_gc_collect(0)!=0||py_err_occurred())return 24;
        puts("concurrent view release and scan passed");
    }
    pcc_gc_frame_leave(r);
    return 0;
}
