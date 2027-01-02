/* A real GetBuffer and release contend while the payload snapshot is held. */
#include "Python.h"
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern void pcc_container_lock(PyObject *);
extern void pcc_container_unlock(PyObject *);
extern int64_t py_memoryview_release(PyObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int32_t g_pcc_py_gc_minor_graph_lock;
static int get_ready,release_ready,get_go,release_go,release_entered;
static int get_status=-99,release_status=-99,release_error,get_error;
static Py_buffer buf;
static int flag(int *word) { return __atomic_load_n(word,__ATOMIC_ACQUIRE); }
static void set(int *word) { __atomic_store_n(word,1,__ATOMIC_RELEASE); }
static int wait(int *word,int64_t timeout) {
    int64_t end=pcc_runtime_monotonic_us()+timeout;
    while(!flag(word)&&pcc_runtime_monotonic_us()<end)pcc_thread_safepoint_turn();
    return flag(word);
}
static void *lease_get_worker(void *arg) {
    set(&get_ready);
    if(!wait(&get_go,3000000))return NULL;
    get_status=PyObject_GetBuffer(arg,&buf,PyBUF_SIMPLE);
    get_error=PyErr_ExceptionMatches(PyExc_ValueError);
    PyErr_Clear();
    return NULL;
}
static void *lease_release_worker(void *arg) {
    set(&release_ready);
    if(!wait(&release_go,3000000))return NULL;
    set(&release_entered);
    release_status=py_memoryview_release(arg);
    release_error=PyErr_ExceptionMatches(PyExc_BufferError);
    PyErr_Clear();
    return NULL;
}
static int graph_held(void) {
    return __atomic_load_n(&g_pcc_py_gc_minor_graph_lock,__ATOMIC_ACQUIRE)!=0;
}
static int start_is_null(PyObject *view) {
    return __atomic_load_n((int64_t*)((char*)view+32),__ATOMIC_ACQUIRE)==0;
}
int main(int argc,char **argv) {
    if(argc!=2||!pcc_threads_enabled())return 1;
    int fixed=atoi(argv[1]);
    py_gc_init();py_gc_disable();py_gc_set_threshold(1000000,1000000,1000000);
    PyObject *r[2]={0};int32_t map=2;pcc_gc_frame_enter(&map,r);
    r[0]=PyByteArray_FromStringAndSize("abc",3);
    r[1]=PyMemoryView_FromObject(r[0]);
    if(!r[0]||!r[1])return 2;
    void *get_thread=NULL,*release_thread=NULL;
    if(pcc_thread_start(&get_thread,lease_get_worker,r[1])
       ||pcc_thread_start(&release_thread,lease_release_worker,r[1])
       ||!wait(&get_ready,3000000)||!wait(&release_ready,3000000))return 3;
    pcc_container_lock(r[0]);
    set(&get_go);
    /* First graph lease validates and unlocks. The second remains held
       while GetBuffer waits for our payload stripe. */
    int64_t deadline=pcc_runtime_monotonic_us()+3000000,held_since=0;
    while(pcc_runtime_monotonic_us()<deadline) {
        if(graph_held()) {
            if(!held_since)held_since=pcc_runtime_monotonic_us();
            if(pcc_runtime_monotonic_us()-held_since>20000)break;
        } else held_since=0;
    }
    int blocked=graph_held()&&held_since!=0;
    set(&release_go);
    int entered=wait(&release_entered,1000000);
    int64_t end=pcc_runtime_monotonic_us()+200000;
    while(!start_is_null(r[1])&&pcc_runtime_monotonic_us()<end) {}
    int premature=start_is_null(r[1]);
    pcc_container_unlock(r[0]);
    if(pcc_thread_join(get_thread,NULL)||pcc_thread_join(release_thread,NULL)||!blocked||!entered)return 4;
    int valid=buf.buf!=NULL && buf.len==3 && ((char*)buf.buf)[1]=='b';
    printf("closed_before_commit=%d get=%d valid=%d release=%d buffer_error=%d\n",
           premature,get_status,valid,release_status,release_error);
    if(get_status!=0)return 5;
    if(fixed? (premature||!valid||release_status!=-1||!release_error)
            : (!premature||valid||release_status!=0||release_error))return 6;
    PyBuffer_Release(&buf);
    if(py_memoryview_release(r[1])||py_memoryview_release(r[1]))return 7;
    if(*(int64_t*)((char*)r[0]+40)!=0||*(int64_t*)((char*)r[1]+72)!=0)return 8;
    if(PyObject_GetBuffer(r[1],&buf,PyBUF_SIMPLE)!=-1||!PyErr_ExceptionMatches(PyExc_ValueError))return 9;
    PyErr_Clear();
    if(buf.obj||buf.buf||buf.internal)return 10;
    if(fixed) {
        for(int i=0;i<24;++i) {
            pcc_gc_store_root(&r[0],NULL);pcc_gc_store_root(&r[1],NULL);
            r[0]=PyByteArray_FromStringAndSize("abc",3);
            r[1]=PyMemoryView_FromObject(r[0]);
            PyObject *leaf=r[0];
            if(!leaf||!r[1])return 11;
            pcc_gc_store_root(&r[0],NULL);
            get_ready=release_ready=get_go=release_go=release_entered=0;
            get_status=release_status=-99;get_error=release_error=0;
            get_thread=release_thread=NULL;
            if(pcc_thread_start(&get_thread,lease_get_worker,r[1])
               ||pcc_thread_start(&release_thread,lease_release_worker,r[1])
               ||!wait(&get_ready,3000000)||!wait(&release_ready,3000000))return 12;
            if(i&1) {set(&release_go);set(&get_go);}
            else {set(&get_go);set(&release_go);}
            if(pcc_thread_join(get_thread,NULL)||pcc_thread_join(release_thread,NULL))return 13;
            if(get_status==0) {
                if(get_error||!buf.buf||buf.len!=3||((char*)buf.buf)[1]!='b'
                   ||release_status!=-1||!release_error||!pcc_gc_pointer_is_managed(leaf))return 14;
                PyBuffer_Release(&buf);
            } else if(get_status!=-1||!get_error||release_status!=0||release_error
                      ||buf.buf||buf.obj||buf.internal)return 15;
            if(py_memoryview_release(r[1])||pcc_gc_pointer_is_managed(leaf)
               ||*(int64_t*)((char*)r[1]+72)!=0)return 16;
        }
        puts("sole-owner races=24");
    }
    pcc_gc_frame_leave(r);
    return 0;
}
