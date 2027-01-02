/* Cold namespace publication under contention. The baseline control only
 * compares returned address words; it never dereferences a stale candidate.
 * The repaired registry is additionally checked for identity and GC survival. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);

enum {WORKERS=8,ROUNDS=64};
static char names[ROUNDS][320];
static int arrived[ROUNDS];
static uintptr_t got[WORKERS][ROUNDS];
struct Job {int id,failed;};
static void *worker(void *arg) {
    struct Job *j=arg;
    for(int n=0;n<ROUNDS;n++){
        __atomic_fetch_add(&arrived[n],1,__ATOMIC_ACQ_REL);
        int64_t end=pcc_runtime_monotonic_us()+5000000;
        while(__atomic_load_n(&arrived[n],__ATOMIC_ACQUIRE)<WORKERS &&
                pcc_runtime_monotonic_us()<end)pcc_thread_safepoint_turn();
        if(__atomic_load_n(&arrived[n],__ATOMIC_ACQUIRE)<WORKERS){j->failed=1;return NULL;}
        PyObject *ns=py_module_attrs_dict(names[n],1);
        got[j->id][n]=(uintptr_t)ns;
        if(!ns||py_err_occurred())j->failed=1;
    }
    return NULL;
}
int main(void) {
    py_gc_init();py_gc_disable();pcc_gc_cycle_full_set_concurrent(0);
    for(int n=0;n<ROUNDS;n++){
        if(n<ROUNDS/2)snprintf(names[n],sizeof(names[n]),"gc_cold_module_%d",n);
        else {
            /* Beyond the name-entry length limit: registry lookup still
             * must select the same dictionary without the name cache. */
            for(int j=0;j<270;j++)names[n][j]='x';
            snprintf(names[n]+270,sizeof(names[n])-270,"_%d",n);
        }
    }
    struct Job jobs[WORKERS]={0};void *threads[WORKERS]={0};
    for(int i=0;i<WORKERS;i++){
        jobs[i].id=i;
        if(pcc_thread_start(&threads[i],worker,&jobs[i]))return 1;
    }
    for(int i=0;i<WORKERS;i++)if(pcc_thread_join(threads[i],NULL)||jobs[i].failed)return 2;
    int divergent=0;
    for(int n=0;n<ROUNDS;n++){
        uintptr_t selected=(uintptr_t)py_module_attrs_dict(names[n],0);
        int same=selected!=0;
        for(int i=0;i<WORKERS;i++)if(got[i][n]!=selected)same=0;
        if(!same)divergent++;
    }
#ifdef PCC_GC_REGISTRY_BASELINE
    printf("names=%d workers=%d divergent=%d\n",ROUNDS,WORKERS,divergent);
#else
    if(divergent)return 3;
    for(int n=0;n<ROUNDS;n++) {
        PyObject *value=py_int_from_i64(n+1);
        if(py_module_attr_set(names[n],"marker",value))return 4;
        py_decref(value);
    }
    py_gc_collect();
    for(int n=0;n<ROUNDS;n++){
        if((uintptr_t)py_module_attrs_dict(names[n],1)!=got[0][n])return 5;
        PyObject *value=py_module_attr_get(names[n],"marker");
        PyObject *expected=py_int_from_i64(n+1);
        if(!value||!py_obj_eq(value,expected))return 6;
        py_decref(value);py_decref(expected);
    }
    if(py_err_occurred())return 7;
    printf("names=%d workers=%d divergent=0 retained=64\n",ROUNDS,WORKERS);
#endif
    return 42;
}
