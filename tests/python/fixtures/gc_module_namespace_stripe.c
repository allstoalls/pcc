/* A loaded module's namespace identity check and ownership exchange.
 * The lock observation is a read-only completed-module execution; no
 * concurrent namespace writes are attempted by this fixture. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern PyClassObject *pcc_runtime_module_class(void);
extern PyObject *py_instance_new(PyClassObject *);
extern void pcc_container_lock(PyObject *);
extern void pcc_container_unlock(PyObject *);
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_gc_cycle_full_set_concurrent(int64_t);

static const char *name="gc_namespace_control";
static int runs;
static void init(void) {
    PyObject *value=py_int_from_i64(++runs);
    py_module_attr_set(name,"run",value);
    py_decref(value);
}
struct Job { PyObject *module; int ready,go,entered,done; int64_t status; };
static void *worker(void *arg) {
    struct Job *job=arg;
    __atomic_store_n(&job->ready,1,__ATOMIC_RELEASE);
    while(!__atomic_load_n(&job->go,__ATOMIC_ACQUIRE))pcc_thread_safepoint_turn();
    __atomic_store_n(&job->entered,1,__ATOMIC_RELEASE);
    job->status=py_linked_module_exec(name,job->module,0);
    __atomic_store_n(&job->done,1,__ATOMIC_RELEASE);
    return NULL;
}
static int wait_word(int *word,int64_t window) {
    int64_t end=pcc_runtime_monotonic_us()+window;
    while(!__atomic_load_n(word,__ATOMIC_ACQUIRE)&&pcc_runtime_monotonic_us()<end)
        pcc_thread_safepoint_turn();
    return __atomic_load_n(word,__ATOMIC_ACQUIRE);
}
static int matches(PyObject *module,const char *field,int64_t expected) {
    PyObject *got=py_obj_getattr(module,field);
    PyObject *want=py_int_from_i64(expected);
    int ok=got&&py_obj_eq(got,want);
    py_decref(want);py_decref(got);
    return ok;
}
int main(void) {
    py_gc_init();py_gc_disable();
    pcc_gc_cycle_full_set_concurrent(0);
    PyObject *roots[5]={0};int32_t map=5;
    pcc_gc_frame_enter(&map,roots);
    if(py_compiled_module_register_init(name,(void*)init))return 1;
    roots[0]=py_linked_module_import(name);
    if(!roots[0]||runs!=1||!matches(roots[0],"run",1)||py_err_occurred())return 2;
    struct Job job={.module=roots[0]};
    void *thread=NULL;
    if(pcc_thread_start(&thread,worker,&job)||!wait_word(&job.ready,3000000))return 3;
    pcc_container_lock(roots[0]);
    __atomic_store_n(&job.go,1,__ATOMIC_RELEASE);
    int entered=wait_word(&job.entered,3000000);
    int premature=entered?wait_word(&job.done,100000):0;
    pcc_container_unlock(roots[0]);
    if(pcc_thread_join(thread,NULL)||!entered||job.status||runs!=1)return 4;
#ifdef PCC_GC_MODULE_BASELINE
    if(!premature)return 5;
#else
    if(premature)return 5;
#endif
    /* A new module instance adopts the linked namespace. The retained old
     * module keeps a copy while its globals name now belongs to the new one. */
    roots[1]=py_instance_new(pcc_runtime_module_class());
    if(!roots[1])return 6;
    roots[2]=py_int_from_i64(99);
    if(py_obj_setattr(roots[1],"own",roots[2])||py_err_occurred())return 7;
    if(py_linked_module_exec(name,roots[1],1)||runs!=2||py_err_occurred())return 8;
    py_gc_collect();
    if(!matches(roots[0],"run",1)||!matches(roots[1],"run",2)||
       !matches(roots[1],"own",99)||py_err_occurred())return 9;
    printf("module read premature=%d; former=1, current=2, adopted=99\n",premature);
    pcc_gc_frame_leave(roots);
    return 42;
}
