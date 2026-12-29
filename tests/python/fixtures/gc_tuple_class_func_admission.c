/* Real tracked owners, including a tuple containing Thread, and mutable
 * publication in an actual background incremental cycle. */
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
extern void pcc_gc_young_request_set(int64_t);
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern void py_class_set_metaclass(PyObject *,PyObject *);
extern PyObject *py_class_metaclass(PyObject *);
extern PyObject *py_abc_metaclass(void);
static PyObject *dummy(PyObject *captures,PyObject *args){(void)captures;(void)args;return py_None;}

int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled())return 1;
    int expected=atoi(argv[1]);
    py_gc_init();py_gc_disable();
    py_gc_set_threshold(1000000,1000000,1000000);
    PyObject *r[10]={0};int32_t map=10;
    pcc_gc_frame_enter(&map,r);
    /* Legitimate graph: thread.args -> tuple -> list -> tuple -> Thread.
       The second tuple is constructed only after its Thread exists. */
    r[0]=py_list_new(0);r[1]=py_tuple_new(1);
    if(!r[0]||!r[1])return 2;
    py_tuple_set_item(r[1],0,r[0]);
    r[2]=py_threading_thread_new(py_None,r[1]);r[3]=py_tuple_new(1);
    if(!r[2]||!r[3])return 3;
    py_tuple_set_item(r[3],0,r[2]);py_list_append(r[0],r[3]);
    int tracked=py_gc_is_tracked(r[3]);
    PyObject *thread=r[2],*tuple=r[3];
    if(tracked!=expected||py_gc_collect()!=0)return 4;
    for(int i=0;i<4;++i)pcc_gc_store_root(&r[i],NULL);
    int64_t collected=py_gc_collect(),again=py_gc_collect();
    printf("Thread-owner tuple tracked=%d collected=%lld repeat=%lld\n",tracked,(long long)collected,(long long)again);
    if(collected!=(expected?4:0)||again||
        pcc_gc_pointer_is_managed(thread)!=!expected||pcc_gc_pointer_is_managed(tuple)!=!expected)return 5;
    if(!expected) {
        py_gc_track(tuple);
        if(py_gc_collect()!=4||py_gc_collect()!=0)return 6;
        puts("registering the omitted tuple recovers all four objects");
    }
    /* A fully initialized deep ordinary tuple chain can also close a
       legitimate cycle through a list. Its depth must not cut membership. */
    PyObject *chain[71]={0};
    r[0]=py_list_new(0);
    if(!r[0])return 40;
    r[1]=py_tuple_new(1);
    if(!r[1])return 41;
    py_tuple_set_item(r[1],0,r[0]);chain[0]=r[1];
    for(int i=1;i<71;++i) {
        r[2]=py_tuple_new(1);
        if(!r[2])return 42;
        py_tuple_set_item(r[2],0,r[1]);chain[i]=r[2];
        pcc_gc_store_root(&r[1],r[2]);pcc_gc_store_root(&r[2],NULL);
    }
    int deep=py_gc_is_tracked(r[1]);
    if(deep!=expected)return 43;
    py_list_append(r[0],r[1]);
    PyObject *deep_list=r[0];
    pcc_gc_store_root(&r[0],NULL);pcc_gc_store_root(&r[1],NULL);
    collected=py_gc_collect();again=py_gc_collect();
    printf("deep tuple tracked=%d collected=%lld repeat=%lld\n",deep,(long long)collected,(long long)again);
    if(collected!=(expected?72:0)||again||pcc_gc_pointer_is_managed(deep_list)!=!expected)return 44;
    if(!expected){
        for(int i=0;i<71;++i){if(!pcc_gc_pointer_is_managed(chain[i]))return 45;py_gc_track(chain[i]);}
        if(py_gc_collect()!=72||py_gc_collect()!=0)return 46;
        puts("registering the omitted deep tuples recovers all 72 objects");
    }
    /* The partially filled tuple is tracked as soon as index 0 gets its
       counted list. Its remaining slots have not been published yet. */
    r[0]=py_list_new(0);r[1]=py_tuple_new(129);
    r[2]=py_func_new((void *)dummy,NULL);
    r[3]=(PyObject *)py_class_new("ScanClass",NULL,0,NULL,-1);
    r[4]=py_dict_new();r[5]=py_list_new(0);
    for(int i=0;i<6;++i)if(!r[i])return 7;
    py_list_append(r[0],r[0]);py_tuple_set_item(r[1],0,r[0]);
    if(!py_gc_is_tracked(r[1])||!py_gc_is_tracked(r[2])||!py_gc_is_tracked(r[3]))return 8;
    r[6]=py_abc_metaclass();
    if(!r[6]||py_gc_collect()!=0)return 9;
    pcc_gc_backend0_full_set_concurrent(0);
    pcc_gc_backend0_full_set_slice_us(0);
    py_gc_enable();
    if(!pcc_gc_backend0_full_begin())return 10;
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3)==1;++i)pcc_gc_backend0_full_step();
    if(pcc_gc_backend0_full_counter(3)!=2)return 11;
    for(int i=1;i<=5;++i) {
        pcc_py_gc_minor_graph_lock();
        void *node=pcc_gc_backend0_full_find(r[i],1);
        if(!node)return 12;
        int64_t result=pcc_gc_backend0_full_scan(pcc_gc_full_state,node,0,0,1);
        pcc_py_gc_minor_graph_unlock();
        if((result==-2)!=(expected&&i<=3))return 13+i;
        if(!expected&&i==1&&result!=128)return 19;
        printf("family=%d stop=%d next=%lld\n",i,result==-2,(long long)result);
    }
    if(py_gc_collect()!=0)return 20;
    if(!expected)return 0;
    for(int i=0;i<4096;++i) {
        PyObject *child=py_list_new(0);
        if(!child)return 21;
        py_list_append(r[5],child);py_decref(child);
    }
    r[7]=py_list_new(0);
    if(!r[7])return 22;
    py_list_append(r[7],r[7]);
    if(py_gc_collect()!=0)return 23;
    pcc_gc_backend0_full_set_concurrent(1);
    pcc_gc_backend0_full_set_slice_us(0);
    int64_t cycles=pcc_gc_backend0_full_counter(0);
    if(!pcc_gc_backend0_full_begin())return 24;
    for(int i=0;i<1000000&&!pcc_gc_backend0_full_counter(4);++i)pcc_thread_safepoint();
    if(!pcc_gc_backend0_full_counter(4))return 25;
    /* A real class metaclass retaining store, first function member-dict
       publication, and remaining tuple slot initialization. */
    py_class_set_metaclass(r[3],r[6]);
    if(py_obj_setattr(r[2],"payload",r[0])!=0||
       py_obj_setattr(r[3],"payload",r[0])!=0)return 26;
    for(int i=1;i<129;++i) {
        py_tuple_set_item(r[1],i,r[0]);
        if(i%32==0)pcc_thread_safepoint();
    }
    pcc_gc_store_root(&r[7],NULL);
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3);++i) {
        if(py_obj_setattr(r[2],"payload",(i&1)?r[0]:py_None)!=0)return 27;
        if(py_obj_setattr(r[3],"payload",(i&1)?r[0]:py_None)!=0)return 28;
        pcc_gc_backend0_full_step();pcc_thread_safepoint();
    }
    if(pcc_gc_backend0_full_counter(3)||pcc_gc_backend0_full_counter(0)!=cycles+1)return 29;
    if(py_obj_setattr(r[2],"payload",r[0])!=0||py_obj_setattr(r[3],"payload",r[0])!=0)return 30;
    PyObject *f=py_obj_getattr(r[2],"payload"),*c=py_obj_getattr(r[3],"payload"),*m=py_class_metaclass(r[3]);
    if(f!=r[0]||c!=r[0]||m!=r[6])return 31;
    py_decref(f);py_decref(c);py_decref(m);
    for(int i=0;i<129;++i){PyObject *item=py_tuple_get(r[1],i);if(item!=r[0])return 32;py_decref(item);}
    pcc_gc_young_request_set(1);
    int64_t young=pcc_gc_collect(0),young2=pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    int64_t full=py_gc_collect(),full2=py_gc_collect();
    if(young+full!=1||young2||full2||py_err_occurred()||py_list_len(r[0])!=1)return 33;
    printf("worker complete; tuple filled; function/class metadata preserved; reclaimed=%lld+%lld\n",(long long)young,(long long)full);
    return 0;
}
