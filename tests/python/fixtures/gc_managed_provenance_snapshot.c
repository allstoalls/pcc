/* Check the real fast and exact provenance sources at actual stopped cuts.
   No unknown pointer is dereferenced. The static image is a legitimate
   initialized object and does not get freed after unregistering. */
#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern int64_t pcc_gc_granule_is_object_start(void *);
extern int64_t pcc_gc_object_index_seen(PyObject *);
extern int64_t pcc_gc_managed_pointer_index_seen(PyObject *);
extern int64_t pcc_gc_managed_pointer_index_contains(PyObject *);
extern void *pcc_gc_object_index_find(PyObject *);
extern int64_t pcc_capi_is_type_object_value(void *);
extern char pcc_empty_tuple_storage[];
static struct {
    PyObjectHeader header;int64_t length,capacity;PyObject **items;
} static_image={{1,PY_TYPE_LIST,0},0,0,NULL};
static int singleton(PyObject *o){
    return o==py_None||o==py_NotImplemented||o==py_Ellipsis||
        o==py_True||o==py_False||o==(PyObject*)pcc_empty_tuple_storage;
}
static int query(PyObject *o,int want){
    int actual=(int)pcc_gc_pointer_is_managed(o);
    if(!o||((uintptr_t)o&1))return actual==0&&want==0;
    int granule=pcc_gc_granule_is_object_start(o)==1;
    int seen_node=pcc_gc_object_index_seen(o)!=0;
    int seen_managed=pcc_gc_managed_pointer_index_seen(o)!=0;
    int exact_node=pcc_gc_object_index_find(o)!=NULL;
    int exact_managed=pcc_gc_managed_pointer_index_contains(o)!=0;
    int type=pcc_capi_is_type_object_value(o)!=0;
    if((seen_node&&!exact_node)||(seen_managed&&!exact_managed))return 0;
    return actual==want&&actual==(singleton(o)||granule||exact_node||exact_managed||type);
}
static int stable(PyObject **objects,const int *expected,int n){
    if(pcc_stop_the_world()!=0)return 0;
    int ok=1;
    for(int i=0;i<n;i++)if(!query(objects[i],expected[i])){fprintf(stderr,"stable query %d\n",i);ok=0;}
    if(pcc_resume_world()!=0)return 0;
    return ok;
}
int main(void){
    py_gc_init();py_gc_disable();
    if(!pcc_threads_enabled())return 1;
    PyObject *r[3]={0};int32_t map=3;pcc_gc_frame_enter(&map,r);
    r[0]=py_list_new(0);r[1]=py_bytes_new("abc",3);r[2]=py_int_from_i64(INT64_MAX);
    if(!r[0]||!r[1]||!r[2])return 2;
    PyObject *raw=malloc(64);if(!raw)return 3;
    PyObject *image=(PyObject*)&static_image;
    PyObject *objects[]={NULL,py_int_from_i64(7),raw,image,py_None,py_NotImplemented,py_Ellipsis,py_True,py_False,
        (PyObject*)pcc_empty_tuple_storage,(PyObject*)&PyList_Type,r[0],r[1],r[2]};
    int expected[]={0,0,0,0,1,1,1,1,1,1,1,1,1,1};
    if(!stable(objects,expected,14))return 4;
    if(pcc_gc_pointer_register(image)<0)return 5;
    expected[3]=1;
    if(!stable(objects,expected,14)||pcc_gc_granule_is_object_start(image)==1||
        !pcc_gc_managed_pointer_index_contains(image))return 6;
    if(pcc_gc_pointer_unregister(image)<0)return 7;
    expected[3]=0;
    if(!stable(objects,expected,14)||pcc_gc_managed_pointer_index_seen(image))return 8;
    for(int i=0;i<3;i++)pcc_gc_store_root(&r[i],NULL);
    for(int i=11;i<14;i++)expected[i]=0;
    /* Do not dereference the retired object addresses whose provenance is queried. */
    if(!stable(objects,expected,14))return 9;
    free(raw);pcc_gc_frame_leave(r);
    puts("stable provenance cuts=4 queries=56 registered=1 retired=3");
    return 0;
}
