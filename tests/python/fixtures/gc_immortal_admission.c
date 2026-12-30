#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern int32_t pcc_gc_tracking_flag_mode,pcc_gc_tracking_materialized;
extern void pcc_gc_default_table_lock(void),pcc_gc_default_table_unlock(void);
extern int64_t pcc_gc_tracked_materialize(void);
extern void pcc_gc_tracked_dematerialize(int64_t);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);

static int traverse(PyObject *o,visitproc v,void *arg){(void)o;(void)v;(void)arg;return 0;}
static int clear(PyObject *o){(void)o;return 0;}
static void dispose(PyObject *o){PyObject_GC_Del(o);}
static PyTypeObject Type={PyVarObject_HEAD_INIT(NULL,0)
    .tp_name="pcc_test.ImmortalTracked",.tp_basicsize=sizeof(PyObject),
    .tp_flags=Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|PCC_TPFLAGS_MANAGED_DEALLOC,
    .tp_traverse=traverse,.tp_clear=clear,.tp_dealloc=dispose,.tp_new=PyType_GenericNew};
#define N 32
static PyObject *race[N];
static int ready[2];
static void *worker(void *arg){
    int id=(int)(uintptr_t)arg;
    __atomic_store_n(&ready[id],1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&ready[1-id],__ATOMIC_ACQUIRE)){}
    for(int i=0;i<N;i++){
        if(id==0)pcc_gc_immortalize(race[i]);
        else for(int j=0;j<3;j++)PyObject_GC_Track(race[i]);
    }
    (void)py_gc_get_count(0); /* flush this carrier's exact count delta */
    return 0;
}
int main(void){
    py_gc_init();py_gc_disable();
    if(PyType_Ready(&Type))return 1;
    PyObject *roots[5+N]={0};int32_t map=5+N;pcc_gc_frame_enter(&map,roots);
    roots[0]=py_tuple_new(1);roots[1]=py_list_new(0);roots[2]=py_tuple_new(1);
    roots[3]=PyType_GenericAlloc(&Type,0);roots[4]=PyType_GenericAlloc(&Type,0);
    for(int i=0;i<5;i++)if(!roots[i])return 2;
    _Py_SetImmortal(roots[0]);_Py_SetImmortal(roots[2]);
    _Py_SetImmortal(roots[3]);_Py_SetImmortal(roots[4]);
    for(int i=0;i<5;i++)if(i!=1&&py_gc_is_tracked(roots[i]))return 3;
    if(!pcc_gc_tracking_flag_mode)return 4;
    int64_t before=py_gc_get_count(0);
    py_tuple_set_item(roots[0],0,roots[1]);PyObject_GC_Track(roots[3]);
    int flag=(int)py_gc_is_tracked(roots[0])+(int)py_gc_is_tracked(roots[3]);
    if(py_gc_get_count(0)!=before+flag)return 12;
    pcc_stop_the_world();pcc_gc_default_table_lock();
    if(pcc_gc_tracked_materialize()<0||!pcc_gc_tracking_materialized)return 5;
    py_tuple_set_item(roots[2],0,roots[1]);PyObject_GC_Track(roots[4]);
    int node=(int)py_gc_is_tracked(roots[2])+(int)py_gc_is_tracked(roots[4]);
    if(py_gc_get_count(0)!=before+flag+node)return 13;
    /* Always restore old-runtime controls before resuming the world. */
    for(int i=0;i<5;i++)if(i!=1)py_gc_untrack(roots[i]);
    pcc_gc_tracked_dematerialize(1);pcc_gc_default_table_unlock();pcc_resume_world();
    if(py_gc_get_count(0)!=before)return 14;
    for(int i=0;i<N;i++){
        race[i]=roots[5+i]=PyType_GenericAlloc(&Type,0);
        if(!race[i])return 6;
        PyObject_GC_UnTrack(race[i]);
    }
    before=py_gc_get_count(0);
    void *workers[2],*result=0;
    for(int i=0;i<2;i++)if(pcc_thread_start(&workers[i],worker,(void *)(uintptr_t)i))return 7;
    for(int i=0;i<2;i++)if(pcc_thread_join(workers[i],&result)||result)return 8;
    int after_race=0;
    for(int i=0;i<N;i++){
        if((*(uint32_t*)((char*)race[i]+12)&1)==0)return 9;
        after_race+=(int)py_gc_is_tracked(race[i]);
    }
    if(py_gc_get_count(0)!=before+after_race)return 15;
    for(int i=0;i<N;i++)py_gc_untrack(race[i]);
    if(py_gc_get_count(0)!=before)return 16;
    PyObject *ordinary=py_list_new(0);if(!ordinary)return 10;
    py_list_append(ordinary,ordinary);py_decref(ordinary);
    int64_t collected=py_gc_collect();if(collected!=1)return 11;
    printf("flag_retracked=%d node_retracked=%d race_retracked=%d ordinary=%lld\n",flag,node,after_race,(long long)collected);
    for(int i=0;i<5+N;i++)pcc_gc_store_root(&roots[i],NULL);
    pcc_gc_frame_leave(roots);return 0;
}
