/* Compare actual registered lease rows and their conservative export count
   at real stopped-world cuts while two native threads acquire/release. */
#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

typedef struct LeaseRow {
    int64_t shape,stride;
    PyObject *leaf,*owner;
    struct LeaseRow *next;
    uintptr_t manager;
} LeaseRow;
extern LeaseRow *pcc_capi_buffer_lease_head;
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
typedef struct Worker {
    PyObject *view;
    int ready,go,stop,failed;
    int64_t acquisitions;
} Worker;
static int flag(int *p){return __atomic_load_n(p,__ATOMIC_ACQUIRE);}
static void set(int *p){__atomic_store_n(p,1,__ATOMIC_RELEASE);}
static int64_t count(PyObject *view){return __atomic_load_n((int64_t*)((char*)view+72),__ATOMIC_ACQUIRE);}
static int wait(int *p){
    int64_t deadline=pcc_runtime_monotonic_us()+3000000;
    while(!flag(p)&&pcc_runtime_monotonic_us()<deadline)pcc_thread_safepoint_turn();
    return flag(p);
}
static void *worker(void *arg){
    Worker *w=(Worker*)arg;
    while(!flag(&w->stop)){
        Py_buffer b={0};
        if(PyObject_GetBuffer(w->view,&b,PyBUF_SIMPLE)||b.obj!=w->view||!b.buf||b.len!=3||((char*)b.buf)[1]!='b'){
            set(&w->failed);set(&w->ready);return NULL;
        }
        ++w->acquisitions;
        set(&w->ready);
        while(!flag(&w->go)&&!flag(&w->stop))pcc_thread_safepoint_turn();
        pcc_thread_safepoint();
        PyBuffer_Release(&b);
        if(b.obj||b.internal){set(&w->failed);return NULL;}
        pcc_thread_safepoint();
    }
    return NULL;
}
static int snapshot(PyObject *view,int *active,int *gap){
    if(pcc_stop_the_world()!=0)return 0;
    int rows=0,ok=1;
    for(LeaseRow *r=pcc_capi_buffer_lease_head;r;r=r->next){
        if(r->owner!=view||r->manager||++rows>2){ok=0;break;}
    }
    int64_t held=count(view);
    if(held<rows||held>2)ok=0;
    if(rows)*active+=1;
    if(held>rows)*gap+=1;
    if(pcc_resume_world()!=0)return 0;
    return ok;
}
int main(void){
    py_gc_init();py_gc_disable();
    if(!pcc_threads_enabled())return 1;
    PyObject *r[2]={0};int32_t map=2;pcc_gc_frame_enter(&map,r);
    r[0]=PyByteArray_FromStringAndSize("abc",3);r[1]=PyMemoryView_FromObject(r[0]);
    if(!r[0]||!r[1])return 2;
    Worker a={.view=r[1]},b={.view=r[1]};
    void *ta=NULL,*tb=NULL;
    if(pcc_thread_start(&ta,worker,&a)||pcc_thread_start(&tb,worker,&b))return 3;
    if(!wait(&a.ready)||!wait(&b.ready)||flag(&a.failed)||flag(&b.failed))return 4;
    int active=0,gap=0;
    if(!snapshot(r[1],&active,&gap)||active!=1||gap||count(r[1])!=2)return 5;
    set(&a.go);set(&b.go);
    for(int i=1;i<128;++i){
        if(!snapshot(r[1],&active,&gap)||flag(&a.failed)||flag(&b.failed))return 6;
        pcc_thread_safepoint();
    }
    set(&a.stop);set(&b.stop);
    if(pcc_thread_join(ta,NULL)||pcc_thread_join(tb,NULL)||flag(&a.failed)||flag(&b.failed))return 7;
    if(count(r[1])||pcc_capi_buffer_lease_head||!active||a.acquisitions<1||b.acquisitions<1)return 8;
    printf("cuts=128 active=%d pending=%d acquisitions=%lld\n",active,gap,(long long)(a.acquisitions+b.acquisitions));
    pcc_gc_frame_leave(r);
    return 0;
}
