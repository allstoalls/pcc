/* Actual record capture copies the stopped candidate node's object word.
 * The diagnostic view owns no collector holds; frame roots keep all objects
 * live while the helper is exercised, and the helper never mutates the view. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

extern void *py_gc_index_find(PyObject *);
extern int64_t pcc_gc_tracked_materialize(void);
extern void pcc_gc_tracked_dematerialize(int64_t);
extern void pcc_gc_default_table_lock(void),pcc_gc_default_table_unlock(void);
extern void *pcc_gc_cycle_capture_callback_holds(void **,int64_t);

typedef struct { PyObject *object; int64_t state; } Record;

int main(void) {
    enum { N=67, ROWS=N+2 };
    py_gc_init();py_gc_disable();
    (void)py_gc_collect();
    PyObject *roots[N]={0};int32_t map=N;pcc_gc_frame_enter(&map,roots);
    for(int i=0;i<N;++i) {
        roots[i]=py_list_new(0);
        if(!roots[i])return 1;
        py_list_append(roots[i],roots[i]);
    }
    if(pcc_stop_the_world()!=0)return 2;
    pcc_gc_default_table_lock();
    int64_t owned=pcc_gc_tracked_materialize();
    if(owned<0)return 3;
    void *rows[ROWS]={0};
    int64_t counts[N];
    for(int i=0;i<N;++i) {
        int place=1+N-1-i;
        rows[place]=py_gc_index_find(roots[i]);
        if(!rows[place]||*(PyObject**)rows[place]!=roots[i])return 4;
        counts[i]=((PyObjectHeader*)roots[i])->refcount;
    }
    if(pcc_gc_cycle_capture_callback_holds(rows,0))return 5;
    Record *records=(Record*)pcc_gc_cycle_capture_callback_holds(rows,ROWS);
    if(!records)return 6;
    if(records[0].object||records[0].state||records[ROWS-1].object||records[ROWS-1].state)return 7;
    for(int i=0;i<N;++i) {
        int place=1+N-1-i;
        if(records[place].object!=roots[i]||records[place].state!=0||
           rows[place]!=py_gc_index_find(roots[i])||((PyObjectHeader*)roots[i])->refcount!=counts[i])return 8;
    }
    free(records);
    pcc_gc_tracked_dematerialize(owned);
    pcc_gc_default_table_unlock();
    if(pcc_resume_world()!=0)return 9;
    for(int i=0;i<N;++i)pcc_gc_store_root(&roots[i],NULL);
    if(py_gc_collect()!=N)return 10;
    pcc_gc_frame_leave(roots);
    puts("69 records copied; counts unchanged; 67 cycles reclaimed");
    return 42;
}
