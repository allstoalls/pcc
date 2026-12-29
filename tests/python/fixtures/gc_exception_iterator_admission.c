/* Real owned constructors, cycle membership, and mutable slot admission. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern void *pcc_gc_full_state;
extern void *pcc_gc_backend0_full_find(PyObject *,int64_t);
extern int64_t pcc_gc_backend0_full_scan(void *,void *,int64_t,int64_t,int64_t);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern void pcc_gc_young_request_set(int64_t);
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
extern PyObject *py_dict_entries_iter(PyObject *,int64_t);
extern PyObject *py_exc_alloc(PyObject *,const char *);

static PyObject *word(PyObject *o,int offset) {
    PyObject *value;
    memcpy(&value,(char *)o+offset,sizeof(value));
    return value;
}
static int pair(PyObject **slots) {
    slots[0]=py_exc_new(1,"a");
    slots[1]=py_exc_new_with_value(1,py_None);
    if(!slots[0]||!slots[1])return 0;
    py_exc_set_cause(slots[0],slots[1]);
    py_exc_set_context(slots[1],slots[0]);
    return 1;
}
int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled())return 1;
    int expected=atoi(argv[1]);
    py_gc_init();py_gc_disable();
    py_gc_set_threshold(1000000,1000000,1000000);
    PyObject *r[9]={0};int32_t map=9;
    pcc_gc_frame_enter(&map,r);
    if(!pair(r))return 2;
    int tracked0=py_gc_is_tracked(r[0]),tracked1=py_gc_is_tracked(r[1]);
    if(tracked0!=expected||tracked1!=expected)return 3;
    if(py_gc_collect()!=0)return 4;
    PyObject *a=r[0],*b=r[1];
    pcc_gc_store_root(&r[0],NULL);pcc_gc_store_root(&r[1],NULL);
    int64_t collected=py_gc_collect(),again=py_gc_collect();
    if(collected!=(expected?2:0)||again!=0)return 5;
    if(pcc_gc_pointer_is_managed(a)!=!expected||pcc_gc_pointer_is_managed(b)!=!expected)return 6;
    printf("constructed tracked=%d,%d collected=%lld repeat=%lld\n",
        tracked0,tracked1,(long long)collected,(long long)again);
    if(!expected) {
        /* Both old objects are still managed. Explicitly registering those
           real objects isolates the omitted constructor operation. */
        py_gc_track(a);py_gc_track(b);
        if(py_gc_collect()!=2||py_gc_collect()!=0||
           pcc_gc_pointer_is_managed(a)||pcc_gc_pointer_is_managed(b))return 7;
        puts("manual registration recovers both old cycle members");
    }
    if(!pair(r))return 8;
    if(!expected){py_gc_track(r[0]);py_gc_track(r[1]);}
    r[2]=py_dict_new();
    if(!r[2])return 9;
    PyObject *key=py_int_from_i64(12);
    py_dict_set(r[2],key,py_None);py_decref(key);
    r[3]=py_dict_entries_iter(r[2],4);
    r[4]=py_list_new(0);
    if(!r[3]||!r[4]||!py_gc_is_tracked(r[3])||
            word(r[3],16)!=r[2]||py_gc_collect()!=0)return 10;
    pcc_gc_backend0_full_set_concurrent(0);
    pcc_gc_backend0_full_set_slice_us(0);
    py_gc_enable();
    if(!pcc_gc_backend0_full_begin())return 11;
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3)==1;++i)
        pcc_gc_backend0_full_step();
    if(pcc_gc_backend0_full_counter(3)!=2)return 12;
    PyObject *objects[4]={r[0],r[3],r[2],r[4]};
    for(int i=0;i<4;++i) {
        pcc_py_gc_minor_graph_lock();
        void *node=pcc_gc_backend0_full_find(objects[i],1);
        if(!node)return 13;
        int64_t result=pcc_gc_backend0_full_scan(pcc_gc_full_state,node,0,0,1);
        pcc_py_gc_minor_graph_unlock();
        if((result==-2)!=(expected&&i<2))return 14+i;
        printf("family=%d stop=%d\n",i,result==-2);
    }
    if(py_gc_collect()!=0)return 18;
    if(!expected)return 0;
    /* More actual constructor routes, not only the error-reporting helper. */
    r[5]=py_exc_alloc(NULL,"alloc");
    r[6]=py_exc_new_with_class((PyObject *)py_exc_builtin_class(1),"class");
    if(!r[5]||!r[6]||!py_gc_is_tracked(r[5])||!py_gc_is_tracked(r[6]))return 19;
    py_exc_set_cause(r[5],r[6]);py_exc_set_context(r[6],r[5]);
    for(int i=0;i<4096;++i){
        PyObject *child=py_list_new(0);
        if(!child)return 20;
        py_list_append(r[4],child);py_decref(child);
    }
    if(py_gc_collect()!=0)return 21;
    pcc_gc_backend0_full_set_concurrent(1);
    pcc_gc_backend0_full_set_slice_us(0);
    int64_t cycles=pcc_gc_backend0_full_counter(0);
    if(!pcc_gc_backend0_full_begin())return 22;
    for(int i=0;i<1000000&&!pcc_gc_backend0_full_counter(4);++i)pcc_thread_safepoint();
    if(!pcc_gc_backend0_full_counter(4))return 23;
    PyObject *item=py_obj_iter_next(r[3]);
    if(!item)return 24;
    int overflow=0;
    if(py_int_to_i64(item,&overflow)!=12||overflow)return 25;
    py_decref(item);
    if(py_obj_iter_next(r[3])||py_err_occurred()||word(r[3],16))return 26;
    a=r[5];b=r[6];
    pcc_gc_store_root(&r[5],NULL);pcc_gc_store_root(&r[6],NULL);
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3);++i) {
        py_exc_set_cause(r[0],(i&1)?r[1]:py_None);
        py_exc_set_context(r[1],(i&1)?r[0]:py_None);
        pcc_gc_backend0_full_step();pcc_thread_safepoint();
    }
    if(pcc_gc_backend0_full_counter(3)||pcc_gc_backend0_full_counter(0)!=cycles+1)return 27;
    py_exc_set_cause(r[0],r[1]);py_exc_set_context(r[1],r[0]);
    PyObject *cause=py_exc_get_cause(r[0]),*context=py_exc_get_context(r[1]);
    if(cause!=r[1]||context!=r[0])return 28;
    py_decref(cause);py_decref(context);
    pcc_gc_young_request_set(1);
    int64_t young=pcc_gc_collect(0),young_again=pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    int64_t full=py_gc_collect(),full_again=py_gc_collect();
    if(young+full!=2||young_again||full_again||
            pcc_gc_pointer_is_managed(a)||pcc_gc_pointer_is_managed(b)) {
        printf("diagnostic young=%lld full=%lld repeats=%lld,%lld managed=%lld,%lld\n",
            (long long)young,(long long)full,(long long)young_again,(long long)full_again,
            (long long)pcc_gc_pointer_is_managed(a),(long long)pcc_gc_pointer_is_managed(b));
        return 29;
    }
    if(word(r[3],16)||py_dict_len(r[2])!=1||py_err_occurred())return 30;
    printf("worker completed; iterator exhausted; live causes preserved; reclaimed=%lld+%lld\n",
        (long long)young,(long long)full);
    return 0;
}
