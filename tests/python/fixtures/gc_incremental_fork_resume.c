/* Resume the inherited incremental collector on ordinary fork, with
   no in-flight exact-collection callback. Each process owns its copy. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

extern int64_t pcc_posix_fork(void);
extern int64_t pcc_posix_call_blocking(int64_t,int64_t,int64_t,int64_t,int64_t,int64_t,int64_t);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern void pcc_gc_young_request_set(int64_t);
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);

static int finish(int phase, PyObject *root, PyObject *weak_live, PyObject *weak_dead,
                  int64_t completed, int64_t before, const char *who) {
    if (pcc_gc_backend0_full_counter(3)!=phase ||
        pcc_gc_backend0_full_counter(6)!=before ||
        pcc_gc_backend0_full_counter(5)!=0) return 10;
    for (int i=0;i<20000 && pcc_gc_backend0_full_counter(3);++i)
        pcc_gc_backend0_full_step();
    if (pcc_gc_backend0_full_counter(3) ||
        pcc_gc_backend0_full_counter(0)!=completed+1 ||
        pcc_gc_backend0_full_counter(2)!=1) return 11;
    pcc_gc_young_request_set(1);
    int64_t reclaimed=pcc_gc_collect(0);
    int64_t again=pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    if (reclaimed!=1 || again!=0) return 12;
    PyObject *live=py_weakref_call(weak_live);
    PyObject *dead=py_weakref_call(weak_dead);
    PyObject *item=py_list_get(root,32767);
    if (live==py_None || dead!=py_None || item!=live ||
        py_list_len(root)!=36864 || py_err_occurred()) return 13;
    py_decref(item); py_decref(live); py_decref(dead);
    printf("%s phase=%d completed=1 reclaimed=1 repeated=0 rooted=36864\n", who,phase);
    return 0;
}
int main(int argc,char **argv) {
    if(argc!=2 || !pcc_threads_enabled()) return 1;
    int phase=atoi(argv[1]);
    if(phase<1 || phase>3) return 2;
    py_gc_init(); py_gc_disable();
    py_gc_set_threshold(1000000,1000000,1000000);
    const char *fields[1]={"self"};
    PyClassObject *cls=py_class_new("ForkResume",0,0,fields,1);
    PyObject *root=py_list_new(0);
    PyObject *live=py_instance_new(cls), *dead=py_instance_new(cls);
    if(!cls || !root || !live || !dead)return 3;
    py_instance_set_field((PyInstanceObject*)live,0,live);
    py_instance_set_field((PyInstanceObject*)dead,0,dead);
    PyObject *wl=py_weakref_new(live,0),*wd=py_weakref_new(dead,0);
    if(!wl||!wd)return 3;
    for(int i=0;i<32768;++i)py_list_append(root,live);
    for(int i=0;i<4096;++i) {
        PyObject *child=py_list_new(0);
        if(!child)return 3;
        py_list_append(root,child);
        py_decref(child);
    }
    if(py_gc_collect())return 4;
    py_decref(live); py_decref(dead);
    pcc_gc_backend0_full_set_concurrent(0);
    pcc_gc_backend0_full_set_slice_us(0);
    py_gc_enable();
    int64_t completed=pcc_gc_backend0_full_counter(0);
    if(!pcc_gc_backend0_full_begin())return 5;
    for(int i=0;i<20000 && pcc_gc_backend0_full_counter(3)<phase;++i)
        pcc_gc_backend0_full_step();
    if(pcc_gc_backend0_full_counter(3)!=phase)return 6;
    /* Take one complete bounded slice in the selected phase. */
    pcc_gc_backend0_full_step();
    if(pcc_gc_backend0_full_counter(3)!=phase)return 7;
    int64_t work=pcc_gc_backend0_full_counter(6);
    int64_t child=pcc_posix_fork();
    if(child<0)return 8;
    if(child==0)return finish(phase,root,wl,wd,completed,work,"child");
    int status=-1;
    int64_t waited=pcc_posix_call_blocking(61,child,(int64_t)(intptr_t)&status,0,0,0,0);
    if(waited!=child||status){printf("child status=%d\n",status);return 9;}
    return finish(phase,root,wl,wd,completed,work,"parent");
}
