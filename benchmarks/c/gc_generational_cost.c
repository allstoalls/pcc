#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
extern int64_t pcc_platform_monotonic_us(void);
extern void pcc_gc_young_request_set(int64_t);
extern uintptr_t pcc_gc_young_log_chunks;
extern void *pcc_gc_middle_blocks;
extern int32_t pcc_gc_young_log_lost;
extern int32_t pcc_gc_young_log_chunk_count;
extern int64_t pcc_gc_metric_collection_stw_max_us;
typedef struct Block {struct Block *next;int64_t used;} Block;
static int64_t count(Block *block) {
    int64_t hints=0;
    while(block){hints+=block->used;block=block->next;}
    return hints;
}
static int64_t cpu_us(void) {
    struct rusage ru;
    if(getrusage(RUSAGE_SELF,&ru)!=0)return -1;
    return (int64_t)ru.ru_utime.tv_sec*1000000+ru.ru_utime.tv_usec+
           (int64_t)ru.ru_stime.tv_sec*1000000+ru.ru_stime.tv_usec;
}
static void pair(PyObject *root,int keep,int degree) {
    PyObject *a=py_list_new(0),*b=py_list_new(0);
    for(int j=0;j<degree;j++){py_list_append(a,b);py_list_append(b,a);}
    if(keep)py_list_append(root,a);
    py_decref(a);py_decref(b);
}
int main(int argc,char **argv) {
    if(argc!=4)return 2;
    int old_n=atoi(argv[1]),new_n=atoi(argv[2]),middle=atoi(argv[3]);
    py_gc_init();py_gc_disable();
    PyObject *old=py_list_new(0);
    for(int i=0;i<old_n;i++){PyObject *a=py_list_new(0);py_list_append(old,a);py_decref(a);}
    if(py_gc_collect()!=0)return 3;
    PyObject *young=py_list_new(0);
    for(int i=0;i<new_n;i++)pair(young,i%2==0,2);
    py_gc_set_threshold(1000000000,1000000000,1000000000);
    py_gc_enable();
    int expected=2*(new_n/2);
    if(middle) {
        pcc_gc_young_request_set(1);
        if(pcc_gc_collect(0)!=expected)return 4;
        pcc_gc_young_request_set(0);
        for(int i=0;i<py_list_len(young);i++)py_list_set(young,i,py_None);
        for(int i=0;i<1000;i++)pair(young,0,2);
        expected=2*((new_n+1)/2)+2000;
    }
    int64_t log=count((Block*)pcc_gc_young_log_chunks),mid=count((Block*)pcc_gc_middle_blocks);
    int lost=pcc_gc_young_log_lost,chunks=pcc_gc_young_log_chunk_count;
    pcc_gc_metric_collection_stw_max_us=0;
    int64_t sum0=pcc_gc_telemetry(120),c0=pcc_gc_telemetry(119),cpu0=cpu_us(),t0=pcc_platform_monotonic_us();
    pcc_gc_young_request_set(middle?2:1);
    int64_t result=pcc_gc_collect(middle?1:0);
    int64_t elapsed=pcc_platform_monotonic_us()-t0,cpu=cpu_us()-cpu0;
    pcc_gc_young_request_set(0);
    if(result!=expected){fprintf(stderr,"result=%ld expected=%d log=%ld middle=%ld lost=%d\n",result,expected,log,mid,lost);return 5;}
    if(py_list_len(old)!=old_n)return 6;
    if(!middle)for(int i=0;i<py_list_len(young);i++){
        PyObject *a=py_list_get(young,i),*b=py_list_get(a,0),*back=py_list_get(b,0);
        if(back!=a)return 7;
        py_decref(back);py_decref(b);py_decref(a);
    }
    printf("{\"old_nodes\":%d,\"young_pairs\":%d,\"middle\":%d,\"logged\":%ld,\"middle_hints\":%ld,\"log_lost\":%d,\"chunks\":%d,\"retired\":%ld,\"cycle_us\":%ld,\"cycle_cpu_us\":%ld,\"stw_sum_us\":%ld,\"stw_max_us\":%ld,\"stw_count\":%ld}\n",old_n,new_n,middle,log,mid,lost,chunks,result,elapsed,cpu,pcc_gc_telemetry(120)-sum0,pcc_gc_telemetry(121),pcc_gc_telemetry(119)-c0);
    py_gc_disable();py_decref(young);py_decref(old);py_gc_collect();
    return 0;
}
