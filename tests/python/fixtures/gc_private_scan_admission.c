/* Check the actual incremental scanner's admission and an ordinary full
 * cycle. The route probe uses only live objects and the current graph lease. */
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
extern int64_t py_gen_frame_save(PyObject *,void *,int64_t);
static PyObject *dummy(void *a,void *b){(void)a;(void)b;return py_None;}
int main(int argc,char **argv) {
    if(argc!=2 || !pcc_threads_enabled())return 1;
    int expected=atoi(argv[1]); /* 0: previous route, 1: stopped-only route */
    py_gc_init();py_gc_disable();
    py_gc_set_threshold(1000000,1000000,1000000);
    int32_t frame_map=257;
    PyObject *slots[257]={0};
    for(int i=0;i<257;++i)slots[i]=py_None;
    PyObject *root[8]={0};
    int32_t roots_map=8;
    pcc_gc_frame_enter(&roots_map,root);
    root[0]=py_gen_frame_new(257);
    root[1]=py_gen_inline_frame_new(257);
    root[2]=py_coroutine_new_native("admission",(void *)dummy,0,0);
    root[3]=py_task_new(root[2]);
    root[4]=py_continuation_new(&frame_map,slots,(void *)dummy);
    root[5]=py_list_new(0); /* ordinary container control */
    root[6]=py_list_new(0); /* live cycle */
    root[7]=py_list_new(0); /* separate dead cycle */
    for(int i=0;i<8;++i)if(!root[i])return 2;
    py_list_append(root[6],root[6]);py_list_append(root[7],root[7]);
    py_gen_frame_set(root[0],256,root[6]);
    py_gen_frame_set(root[1],256,root[6]);
    py_continuation_set_slot(root[4],256,root[6]);
    py_task_set_waiter(root[3],root[6]);
    if(py_gc_collect()!=0)return 3;
    pcc_gc_backend0_full_set_concurrent(0);
    pcc_gc_backend0_full_set_slice_us(0);
    py_gc_enable();
    if(!pcc_gc_backend0_full_begin())return 4;
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3)==1;++i)
        pcc_gc_backend0_full_step();
    if(pcc_gc_backend0_full_counter(3)!=2)return 5;
    for(int i=0;i<6;++i) {
        pcc_py_gc_minor_graph_lock();
        void *node=pcc_gc_backend0_full_find(root[i],1);
        if(!node)return 6;
        int64_t result=pcc_gc_backend0_full_scan(pcc_gc_full_state,node,0,0,1);
        pcc_py_gc_minor_graph_unlock();
        if((result==-2)!=(expected&&i<5))return 7+i;
        printf("family=%d stop=%d\n",i,result==-2);
    }
    /* The route probe has manually scanned a subset; discard its temporary
       projection through exact collection, not by completing it twice. */
    if(!expected)return py_gc_collect()==0?0:14;
    /* Ordinary list is not admitted to the compiler-private bulk raw save. */
    if(py_gen_frame_save(root[5],slots,0)!=0)return 15;
    for(int i=0;i<4096;++i) {
        PyObject *child=py_list_new(0);
        if(!child)return 14;
        py_list_append(root[5],child);
        py_decref(child);
    }
    if(py_gc_collect()!=0)return 14;
    pcc_gc_store_root(&root[7],0);
    pcc_gc_backend0_full_set_concurrent(1);
    pcc_gc_backend0_full_set_slice_us(0);
    int64_t completed=pcc_gc_backend0_full_counter(0);
    if(!pcc_gc_backend0_full_begin())return 16;
    for(int i=0;i<1000000 && !pcc_gc_backend0_full_counter(4);++i)
        pcc_thread_safepoint();
    if(!pcc_gc_backend0_full_counter(4))return 18;
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3);++i) {
        /* Mutator operations use the actual frame/continuation APIs. */
        py_gen_frame_set(root[0],0,(i&1)?root[6]:py_None);
        py_gen_frame_set(root[1],0,(i&1)?root[6]:py_None);
        py_continuation_set_slot(root[4],0,(i&1)?root[6]:py_None);
        pcc_gc_backend0_full_step();
        pcc_thread_safepoint();
    }
    if(pcc_gc_backend0_full_counter(3)||pcc_gc_backend0_full_counter(0)!=completed+1)return 17;
    if(!pcc_gc_backend0_full_counter(4))return 18;
    pcc_gc_young_request_set(1);
    int64_t freed=pcc_gc_collect(0), again=pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    if(freed!=1||again!=0)return 19;
    PyObject *a=py_gen_frame_get(root[0],256),*b=py_gen_frame_get(root[1],256),
        *c=py_continuation_get_slot(root[4],256);
    if(a!=root[6]||b!=root[6]||c!=root[6]||py_list_len(root[6])!=1||py_err_occurred())return 20;
    py_decref(a);py_decref(b);py_decref(c);
    puts("concurrent cycle complete; retained frame edges; reclaimed independent cycle once");
    return 0;
}
