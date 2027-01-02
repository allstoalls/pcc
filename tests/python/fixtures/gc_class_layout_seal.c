/* Exercise class storage admission without touching a mismatched instance. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern PyClassObject *py_class_new(const char *,PyClassObject **,int32_t,const char **,int32_t);
extern PyObject *py_instance_new(PyClassObject *);
#ifdef OLD_RUNTIME
extern void pcc_class_reserve_payload(PyClassObject *);
#else
extern int64_t pcc_class_reserve_payload(PyClassObject *);
#endif
extern int64_t pcc_gc_visit_object_slots_slice(void *,int64_t,int64_t,void *,void *,void *);
extern void *pcc_class_instance_builtin_payload_slot(void *,void *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int32_t py_instance_setattr(PyObject *, const char *, PyObject *);
static int word(void *p,int offset) {
    int value; memcpy(&value,(char*)p+offset,sizeof value); return value;
}
static void record(void *slot,int64_t role,void *arg) {
    (void)slot;(void)role; ++*(int *)arg;
}
static int count_slots(PyObject *inst) {
    int count=0; int64_t cursor=0;
    do {
        int64_t state[2]={-2,0};
        if(!pcc_gc_visit_object_slots_slice(inst,cursor,1,record,&count,state))return -1;
        cursor=state[0];
    } while(cursor>=0);
    return count;
}
#ifndef OLD_RUNTIME
struct Race {
    PyClassObject *cls; PyObject *inst; int go,ready; int64_t reserved;
};
static void *reserve_worker(void *arg) {
    struct Race *r=arg;
    __atomic_store_n(&r->ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&r->go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    r->reserved=pcc_class_reserve_payload(r->cls);
    return NULL;
}
#endif
int main(void) {
    py_gc_init();py_gc_disable();
    PyClassObject *late=py_class_new("Late",NULL,0,NULL,0);
    if(!late)return 1;
    PyObject *inst=py_instance_new(late);
    if(!inst)return 2;
    int before=word(late,88);
#ifdef OLD_RUNTIME
    pcc_class_reserve_payload(late);
    int after=word(late,88);
    printf("late size before=%d after=%d\n",before,after);
    /* Only observe metadata. No visitor, object access or freeing is
       performed after the mismatch; this is not a memory-corruption test. */
    fflush(stdout);
    _Exit(after==before+8?42:3);
#else
    if(pcc_class_reserve_payload(late)!=0||word(late,88)!=before||count_slots(inst)!=2)return 3;
    printf("late size before=%d after=%d rejected=1\n",before,word(late,88));
    PyClassObject *early=py_class_new("Early",NULL,0,NULL,0);
    if(!early||pcc_class_reserve_payload(early)!=1)return 4;
    PyObject *extra=py_instance_new(early);
    if(!extra||word(early,88)!=before+8||pcc_class_reserve_payload(early)!=1||
       count_slots(extra)!=3||!pcc_class_instance_builtin_payload_slot(extra,early))return 5;
    py_decref(extra);py_decref((PyObject*)early);
    PyClassObject *adopt=py_class_new("Adopt",NULL,0,NULL,0);
    if(!adopt||py_instance_setattr(inst,"__class__",(PyObject*)adopt)!=0)return 6;
    if(pcc_class_reserve_payload(adopt)!=0||count_slots(inst)!=2)return 7;
    py_decref(inst);py_decref((PyObject*)late);py_decref((PyObject*)adopt);
    int won=0,lost=0;
    for(int i=0;i<40;i++){
        struct Race r={.cls=py_class_new("Race",NULL,0,NULL,0),.reserved=-1};
        if(!r.cls)return 8;
        void *thread=NULL;
        if(pcc_thread_start(&thread,reserve_worker,&r))return 9;
        while(!__atomic_load_n(&r.ready,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
        __atomic_store_n(&r.go,1,__ATOMIC_RELEASE);
        r.inst=py_instance_new(r.cls);
        if(pcc_thread_join(thread,NULL)||!r.inst)return 10;
        if(r.reserved==1){won++;if(word(r.cls,88)!=before+8||count_slots(r.inst)!=3)return 11;}
        else if(r.reserved==0){lost++;if(word(r.cls,88)!=before||count_slots(r.inst)!=2)return 12;}
        else return 13;
        py_decref(r.inst);py_decref((PyObject*)r.cls);
    }
    printf("early and adoption stable; reservation/instance races=%d\n",won+lost);
    return 42;
#endif
}
