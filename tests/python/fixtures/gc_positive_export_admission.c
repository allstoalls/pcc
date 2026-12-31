/* Exercise the real stopped admission loop on authenticated, materialized
   objects, with actual exported leases. Restore all diagnostic subset bits
   before returning to ordinary collection. */
#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern PyObject *py_memoryview_new(PyObject *);
extern PyObject *py_bytearray_payload(PyObject *);
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern void *py_gc_index_find(PyObject *);
extern int64_t pcc_gc_tracked_materialize(void);
extern void pcc_gc_tracked_dematerialize(int64_t);
extern void pcc_gc_default_table_lock(void),pcc_gc_default_table_unlock(void);
extern int64_t pcc_gc_cycle_retain_exported_views(void **,int64_t);
extern void pcc_gc_cycle_prepare_memoryview_exports(void **,int64_t);
extern int32_t pcc_gc_cycle_subset_active;
static int32_t *flags(void *node){return (int32_t*)((char*)node+16);}
static int reachable(void *node){return (*flags(node)&1)!=0;}

static int cut(PyObject **objects,int leased) {
    if(pcc_stop_the_world()!=0)return 1;
    pcc_gc_default_table_lock();
    int64_t acquired=pcc_gc_tracked_materialize();
    if(acquired<0||pcc_gc_cycle_subset_active)return 2;
    void *nodes[4];int32_t old[4];
    for(int i=0;i<4;i++){
        nodes[i]=py_gc_index_find(objects[i]);
        if(!nodes[i]||*(PyObject**)nodes[i]!=objects[i]||(*flags(nodes[i])&64))return 3;
        old[i]=*flags(nodes[i]);
        *flags(nodes[i])=(old[i]|4)&~1;
    }
    pcc_gc_cycle_subset_active=1;
    void *nonviews[3]={NULL,nodes[0],nodes[1]};
    void *dead[2]={nodes[3],NULL};
    if(pcc_gc_cycle_retain_exported_views(nonviews,3)!=0||
       pcc_gc_cycle_retain_exported_views(dead,2)!=1)return 4;
    void *mixed[4]={nodes[3],nodes[2],nodes[3],nodes[2]};
    if(pcc_gc_cycle_retain_exported_views(mixed,4)!=(leased?-1:1))return 5;
    if(reachable(nodes[0])!=leased||reachable(nodes[1])!=leased||
       reachable(nodes[2])!=leased||reachable(nodes[3]))return 6;
    if(leased){
        void *marked[3]={nodes[2],nodes[0],nodes[1]};
        if(pcc_gc_cycle_retain_exported_views(marked,3)!=0)return 7;
        for(int i=0;i<4;i++)*flags(nodes[i])=(old[i]|4)&~1;
        void *retained_first[2]={nodes[2],nodes[3]};
        if(pcc_gc_cycle_retain_exported_views(retained_first,2)!=-1||
            !reachable(nodes[0])||!reachable(nodes[1])||!reachable(nodes[2])||
            reachable(nodes[3]))return 8;
    }
    /* Exercise the actual final conditional helper (unique array rows).
       This diagnostic subset is not a disposal transaction, so restore
       the exact scalar words before permitting ordinary execution. */
    for(int i=0;i<4;i++)*flags(nodes[i])=((old[i]|4|16)&~1);
    PyObject *payload=py_bytearray_payload(objects[0]);
    if(!payload)return 10;
    int64_t *count=(int64_t*)((char*)payload+40);
    int64_t before=*count;
    void **starts[2]={(void**)((char*)objects[2]+32),(void**)((char*)objects[3]+32)};
    void *same[2]={*starts[0],*starts[1]};
    void *base[2]={*(void**)((char*)objects[2]+16),*(void**)((char*)objects[3]+16)};
    if(before!=2||!same[0]||!same[1])return 11;
    pcc_gc_cycle_prepare_memoryview_exports(nonviews,3);
    if(*count!=before||*starts[0]!=same[0]||*starts[1]!=same[1])return 12;
    void *unique[5]={NULL,nodes[2],nodes[0],nodes[3],nodes[1]};
    pcc_gc_cycle_prepare_memoryview_exports(unique,5);
    if(*count!=before-(leased?1:2)||*starts[1]||
       *starts[0]!=(leased?same[0]:NULL)||
       *(void**)((char*)objects[2]+16)!=base[0]||*(void**)((char*)objects[3]+16)!=base[1])return 13;
    if(leased){
        if((*flags(nodes[2])&17)!=1||(*flags(nodes[3])&17)!=16||
           (*flags(nodes[0])&17)!=1||(*flags(nodes[1])&17)!=1)return 14;
    }else{
        for(int i=0;i<4;i++)if((*flags(nodes[i])&17)!=16)return 15;
    }
    *starts[0]=same[0];*starts[1]=same[1];*count=before;
    for(int i=0;i<4;i++)*flags(nodes[i])=old[i];
    pcc_gc_cycle_subset_active=0;
    pcc_gc_tracked_dematerialize(acquired);
    pcc_gc_default_table_unlock();
    if(pcc_resume_world()!=0)return 9;
    return 0;
}

int main(void){
    py_gc_init();py_gc_disable();
    if(!pcc_threads_enabled())return 1;
    PyObject *r[7]={0};int32_t map=7;pcc_gc_frame_enter(&map,r);
    PyClassObject *bases[1]={(PyClassObject*)py_builtin_type_for_tag(18)};
    const char *fields[1]={"link"};
    r[0]=(PyObject*)py_class_new("AdmissionOwner",bases,1,fields,1);
    r[1]=py_tuple_new(1);r[2]=py_bytes_new("abc",3);
    if(!r[0]||!r[1]||!r[2])return 2;
    py_tuple_set_item(r[1],0,r[2]);
    r[3]=py_obj_call(r[0],r[1],NULL);r[4]=py_list_new(0);
    if(!r[3]||!r[4])return 3;
    py_list_append(r[4],r[3]);
    if(py_obj_setattr(r[3],"link",r[4]))return 4;
    r[5]=py_memoryview_new(r[3]);r[6]=py_memoryview_new(r[3]);
    if(!r[5]||!r[6])return 5;
    Py_buffer lease={0};
    if(PyObject_GetBuffer(r[5],&lease,PyBUF_SIMPLE)||lease.obj!=r[5]||!lease.buf||lease.len!=3)return 6;
    int x=cut(&r[3],1);if(x)return 10+x;
    if(((char*)lease.buf)[1]!='b')return 20;
    PyBuffer_Release(&lease);
    x=cut(&r[3],0);if(x)return 30+x;
    PyObject *owner=r[3],*list=r[4];
    for(int i=3;i<7;i++)pcc_gc_store_root(&r[i],NULL);
    if(pcc_gc_collect(0)!=2||pcc_gc_pointer_is_managed(owner)||pcc_gc_pointer_is_managed(list))return 40;
    for(int i=0;i<3;i++)pcc_gc_store_root(&r[i],NULL);
    pcc_gc_frame_leave(r);
    puts("positive=-1 dead=1 skipped=0 graph=3 post-release=1 prepared=1/2 cycle=2");
    return 0;
}
