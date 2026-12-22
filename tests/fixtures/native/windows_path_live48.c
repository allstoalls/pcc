#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

extern int64_t pcc_gc_live_48_header_snapshot(int64_t, int64_t);
extern int64_t pcc_gc_live_managed_size_snapshot(int64_t, int64_t);
extern int64_t pcc_allocator_live_requested_bytes(void);
extern int64_t pcc_allocator_live_usable_bytes(void);
extern PyObject *py_os_path_join(PyObject *);

#define ROWS 38
#define WORDS (ROWS*8)
#define OLDWORDS (37*4)

static int sample(int64_t *out) {
    int64_t sizes[OLDWORDS];
    int64_t req=pcc_allocator_live_requested_bytes();
    int64_t usable=pcc_allocator_live_usable_bytes();
    if (pcc_stop_the_world()!=0) return 0;
    int ok=pcc_gc_live_48_header_snapshot((int64_t)(uintptr_t)out,WORDS*8)==0
        && pcc_gc_live_managed_size_snapshot((int64_t)(uintptr_t)sizes,OLDWORDS*8)==0
        && pcc_thread_owns_stopped_world();
    pcc_resume_world();
    if (!ok || req!=pcc_allocator_live_requested_bytes()
            || usable!=pcc_allocator_live_usable_bytes()) return 0;
    int64_t count=0, requested=0;
    for (int i=0;i<ROWS;i++) {
        int64_t *b=out+i*8;
        count+=b[0]; requested+=b[1];
        for (int j=2;j<8;j++) if (b[j]<0 || b[j]>b[0]) return 0;
        if (i!=37 && b[0]!=b[3]+b[4]-b[5]+b[6]+b[7]) return 0;
    }
    return count==sizes[2*4] && requested==sizes[2*4+1];
}

/* variant 1 holds an int, which os.path.join refuses with a TypeError. */
static int churn(PyObject **roots,int n,const char *expected,int variant) {
    for(int i=0;i<n;i++) {
        roots[1]=py_os_path_join(roots[0]);
        if (expected==NULL) {
            if (roots[1] || (variant==1 && !py_err_occurred())) return 0;
            py_clear_exception();
        } else {
            if (!roots[1] || py_err_occurred() ||
                    strcmp(py_str_utf8(roots[1]),expected)!=0) return 0;
            pcc_gc_store_root(&roots[1],NULL);
        }
    }
    return 1;
}

static int same_rows(int64_t *before,int64_t *middle,int64_t *after) {
    int same=1;
    for(int i=0;i<WORDS;i++) if(before[i]!=middle[i] || middle[i]!=after[i]) {
        printf("LIVE48_DELTA row=%d field=%d before=%lld middle=%lld after=%lld\n",
               i/8,i%8,(long long)before[i],(long long)middle[i],(long long)after[i]);
        same=0;
    }
    return same;
}

static int make_parts(PyObject **roots,int variant) {
    const char *parts[3]={"root","pcc","driver"};
    roots[0]=py_tuple_new(3);
    if(!roots[0]) return 0;
    for(int i=0;i<3;i++) {
        if(i==1 && variant==2) {
            py_tuple_set_item(roots[0],i,NULL);
            continue;
        }
        roots[1]=(i==1 && variant==1)?py_int_from_i64(42):py_str_new(parts[i],(int64_t)strlen(parts[i]));
        if(!roots[1]) return 0;
        py_tuple_set_item(roots[0],i,roots[1]);
        pcc_gc_store_root(&roots[1],NULL);
    }
    return 1;
}

/* Inspect only the held tuple member's own header, with an acquired
   temporary reference. This catches a retain leak on an already-live
   input that allocation population alone cannot see. */
static int64_t held_rc(PyObject *obj) {
    if (!obj || ((uintptr_t)obj&1)) return -1;
    return ((PyObjectHeader*)obj)->refcount;
}

static void input_rc(PyObject *parts,int64_t *out) {
    for(int i=0;i<3;i++) {
        PyObject *item=py_tuple_get(parts,i);
        out[i]=held_rc(item);
        py_decref(item);
    }
}

static int env_churn(PyObject **roots,int n) {
    for(int i=0;i<n;i++) {
        py_os_putenv(roots[0],roots[1]);
        roots[2]=py_os_getenv(roots[0],NULL);
        if (py_err_occurred() || !roots[2] ||
            strcmp(py_str_utf8(roots[2]),"42")!=0) return 0;
        pcc_gc_store_root(&roots[2],NULL);
        py_os_unsetenv(roots[0]);
        roots[2]=py_os_getenv(roots[0],NULL);
        if (py_err_occurred() || roots[2]) return 0;
    }
    return 1;
}

int main(int argc,char **argv) {
    if(argc!=2) return 1;
    PyObject *roots[3]={NULL,NULL,NULL};
    int32_t map[1]={3};
    int64_t before[WORDS],middle[WORDS],after[WORDS];
    pcc_gc_frame_enter(map,roots);
    const char *expected[3]={argv[1],NULL,NULL};
    int64_t bad=pcc_gc_telemetry(PCC_GC_COUNTER_UNMANAGED_REFCOUNT_OPS);
    int64_t doubles=pcc_gc_telemetry(PCC_GC_COUNTER_ALLOCATOR_DOUBLE_FREES);
    for(int variant=0;variant<3;variant++) {
        if(!make_parts(roots,variant)) return 2+variant;
        if(!churn(roots,64,expected[variant],variant) || !sample(before)) return 5+variant;
        int64_t initial_rc[3],final_rc[3];
        input_rc(roots[0],initial_rc);
        if(!churn(roots,1024,expected[variant],variant) || !sample(middle)) return 8+variant;
        if(!churn(roots,4096,expected[variant],variant) || !sample(after)) return 11+variant;
        /* No collect/trim or reset between samples. */
        if(!same_rows(before,middle,after)) return 14+variant;
        input_rc(roots[0],final_rc);
        for(int i=0;i<3;i++) if(initial_rc[i]!=final_rc[i]) return 23+variant;
        pcc_gc_store_root(&roots[0],NULL);
    }
    roots[0]=py_str_new("PCC_LIVE48_PATH_WITNESS",(int64_t)strlen("PCC_LIVE48_PATH_WITNESS"));
    roots[1]=py_int_from_i64(42);
    if(!roots[0] || !roots[1]) return 17;
    if(!env_churn(roots,64) || !sample(before)) return 18;
    int64_t initial_key_rc=held_rc(roots[0]);
    if(!env_churn(roots,1024) || !sample(middle)) return 19;
    if(!env_churn(roots,4096) || !sample(after)) return 20;
    if(!same_rows(before,middle,after)) return 21;
    if(initial_key_rc!=held_rc(roots[0])) return 26;
    pcc_gc_store_root(&roots[1],NULL);
    pcc_gc_store_root(&roots[0],NULL);
    pcc_gc_frame_leave(roots);
    if(pcc_gc_telemetry(PCC_GC_COUNTER_UNMANAGED_REFCOUNT_OPS)!=bad ||
       pcc_gc_telemetry(PCC_GC_COUNTER_ALLOCATOR_DOUBLE_FREES)!=doubles) return 22;
    puts("LIVE48_PATH_CHURN_OK");
    return 0;
}
