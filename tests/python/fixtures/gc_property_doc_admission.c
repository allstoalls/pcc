/* The real tracked property doc slot uses synchronized concurrent scanning. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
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
extern void pcc_gc_young_request_set(int64_t);
extern PyObject *py_property_new_doc(PyObject *,PyObject *,PyObject *,PyObject *);
extern void py_property_set_doc(PyObject *,PyObject *);
extern PyObject *py_property_doc(PyObject *);
static PyObject *dummy(PyObject *captures,PyObject *args) {(void)captures;(void)args;return py_None;}
int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled()) return 1;
    int fixed=atoi(argv[1]);
    py_gc_init();py_gc_disable();py_gc_set_threshold(1000000,1000000,1000000);
    PyObject *r[6]={0};int32_t map=6;pcc_gc_frame_enter(&map,r);
    r[0]=py_list_new(0);r[1]=py_list_new(0);r[2]=py_func_new((void *)dummy,NULL);
    if(!r[0]||!r[1]||!r[2]||py_obj_setattr(r[2],"__doc__",r[0])!=0)return 2;
    r[3]=py_property_new_doc(r[2],NULL,NULL,NULL);
    if(!r[3]||!py_gc_is_tracked(r[3]))return 3;
    PyObject *doc=py_property_doc(r[3]);if(doc!=r[0])return 4;py_decref(doc);
    if(py_gc_collect()!=0)return 5;
    pcc_gc_backend0_full_set_concurrent(0);pcc_gc_backend0_full_set_slice_us(0);py_gc_enable();
    if(!pcc_gc_backend0_full_begin())return 6;
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3)==1;++i)pcc_gc_backend0_full_step();
    if(pcc_gc_backend0_full_counter(3)!=2)return 7;
    pcc_py_gc_minor_graph_lock();
    void *node=pcc_gc_backend0_full_find(r[3],1);
    if(!node)return 8;
    int64_t route=pcc_gc_backend0_full_scan(pcc_gc_full_state,node,0,0,1);
    pcc_py_gc_minor_graph_unlock();
    printf("property concurrent admission=%lld\n",(long long)route);
    if(route!=(fixed?-1:-2))return 9;
    if(py_gc_collect()!=0)return 10;
    if(!fixed)return 0;
    /* Give the worker real work and change the doc while it is active. */
    r[4]=py_list_new(0);r[5]=py_list_new(0);
    if(!r[4]||!r[5])return 11;
    for(int i=0;i<4096;++i){PyObject *x=py_list_new(0);if(!x)return 12;py_list_append(r[4],x);py_decref(x);}
    py_list_append(r[5],r[5]);
    if(py_gc_collect()!=0)return 13;
    pcc_gc_backend0_full_set_concurrent(1);pcc_gc_backend0_full_set_slice_us(0);
    int64_t cycles=pcc_gc_backend0_full_counter(0);
    if(!pcc_gc_backend0_full_begin())return 14;
    for(int i=0;i<1000000&&!pcc_gc_backend0_full_counter(4);++i)pcc_thread_safepoint();
    if(!pcc_gc_backend0_full_counter(4))return 15;
    py_property_set_doc(r[3],r[1]);pcc_gc_store_root(&r[5],NULL);
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3);++i){
        PyObject *value=(i&1)?r[0]:r[1];py_property_set_doc(r[3],value);
        doc=py_property_doc(r[3]);if(doc!=value)return 16;py_decref(doc);
        pcc_gc_backend0_full_step();pcc_thread_safepoint();
    }
    if(pcc_gc_backend0_full_counter(3)||pcc_gc_backend0_full_counter(0)!=cycles+1)return 17;
    py_property_set_doc(r[3],r[1]);doc=py_property_doc(r[3]);if(doc!=r[1])return 18;py_decref(doc);
    pcc_gc_young_request_set(1);int64_t young=pcc_gc_collect(0),again=pcc_gc_collect(0);pcc_gc_young_request_set(0);
    int64_t full=py_gc_collect(),full2=py_gc_collect();
    if(young+full!=1||again||full2||py_err_occurred())return 19;
    /* Actual property -> doc list -> property forms an isolated cycle. */
    py_list_append(r[1],r[3]);pcc_gc_store_root(&r[3],NULL);pcc_gc_store_root(&r[1],NULL);
    int64_t dead=py_gc_collect();if(dead!=2||py_gc_collect()!=0)return 20;
    printf("worker doc preserved; young/full=%lld+%lld; property cycle=%lld\n",(long long)young,(long long)full,(long long)dead);
    pcc_gc_frame_leave(r);return 0;
}
