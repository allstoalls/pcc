#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_platform_monotonic_us(void);
extern void pcc_gc_young_request_set(int64_t);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_gc_metric_collection_stw_max_us;
extern int32_t pcc_gc_full_finished;
static int ready,done;
static int64_t observer_max,observer_count,observer_sum,observer_over;
static int64_t budget_cut;
static int64_t cpu_us(void) {
    struct rusage ru;
    if(getrusage(RUSAGE_SELF,&ru)!=0) return -1;
    return (int64_t)ru.ru_utime.tv_sec*1000000+ru.ru_utime.tv_usec+
           (int64_t)ru.ru_stime.tv_sec*1000000+ru.ru_stime.tv_usec;
}
static void *observer(void *unused) {
    (void)unused;
    __atomic_store_n(&ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&done,__ATOMIC_ACQUIRE)) {
        int64_t t=pcc_platform_monotonic_us();
        pcc_thread_safepoint();
        int64_t dt=pcc_platform_monotonic_us()-t;
        if(dt>observer_max) observer_max=dt;
        if(dt>budget_cut) observer_over++;
        observer_count++;observer_sum+=dt;
    }
    return 0;
}
int main(int argc,char **argv) {
    if(argc!=6 && argc!=7) return 2;
    int n=atoi(argv[1]),degree=atoi(argv[2]),slice=atoi(argv[3]),monitor=atoi(argv[4]),ring=atoi(argv[5]),concurrent=argc==7?atoi(argv[6]):0;
    if(n<2||degree<1||slice<0||(concurrent&&!monitor)) return 3;
    py_gc_init();py_gc_disable();
    PyObject *roots=py_list_new(0);
    if(ring) {
        for(int i=0;i<n;i++) {
            PyObject *a=py_list_new(0);
            if(!a)return 4;
            py_list_append(roots,a);py_decref(a);
        }
        for(int i=0;i<n;i++) {
            PyObject *a=py_list_get(roots,i),*b=py_list_get(roots,(i+1)%n);
            for(int j=0;j<degree;j++) py_list_append(a,b);
            py_decref(a);py_decref(b);
        }
    } else {
        for(int i=0;i<n;i++) {
            PyObject *a=py_list_new(0),*b=py_list_new(0);
            if(!a||!b) return 4;
            for(int j=0;j<degree;j++) {
                py_list_append(a,b);py_list_append(b,a);
            }
            py_list_append(roots,a);py_decref(a);py_decref(b);
        }
    }
    if(py_gc_collect()!=0) return 5;
    if(ring) {for(int i=0;i<n;i++) py_list_set(roots,i,py_None);}
    else {for(int i=1;i<n;i+=2) py_list_set(roots,i,py_None);}
    py_gc_set_threshold(1000000000,1000000000,1000000000);
    pcc_gc_backend0_full_set_concurrent(concurrent);
    pcc_gc_backend0_full_set_slice_us(slice);
    py_gc_enable();
    void *handle=0;
    if(monitor) {
        budget_cut=slice;
        if(pcc_thread_start(&handle,observer,0)!=0) return 6;
        while(!__atomic_load_n(&ready,__ATOMIC_ACQUIRE))pcc_thread_safepoint();
    }
    pcc_gc_metric_collection_stw_max_us=0;
    int64_t c0=pcc_gc_telemetry(119),sum0=pcc_gc_telemetry(120);
    int64_t slices0=pcc_gc_backend0_full_counter(1),cand0=pcc_gc_backend0_full_counter(2),worker0=pcc_gc_backend0_full_counter(4),cycles0=pcc_gc_backend0_full_counter(0);
    int64_t cpu0=cpu_us();
    if(cpu0<0)return 14;
    int64_t wall0=pcc_platform_monotonic_us(),steps=0,step_max=0,step_sum=0,young_sum=0,young_max=0,retired=0,pieces=0;
    if(!pcc_gc_backend0_full_begin())return 7;
    int64_t polls=0;
    while((pcc_gc_backend0_full_counter(3)!=0 ||
           (concurrent && (pcc_gc_backend0_full_counter(0)==cycles0 || retired<(ring?n:2*(n/2)))))
           && polls<100000000) {
        polls++;
        int64_t r=0;
        if(!concurrent||!pcc_gc_backend0_full_counter(5)) {
            int64_t t=pcc_platform_monotonic_us();
            if(pcc_gc_backend0_full_counter(3)!=0) r=pcc_gc_backend0_full_step();
            int64_t dt=pcc_platform_monotonic_us()-t;
            steps++;step_sum+=dt;if(dt>step_max)step_max=dt;
        } else pcc_thread_safepoint();
        if(r==2 || (concurrent&&__atomic_exchange_n(&pcc_gc_full_finished,0,__ATOMIC_ACQ_REL))) {
            __atomic_store_n(&pcc_gc_full_finished,0,__ATOMIC_RELEASE);
            pcc_gc_young_request_set(3);
            int64_t t=pcc_platform_monotonic_us();
            retired+=pcc_gc_collect(pcc_gc_backend0_full_counter(3)==0?2:0);
            int64_t dt=pcc_platform_monotonic_us()-t;
            young_sum+=dt;if(dt>young_max)young_max=dt;
            pieces++;
            pcc_gc_young_request_set(0);
        }
    }
    int64_t elapsed=pcc_platform_monotonic_us()-wall0;
    int64_t cpu=cpu_us()-cpu0;
    if(monitor) {
        __atomic_store_n(&done,1,__ATOMIC_RELEASE);
        if(pcc_thread_join(handle,0)!=0)return 9;
    }
    if(pcc_gc_backend0_full_counter(3)!=0||retired!=(ring?n:2*(n/2))) {
        fprintf(stderr,"phase=%ld retired=%ld expected=%d pieces=%ld\n",pcc_gc_backend0_full_counter(3),retired,ring?n:2*(n/2),pieces);
        return 10;
    }
    for(int i=0;!ring&&i<n;i+=2) {
        PyObject *a=py_list_get(roots,i);
        if(!a||py_list_len(a)!=degree) return 11;
        PyObject *b=py_list_get(a,0);
        if(!b||py_list_len(b)!=degree) return 12;
        PyObject *back=py_list_get(b,0);
        if(back!=a)return 13;
        py_decref(back);py_decref(b);py_decref(a);
    }
    printf("{\"ring\":%d,\"pairs\":%d,\"degree\":%d,\"budget_us\":%d,\"observer\":%d,\"concurrent\":%d,\"worker_batches\":%ld,\"steps\":%ld,\"slices\":%ld,\"work\":%ld,\"candidates\":%ld,\"retired\":%ld,\"pieces\":%ld,\"cycle_us\":%ld,\"cycle_cpu_us\":%ld,\"step_sum_us\":%ld,\"step_max_us\":%ld,\"young_sum_us\":%ld,\"young_max_us\":%ld,\"stw_count\":%ld,\"stw_sum_us\":%ld,\"stw_max_us\":%ld,\"observer_samples\":%ld,\"observer_max_us\":%ld,\"observer_sum_us\":%ld,\"observer_over\":%ld}\n",
        ring,n,degree,slice,monitor,concurrent,pcc_gc_backend0_full_counter(4)-worker0,steps,pcc_gc_backend0_full_counter(1)-slices0,pcc_gc_backend0_full_counter(6),pcc_gc_backend0_full_counter(2)-cand0,retired,pieces,elapsed,cpu,step_sum,step_max,young_sum,young_max,pcc_gc_telemetry(119)-c0,pcc_gc_telemetry(120)-sum0,pcc_gc_telemetry(121),observer_count,observer_max,observer_sum,observer_over);
    py_gc_disable();
    py_decref(roots);py_gc_collect();
    return 0;
}
