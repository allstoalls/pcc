/* Actual bounded channel and scheduler edges, not synthetic structs. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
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
extern int64_t pcc_gc_visit_object_slots_slice(
    PyObject *,int64_t,int64_t,void (*)(void *,int64_t,void *),void *,int64_t *);


static PyObject *roots[5]; /* pair, sender, receiver, task, ordinary list */
static PyObject *payload_identity; /* non-owning address, observed while live */
static int64_t watch[3];
static int capacity, sent, received, sender_finished, closed_branch;

static PyObject *pointer_word(PyObject *o, int offset) {
    PyObject *value;
    memcpy(&value,(char *)o+offset,sizeof(value));
    return value;
}
static int visited,visit_error,visit_start;
static void observe_ring(void *slot,int64_t role,void *context) {
    if(role!=1||slot!=(char *)context+128+8*(visit_start+visited))visit_error=1;
    ++visited;
}
static int check_ring(PyObject *core) {
    int64_t state[2]={0};
    int64_t cursor=0;
    int total=0;
    visit_error=0;
    while(cursor>=0) {
        int count=capacity-cursor;
        if(count>128)count=128;
        visit_start=cursor;visited=0;
        if(!pcc_gc_visit_object_slots_slice(core,cursor,128,observe_ring,core,state)
            ||visited!=count||state[1]!=count||visit_error)return 0;
        total+=count;
        cursor=state[0];
        if(cursor!=(total<capacity?total:-1))return 0;
    }
    return total==capacity;
}
static void observe_task(void *slot,int64_t role,void *context) {
    static int offsets[7]={16,24,72,112,136,144,168};
    if(role!=1||visited>=7||slot!=(char *)context+offsets[visited])visit_error=1;
    ++visited;
}
static int check_task(PyObject *thread) {
    int64_t state[2]={0};
    visited=0;visit_error=0;
    return pcc_gc_visit_object_slots_slice(thread,0,128,observe_task,thread,state)
        &&!visit_error&&visited==7&&state[0]==-1&&state[1]==7;
}
static int64_t sender_resume(PyObject *thread,PyObject *continuation) {
    (void)continuation;
    if(sent==capacity+1) {
        if(py_virtual_thread_channel_send_result(thread)!=(closed_branch?0:1))return -1;
        sender_finished=1;
        return py_virtual_thread_complete(thread,py_None);
    }
    for(;sent<capacity;++sent) {
        if(py_virtual_thread_channel_send_begin(thread,roots[1],py_None)!=1 ||
                py_virtual_thread_channel_send_result(thread)!=1)return -1;
    }
    PyObject *payload=py_list_new(0);
    if(!payload)return -1;
    py_list_append(payload,payload);
    payload_identity=payload;
    pcc_gc_free_watch_begin(watch,payload);
    int64_t result=py_virtual_thread_channel_send_begin(thread,roots[1],payload);
    py_decref(payload);
    ++sent;
    return result==0?0:-1;
}
static int64_t receiver_resume(PyObject *thread,PyObject *continuation) {
    (void)continuation;
    for(;received<capacity+1;++received) {
        if(py_virtual_thread_channel_recv_begin(thread,roots[2])!=1)return -1;
        PyObject *result=py_virtual_thread_channel_recv_result(thread);
        if(!result)return -1;
        PyObject *status=py_tuple_get(result,0),*value=py_tuple_get(result,1);
        int overflow=0;
        int ok=py_int_to_i64(status,&overflow)==1&&!overflow && (received<capacity?value==py_None:
                value==payload_identity&&py_list_len(value)==1);
        py_decref(status);py_decref(value);py_decref(result);
        if(!ok)return -1;
    }
    return py_virtual_thread_complete(thread,py_None);
}
static PyObject *task(void *resume) {
    static const int32_t map[1]={0};
    PyObject *cont=py_continuation_new_typed(map,NULL,resume);
    if(!cont)return NULL;
    PyObject *thread=py_virtual_thread_new(cont);
    py_decref(cont);
    return thread;
}
int main(int argc,char **argv) {
    if(argc!=4||!pcc_threads_enabled())return 1;
    int expected=atoi(argv[1]);
    capacity=atoi(argv[2]);closed_branch=atoi(argv[3]);
    if(capacity!=128&&capacity!=129)return 2;
    py_gc_init();py_gc_disable();
    py_gc_set_threshold(1000000,1000000,1000000);
    int32_t map=5;
    pcc_gc_frame_enter(&map,roots);
    roots[0]=py_virtual_thread_channel_mpsc(capacity);
    if(!roots[0])return 3;
    roots[1]=py_tuple_get(roots[0],0);
    roots[2]=py_tuple_get(roots[0],1);
    roots[3]=task((void *)sender_resume);
    roots[4]=py_list_new(0);
    if(!roots[1]||!roots[2]||!roots[3]||!roots[4])return 4;
    PyObject *core=pointer_word(roots[1],24);
    if(!core||core!=pointer_word(roots[2],24))return 5;
    if(py_virtual_thread_start(roots[3])!=0||py_virtual_thread_run_once()!=1||
       sent!=capacity+1||py_virtual_thread_state(roots[3])!=3)return 6;
    if(pointer_word(roots[3],168)!=payload_identity||
       pointer_word(roots[3],136)!=core||!pointer_word(core,88))return 7;
    if(!check_ring(core)||!check_task(roots[3]))return 29;
    if(py_gc_collect()!=0)return 8;
    pcc_gc_backend0_full_set_concurrent(0);
    pcc_gc_backend0_full_set_slice_us(0);
    py_gc_enable();
    if(!pcc_gc_backend0_full_begin())return 9;
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3)==1;++i)
        pcc_gc_backend0_full_step();
    if(pcc_gc_backend0_full_counter(3)!=2)return 10;
    PyObject *objects[5]={core,roots[1],roots[2],roots[3],roots[4]};
    for(int i=0;i<5;++i) {
        pcc_py_gc_minor_graph_lock();
        void *node=pcc_gc_backend0_full_find(objects[i],1);
        if(!node)return 11;
        int64_t result=pcc_gc_backend0_full_scan(pcc_gc_full_state,node,0,0,1);
        pcc_py_gc_minor_graph_unlock();
        if((result==-2)!=(expected&&i<4))return 12+i;
        if(!expected&&i==0&&result!=(capacity==129?128:-1))return 17;
        printf("family=%d stop=%d next=%lld\n",i,result==-2,(long long)result);
    }
    /* Deliberate route inspection changed the temporary view. Rebuild it
       via exact collection before running the real worker. */
    if(py_gc_collect()!=0)return 18;
    if(!expected)return 0;
    for(int i=0;i<4096;++i) {
        PyObject *child=py_list_new(0);
        if(!child)return 19;
        py_list_append(roots[4],child);py_decref(child);
    }
    if(py_gc_collect()!=0)return 20;
    pcc_gc_backend0_full_set_concurrent(1);
    pcc_gc_backend0_full_set_slice_us(0);
    int64_t cycles=pcc_gc_backend0_full_counter(0);
    if(!pcc_gc_backend0_full_begin())return 21;
    for(int i=0;i<1000000&&!pcc_gc_backend0_full_counter(4);++i)pcc_thread_safepoint();
    if(!pcc_gc_backend0_full_counter(4))return 22;
    if(closed_branch) {
        if(py_virtual_thread_channel_close_receiver(roots[2])!=1)return 23;
    } else {
        PyObject *recv=task((void *)receiver_resume);
        if(!recv||py_virtual_thread_start(recv)!=0)return 24;
        py_decref(recv);
    }
    if(py_virtual_thread_run_until_idle(64)<0||!sender_finished||
       (!closed_branch&&received!=capacity+1)||py_err_occurred())return 25;
    for(int i=0;i<20000&&pcc_gc_backend0_full_counter(3);++i) {
        pcc_gc_backend0_full_step();pcc_thread_safepoint();
    }
    if(pcc_gc_backend0_full_counter(3)||pcc_gc_backend0_full_counter(0)!=cycles+1)return 26;
    if(pointer_word(roots[3],168)||pointer_word(core,88))return 27;
    if(!check_ring(core)||!check_task(roots[3]))return 30;
    pcc_gc_young_request_set(1);
    int64_t freed=pcc_gc_collect(0),again=pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    /* A concurrently reached old object may become unreachable after its
       mark. A young-only verdict can defer that object; the explicit
       full verdict must then reclaim exactly that remaining object. */
    int64_t managed=pcc_gc_pointer_is_managed(payload_identity);
    int64_t exact=py_gc_collect(),exact_again=py_gc_collect();
    int64_t noted=pcc_gc_free_watch_end(watch);
    if(freed+exact!=1||again!=0||exact_again!=0||noted!=1||(freed==0&&!managed)) {
        printf("reclaim diagnostic young=%lld again=%lld managed=%lld exact=%lld exact_again=%lld noted=%lld\n",(long long)freed,(long long)again,(long long)managed,(long long)exact,(long long)exact_again,(long long)noted);
        return 28;
    }
    printf("capacity=%d closed=%d reclaimed once young=%lld exact=%lld\n",capacity,closed_branch,(long long)freed,(long long)exact);
    return 0;
}
