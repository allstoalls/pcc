/* Actual owned GC0 runtime call ownership, callback order and revalidation.
 * No event-model instrumentation in the runtime. Covers one collector-owned
 * table acquisition, including nested world-stop depths. An externally
 * held recursive table/view is outside this witness's contract. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern void py_class_add_method(PyClassObject *, const char *, PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);
extern int64_t pcc_thread_world_stop_epoch_held(void);
extern int64_t pcc_gc_tracked_table_owned_by_current(void);

static PyObject *early, *late, *created, *saved;
static int mode, resurrect, weak_count, final_count, sequence, broken, table_seen;
static int fail(int code) {
    fprintf(stderr, "schedule-check=%d mode=%d\n", code, mode);
    return code;
}
static int check_ref(PyObject *wr, PyObject *wanted) {
    PyObject *got = py_weakref_call(wr);
    int ok = got == wanted;
    if (got) py_decref(got);
    return ok;
}
static void observe(int event) {
    int64_t holds_world = pcc_thread_owns_stopped_world();
    int64_t holds_table = pcc_gc_tracked_table_owned_by_current();
    int64_t epoch = pcc_thread_world_stop_epoch_held();
    int64_t no_park = pcc_thread_no_park_depth();
    printf("callback mode=%d event=%d world=%lld table=%lld epoch=%lld no_park=%lld\n",
           mode,event,(long long)holds_world,(long long)holds_table,(long long)epoch,(long long)no_park);
    fflush(stdout);
    if (holds_world || epoch >= 0) broken=1;
    if (holds_table) table_seen=1;
    if (py_gc_collect() != 0) broken=1; /* actual same-thread reentry */
}
static PyObject *weak_callback(PyObject *captures, PyObject *args) {
    (void)captures;
    PyObject *wr = py_tuple_get(args,0);
    if (wr != early || !check_ref(wr,py_None) || sequence != 0) broken=1;
    if(wr) py_decref(wr);
    sequence=1;
    weak_count++;
    observe(1);
    return py_None;
}
static PyObject *finalize(PyObject *self) {
    if (sequence != ((mode & 1) ? 1 : 0) || !check_ref(late,self)) broken=1;
    sequence=2;
    final_count++;
    observe(2);
    created=py_weakref_new(self,0);
    if (!created || !check_ref(created,self)) broken=1;
    if(resurrect) { py_incref(self); saved=self; }
    return py_None;
}
static int one(int kind, int keep, int depth) {
    mode=kind;
    resurrect=keep;
    weak_count=final_count=sequence=broken=table_seen=0;
    early=late=created=saved=0;
    const char *fields[1]={"self"};
    PyClassObject *cls=py_class_new("ScheduleWitness",0,0,fields,1);
    if(!cls) return fail(2);
    if(kind & 2) py_class_add_method(cls,"__del__",(PyObject *)(uintptr_t)finalize);
    PyObject *item=py_instance_new(cls);
    if(!item) return fail(3);
    py_instance_set_field((PyInstanceObject *)item,0,item);
    late=py_weakref_new(item,0);
    if(!late) return fail(4);
    if(kind & 1) {
        PyObject *captures=py_tuple_new(0);
        PyObject *cb=py_func_new((void *)weak_callback,captures);
        py_decref(captures);
        if(!cb) return fail(5);
        early=py_weakref_new(item,cb);
        py_decref(cb);
        if(!early) return fail(6);
    }
    if(pcc_gc_tracked_table_owned_by_current() || pcc_thread_owns_stopped_world()) return fail(7);
    for(int i=0;i<depth;i++) if(pcc_stop_the_world()!=0) return fail(8);
    int64_t before=pcc_thread_world_stop_epoch_held();
    py_decref(item);
    int64_t removed=py_gc_collect();
    int64_t after=pcc_thread_world_stop_epoch_held();
    printf("returned mode=%d keep=%d depth=%d outer_table=0 removed=%lld before=%lld after=%lld table=%lld\n",
           mode,keep,depth,(long long)removed,(long long)before,(long long)after,
           (long long)pcc_gc_tracked_table_owned_by_current());
    fflush(stdout);
    if(pcc_gc_tracked_table_owned_by_current()) return fail(12);
    if((depth>0)!=(pcc_thread_owns_stopped_world()!=0)) return fail(13);
    if(depth>0 && (kind==0 ? before!=after : before==after)) return fail(14);
    for(int i=0;i<depth;i++) {
        if(!pcc_thread_owns_stopped_world() || pcc_resume_world()!=0) return fail(15);
    }
    if(pcc_thread_owns_stopped_world() || pcc_gc_tracked_table_owned_by_current()) return fail(16);
    if(weak_count!=((kind&1)!=0) || final_count!=((kind&2)!=0) || broken) return fail(17);
    if(early && !check_ref(early,py_None)) return fail(18);
    if(keep) {
        if(removed!=0 || !saved || !check_ref(late,saved) || !created ||
          !check_ref(created,saved)) return fail(19);
        PyObject *rescue=saved; saved=0; py_decref(rescue);
        if(py_gc_collect()!=1 || !check_ref(late,py_None) || !check_ref(created,py_None) ||
           weak_count!=((kind&1)!=0) || final_count!=1) return fail(20);
    } else {
        if(removed!=1 || saved || !check_ref(late,py_None) ||
           ((kind&2)!=0 && (!created || !check_ref(created,py_None)))) return fail(21);
    }
    if(early) py_decref(early);
    if(created) py_decref(created);
    py_decref(late);
    py_decref((PyObject *)cls);
    if(py_err_occurred()) return fail(22);
    if(table_seen) {
        fprintf(stderr,"CALLBACK_TABLE_RETAINED\n");
        return 23;
    }
    return 0;
}
int main(void) {
    py_gc_disable();
    if(!pcc_threads_enabled()) return fail(24);
    for(int depth=0; depth<3; depth++) {
        for(int k=0; k<4; k++) {
            int rc=one(k,k==3,depth);
            if(rc) return rc;
        }
    }
    puts("FINALIZATION_SCHEDULE_NATIVE_OK");
    return 0;
}
