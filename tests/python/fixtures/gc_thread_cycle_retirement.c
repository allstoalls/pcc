/* Real Thread objects and kernel handles; exact GC, no fabricated graph. */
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
static int gate,entered,returned;
static PyObject *worker(PyObject *captures,PyObject *args) {
    (void)captures;(void)args;
    __atomic_store_n(&entered,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&gate,__ATOMIC_ACQUIRE))pcc_thread_safepoint();
    __atomic_store_n(&returned,1,__ATOMIC_RELEASE);
    return py_None;
}
static void reset(int open) {
    __atomic_store_n(&gate,open,__ATOMIC_RELEASE);
    __atomic_store_n(&entered,0,__ATOMIC_RELEASE);
    __atomic_store_n(&returned,0,__ATOMIC_RELEASE);
}
static int wait_flag(int *flag) {
    for(int i=0;i<2000000;++i) {
        if(__atomic_load_n(flag,__ATOMIC_ACQUIRE))return 1;
        pcc_thread_safepoint();
    }
    return 0;
}
int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled())return 1;
    int expected=atoi(argv[1]);
    py_gc_init();py_gc_disable();
    py_gc_set_threshold(1000000,1000000,1000000);
    PyObject *r[5]={0};int32_t map=5;
    pcc_gc_frame_enter(&map,r);
    r[3]=py_tuple_new(0);
    r[4]=py_func_new((void *)worker,r[3]);
    if(!r[3]||!r[4])return 2;
    for(int mode=0;mode<(expected?4:1);++mode) {
        reset(mode!=3);
        r[0]=py_list_new(0);r[1]=py_tuple_new(1);
        if(!r[0]||!r[1])return 3;
        py_tuple_set_item(r[1],0,r[0]);
        r[2]=py_threading_thread_new(r[4],r[1]);
        if(!r[2])return 4;
        py_list_append(r[0],r[2]);
        PyObject *thread=r[2];
        int tracked=py_gc_is_tracked(thread);
        if(tracked!=expected||py_gc_collect()!=0)return 5;
        if(expected&&mode==0) {
            pcc_gc_backend0_full_set_concurrent(0);
            pcc_gc_backend0_full_set_slice_us(0);
            py_gc_enable();
            if(!pcc_gc_backend0_full_begin())return 13;
            for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3)==1;++i)pcc_gc_backend0_full_step();
            if(pcc_gc_backend0_full_counter(3)!=2)return 14;
            pcc_py_gc_minor_graph_lock();
            void *node=pcc_gc_backend0_full_find(thread,1);
            if(!node)return 15;
            int64_t result=pcc_gc_backend0_full_scan(pcc_gc_full_state,node,0,0,1);
            pcc_py_gc_minor_graph_unlock();
            if(result!=-2)return 16;
            if(py_gc_collect()!=0)return 17;
            py_gc_disable();
            puts("Thread scan requests stop");
        }
        if(mode!=0) {
            if(py_threading_thread_start(thread)!=0||!wait_flag(&entered))return 6;
            if(mode==1&&py_threading_thread_join(thread)!=0)return 7;
            if(mode==2) {
                if(!wait_flag(&returned))return 8;
                for(int i=0;i<2000000&&py_threading_thread_is_alive(thread);++i)pcc_thread_safepoint();
                if(py_threading_thread_is_alive(thread))return 9;
            }
        }
        for(int i=0;i<3;++i)pcc_gc_store_root(&r[i],NULL);
        if(mode==3) {
            if(py_gc_collect()!=0||!pcc_gc_pointer_is_managed(thread))return 10;
            __atomic_store_n(&gate,1,__ATOMIC_RELEASE);
            if(!wait_flag(&returned))return 11;
        }
        int64_t collected=0;
        /* Completion can precede the final start-handoff decref, so exact
         * GC may conservatively retain the active cycle on the first pass. */
        for(int i=0;i<(expected?2000:1);++i) {
            collected+=py_gc_collect();
            if(collected)break;
            pcc_thread_safepoint();
        }
        int64_t again=py_gc_collect();
        int64_t managed=pcc_gc_pointer_is_managed(thread);
        printf("mode=%d tracked=%d collected=%lld repeat=%lld managed=%lld\n",
            mode,tracked,(long long)collected,(long long)again,(long long)managed);
        if(collected!=(expected?3:0)||again||managed!=!expected)return 12;
    }
    return 0;
}
