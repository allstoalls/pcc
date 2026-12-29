"""Actual class/instance ownership roles across whole and bounded visitors."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *,int32_t,PyObject *);
extern int64_t pcc_gc_visit_object_slots(void *,void *,void *);
extern int64_t pcc_gc_visit_object_slots_slice(void *,int64_t,int64_t,void *,void *,void *);
extern int64_t pcc_gc_granule_is_object_start(void *);
extern void *pcc_class_instance_builtin_payload_slot(void *,void *);
struct Trace {void *slot[128];int role[128];int count;};
static void read_slot(void *slot,int64_t role,void *ctx) {
    struct Trace *t=(struct Trace *)ctx;
    if(t->count<128){t->slot[t->count]=slot;t->role[t->count]=(int)role;}
    t->count++;
}
static void *pointer(void *o,int off) {
    void *p;memcpy(&p,(unsigned char *)o+off,8);return p;
}
static int32_t word(void *o,int off) {
    int32_t n;memcpy(&n,(unsigned char *)o+off,4);return n;
}
static int contains(struct Trace *t,void *slot,int role) {
    int count=0;
    for(int i=0;i<t->count;i++)if(t->slot[i]==slot&&t->role[i]==role)count++;
    return count==1;
}
static int check_slices(void *o,int total,struct Trace *whole) {
    memset(whole,0,sizeof(*whole));
    if(!pcc_gc_visit_object_slots(o,read_slot,whole)||whole->count>128)return 0;
    for(int width=1;width<=4;width++){
        struct Trace partial={0};int cursor=0,examined=0;
        while(cursor>=0){
            int64_t state[2]={-9,-9};
            if(!pcc_gc_visit_object_slots_slice(o,cursor,width,read_slot,&partial,state)||
               state[1]<0||state[1]>width||(state[0]>=0&&state[0]<=cursor))return 0;
            examined+=state[1];cursor=(int)state[0];
        }
        if(examined!=total||partial.count!=whole->count)return 0;
        for(int i=0;i<whole->count;i++)
            if(partial.slot[i]!=whole->slot[i]||partial.role[i]!=whole->role[i])return 0;
    }
    return 1;
}
int main(void){
    py_gc_init();py_gc_disable();
    const char *fields[1]={"cycle"};
    PyClassObject *base=py_class_new("ProofBase",0,0,0,0);
    if(!base)return 1;
    PyClassObject *bases[1]={base};
    PyClassObject *derived=py_class_new("ProofDerived",bases,1,fields,1);
    if(!derived)return 2;
    PyObject *inst=py_instance_new(derived);
    if(!inst)return 3;
    py_instance_set_field((PyInstanceObject *)inst,0,inst);
    struct Trace cls,instance;
    int nb=word(derived,24),nm=word(derived,40),nf=word(derived,56);
    int declared=word(derived,72),size=word(derived,88);
    int slots=(size-24)/8;
    if(slots<declared+1)slots=declared+1;
    if(nb!=1||nm<2||declared!=1||
       !check_slices(derived,nb+nm+nf+3,&cls)||
       !check_slices(inst,1+slots,&instance))return 4;
    unsigned char *b=(unsigned char *)pointer(derived,32);
    unsigned char *m=(unsigned char *)pointer(derived,48);
    unsigned char *f=(unsigned char *)pointer(derived,64);
    if(!b||!m||pointer(b,0)!=base||!contains(&cls,b,2))return 5;
    for(int i=0;i<nm;i++)if(!contains(&cls,m+8*i,3))return 6;
    for(int i=0;i<nf;i++)if(!contains(&cls,f+24*i+8,3))return 7;
    if(!contains(&cls,(unsigned char *)derived+96,3)||
       !contains(&cls,(unsigned char *)derived+104,1)||
       !contains(&cls,(unsigned char *)derived+112,1)||
       !contains(&instance,(unsigned char *)inst+16,2))return 8;
    for(int i=0;i<slots;i++)if(!contains(&instance,(unsigned char *)inst+24+8*i,1))return 9;
    py_decref((PyObject *)base);py_decref((PyObject *)derived);
    if(py_gc_collect()!=0||pcc_gc_granule_is_object_start(inst)!=1||
       pointer(inst,16)!=derived||pointer(b,0)!=base)return 10;
    uintptr_t address=(uintptr_t)inst;
    py_decref(inst);
    int64_t reclaimed=py_gc_collect();
    if(reclaimed<1||pcc_gc_granule_is_object_start((void *)address)==1||py_gc_collect()!=0)return 11;
    printf("class bases=%d mro=%d methods=%d; instance fields=%d physical=%d; rooted then reclaimed\n",nb,nm,nf,declared,slots);
    PyObject *bytes=py_bytes_new("payload",7);
    PyClassObject *bytes_type=(PyClassObject *)py_type_builtin(bytes);
    PyClassObject *parents[1]={bytes_type};
    PyClassObject *payload_cls=py_class_new("ProofPayload",parents,1,0,0);
    if(!bytes||!bytes_type||!payload_cls)return 12;
    PyObject *payload_obj=py_instance_new(payload_cls);
    if(!payload_obj)return 13;
    int physical=(word(payload_cls,88)-24)/8;
    int fields_count=word(payload_cls,72);
    void *payload_slot=pcc_class_instance_builtin_payload_slot(payload_obj,payload_cls);
    if(physical!=fields_count+2||!payload_slot||
       payload_slot!=(unsigned char *)payload_obj+24+(fields_count+1)*8)return 14;
    if(pointer(payload_slot,0)!=NULL)return 15;
    int64_t rc,after;
    memcpy(&rc,bytes,8);
    pcc_gc_store_ptr(payload_obj,(PyObject **)payload_slot,bytes);
    memcpy(&after,bytes,8);
    if(after!=rc+1||!check_slices(payload_obj,1+physical,&instance)||
       !contains(&instance,payload_slot,1))return 16;
    py_decref(payload_obj);
    memcpy(&after,bytes,8);
    if(after!=rc)return 17;
    py_decref((PyObject *)payload_cls);py_decref((PyObject *)bytes_type);py_decref(bytes);
    puts("appended builtin payload owner counted and released once");
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_class_and_instance_slot_roles(tmp_path,pcc_runtime_archive):
    output=run_witness(tmp_path,"gc-class-slot-roles",SOURCE,pcc_runtime_archive)
    assert output.startswith(b"class bases=1 mro=")
    assert b"rooted then reclaimed" in output
    assert b"appended builtin payload owner counted and released once" in output
    print(output.decode().strip())
