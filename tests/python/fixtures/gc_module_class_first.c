#include "py_internal.h"
#include <string.h>
#include <stdint.h>
#include <stdio.h>
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);
extern PyClassObject *pcc_runtime_module_class(void);
extern PyClassObject **pcc_class_list;
extern int64_t pcc_class_list_count;
static int module_classes(void) {
    int count=0;
    for(int64_t i=0;i<pcc_class_list_count;i++){
        PyClassObject *cls=pcc_class_list[i];
        if(cls->name && strcmp(cls->name,"module")==0)count++;
    }
    return count;
}
enum {WORKERS=8};
static int arrived;
static uintptr_t got[WORKERS];
struct Job {int id,failed;};
static void *worker(void *arg) {
    struct Job *j=arg;
    __atomic_fetch_add(&arrived,1,__ATOMIC_ACQ_REL);
    int64_t end=pcc_runtime_monotonic_us()+5000000;
    while(__atomic_load_n(&arrived,__ATOMIC_ACQUIRE)<WORKERS &&
            pcc_runtime_monotonic_us()<end)pcc_thread_safepoint_turn();
    if(__atomic_load_n(&arrived,__ATOMIC_ACQUIRE)<WORKERS){j->failed=1;return NULL;}
    PyClassObject *cls=pcc_runtime_module_class();
    got[j->id]=(uintptr_t)cls;
    if(!cls||py_err_occurred())j->failed=1;
    return NULL;
}
int main(void) {
    py_gc_init();py_gc_disable();pcc_gc_cycle_full_set_concurrent(0);
    struct Job jobs[WORKERS]={0};void *threads[WORKERS]={0};
    for(int i=0;i<WORKERS;i++){
        jobs[i].id=i;
        if(pcc_thread_start(&threads[i],worker,&jobs[i]))return 1;
    }
    for(int i=0;i<WORKERS;i++)if(pcc_thread_join(threads[i],NULL)||jobs[i].failed)return 2;
    uintptr_t selected=(uintptr_t)pcc_runtime_module_class();
    int divergent=0;
    for(int i=0;i<WORKERS;i++)if(got[i]!=selected)divergent++;
#ifdef PCC_MODULE_CLASS_BASELINE
    printf("workers=%d divergent=%d roster=%d\n",WORKERS,divergent,module_classes());
#else
    if(divergent||module_classes()!=1)return 3;
    py_gc_collect();
    if((uintptr_t)pcc_runtime_module_class()!=selected)return 4;
    PyObject *module=py_instance_new((PyClassObject *)selected);
    if(!module||!py_isinstance(module,(PyClassObject *)selected))return 5;
    py_decref(module);
    py_gc_collect();
    if((uintptr_t)pcc_runtime_module_class()!=selected||module_classes()!=1||py_err_occurred())return 6;
    printf("workers=%d divergent=0 retained=1 roster=1\n",WORKERS);
#endif
    return 42;
}
