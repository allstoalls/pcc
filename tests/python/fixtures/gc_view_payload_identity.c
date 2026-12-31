#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern PyObject *py_bytearray_payload(PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern void *pcc_class_instance_builtin_payload_slot(void *,void *);
extern int64_t pcc_class_is_c_object(PyObject *);
extern _Bool pcc_class_ptr_is_instance(PyObject *);

static int test_shapes(int n){
    const char *names[8]={"a","b","c","d","e","f","g","h"};
    PyObject *r[6]={0};int32_t map=6;pcc_gc_frame_enter(&map,r);
    PyClassObject *bases[1]={(PyClassObject*)py_builtin_type_for_tag(18)};
    r[0]=(PyObject*)py_class_new("PayloadShape",bases,1,names,n);
    r[1]=py_tuple_new(1);r[2]=py_bytes_new("abc",3);
    if(!r[0]||!r[1]||!r[2])return 1;
    py_tuple_set_item(r[1],0,r[2]);
    r[3]=py_obj_call(r[0],r[1],NULL);if(!r[3])return 2;
    int fields=*(int32_t*)((char*)r[0]+72),size=*(int32_t*)((char*)r[0]+88);
    if(fields!=n||size!=24+8*(fields+2)||*(PyObject**)((char*)r[3]+16)!=r[0]||
       !pcc_gc_pointer_is_managed(r[3])||!pcc_class_ptr_is_instance(r[3])||pcc_class_is_c_object(r[3]))return 3;
    if(*(int32_t*)((char*)r[0]+8)!=10)return 4;
    void **slot=pcc_class_instance_builtin_payload_slot(r[3],r[0]);
    PyObject *payload=py_bytearray_payload(r[3]);
    if(!payload||slot!=(void**)((char*)r[3]+24+(fields+1)*8)||*slot!=payload||
       *(int32_t*)((char*)payload+8)!=18||py_bytes_len(payload)!=3)return 5;
    r[4]=PyMemoryView_FromObject(r[3]);if(!r[4]||*(int64_t*)((char*)payload+40)!=1)return 6;
    if(py_memoryview_release(r[4])||*(int64_t*)((char*)payload+40)!=0)return 7;
    r[5]=(PyObject*)py_class_new("NoPayload",NULL,0,names,n);if(!r[5])return 8;
    PyObject *plain=py_instance_new((PyClassObject*)r[5]);if(!plain)return 9;
    if(*(int32_t*)((char*)r[5]+88)!=24+8*(n+1)||!pcc_class_ptr_is_instance(plain)||
        pcc_class_instance_builtin_payload_slot(plain,r[5])||py_bytearray_payload(plain))return 10;
    py_decref(plain);
    if(py_bytearray_payload(NULL)||py_bytearray_payload(r[2])||py_bytearray_payload(payload)||
       py_bytearray_payload(py_int_from_i64(7)))return 11;
    for(int i=0;i<6;i++)pcc_gc_store_root(&r[i],NULL);
    pcc_gc_frame_leave(r);return 0;
}

int main(void){
    py_gc_init();py_gc_disable();
    int shape[4]={0,1,4,8};
    for(int i=0;i<4;i++){int status=test_shapes(shape[i]);if(status)return 20*i+status;}
    puts("payload identity=4 absent geometry=4 null/tag/native=4");
    return 0;
}
