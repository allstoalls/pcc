/* A private builtin cache candidate must be absent from public class and
 * tracked-object rosters before the winning publication. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern PyClassObject *pcc_class_new_cache_candidate(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern int64_t pcc_class_publish_cache_candidate(PyClassObject *);
extern PyObject *pcc_class_subclasses(PyClassObject *);
extern PyObject *py_gc_get_objects(void);
extern int64_t pcc_gc_pointer_is_managed(void *);
extern PyClassObject *py_class_new_builtin(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
static int contains(PyObject *list,PyObject *target) {
    int seen=0;
    for(int i=0;i<py_list_len(list);++i){
        PyObject *item=py_list_get(list,i);
        if(item==target)seen++;
        py_decref(item);
    }
    return seen;
}
int main(void) {
    py_gc_init();py_gc_disable();
    PyObject *r[8]={0};int32_t map=8;pcc_gc_frame_enter(&map,r);
    r[0]=(PyObject*)py_class_new("PrivateBase",NULL,0,NULL,0);
    if(!r[0])return 1;
    PyClassObject *bases[1]={(PyClassObject*)r[0]};
    r[1]=(PyObject*)pcc_class_new_cache_candidate("PrivateLosingCandidate",bases,1,NULL,0);
    r[2]=(PyObject*)pcc_class_new_cache_candidate("PrivateWinningCandidate",bases,1,NULL,0);
    r[5]=(PyObject*)py_class_new_builtin("OrdinaryBuiltinControl",bases,1,NULL,0);
    if(!r[1]||!r[2]||!r[5])return 2;
    r[3]=pcc_class_subclasses((PyClassObject*)r[0]);
    r[4]=py_gc_get_objects();
    if(!r[3]||!r[4]||contains(r[3],r[1])||contains(r[3],r[2])||
       contains(r[4],r[1])||contains(r[4],r[2])||contains(r[3],r[5])!=1)return 3;
    if((((PyObjectHeader*)r[1])->flags&1)||(((PyObjectHeader*)r[2])->flags&1)||
       ((PyObjectHeader*)r[1])->refcount!=1||((PyObjectHeader*)r[2])->refcount!=1)return 4;
    pcc_gc_store_root(&r[3],NULL);pcc_gc_store_root(&r[4],NULL);
    void *loser=r[1];
    pcc_gc_store_root(&r[1],NULL); /* losing candidate remained mortal */
    if(pcc_gc_pointer_is_managed(loser))return 8;
    pcc_py_gc_minor_graph_lock();
    int64_t committed=pcc_class_publish_cache_candidate((PyClassObject*)r[2]);
    pcc_py_gc_minor_graph_unlock();
    if(committed||!(((PyObjectHeader*)r[2])->flags&1))return 5;
    r[3]=pcc_class_subclasses((PyClassObject*)r[0]);
    r[4]=py_gc_get_objects();
    if(!r[3]||!r[4]||contains(r[3],r[2])!=1||contains(r[4],r[2])!=0)return 6;
    pcc_gc_store_root(&r[3],NULL);pcc_gc_store_root(&r[4],NULL);
    if(py_gc_collect()!=0||py_err_occurred())return 7;
    puts("private candidates hidden; loser released; winner published once");
    pcc_gc_frame_leave(r);
    return 42;
}
