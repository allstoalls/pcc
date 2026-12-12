/* Native observer of the public owning ABI on the actual shared runtime.
 * Export spellings are supplied by the Java compiler, not a JVM or host C compiler. */
#include "pcc_shared_managed.h"
extern int64_t pcc_gc_scheduler_root_count(void);
extern int NOMINAL_RUN(void);
extern pcc_rt_managed_handle *NOMINAL_FRESH(void);
extern pcc_rt_managed_handle *NOMINAL_ALIAS(pcc_rt_managed_handle *);
extern pcc_rt_managed_handle *NOMINAL_LEAF(int);

int main(void) {
    pcc_rt_managed_handle *parent = 0, *left = 0, *right = 0, *leaf = 0;
    int64_t roots, static_roots;
    int i;
    /* The fresh child has no root registration except the parent edge by
     * the time the Java constructor returns. Trigger real GC before reading. */
    roots = pcc_gc_scheduler_root_count();
    for (i=0; i<4; i++) {
        parent = NOMINAL_FRESH();
        if (!parent || pcc_gc_scheduler_root_count() != roots+1) return 1;
        if (pcc_rt_managed_collect() < 0) return 2;
        if (pcc_rt_managed_ref_load(parent,0,&left) || !left) return 3;
        if (pcc_rt_managed_ref_load(parent,1,&right) || right) return 4;
        if (pcc_gc_scheduler_root_count() != roots+2) return 5;
        if (pcc_rt_managed_payload_size(left) != 4 || *(int *)pcc_rt_managed_data(left) != 42) return 6;
        pcc_rt_managed_drop(parent); parent=0;
        if (pcc_rt_managed_collect() < 0) return 7;
        if (*(int *)pcc_rt_managed_data(left) != 42) return 8;
        pcc_rt_managed_drop(left); left=0;
        if (pcc_gc_scheduler_root_count() != roots) return 9;

        leaf = NOMINAL_LEAF(137);
        if (!leaf || pcc_gc_scheduler_root_count() != roots+1) return 10;
        parent = NOMINAL_ALIAS(leaf);
        if (!parent || pcc_gc_scheduler_root_count() != roots+2) return 11;
        pcc_rt_managed_drop(leaf); leaf=0;
        if (pcc_rt_managed_collect() < 0) return 12;
        if (pcc_rt_managed_ref_load(parent,0,&left) || !left) return 13;
        if (pcc_rt_managed_ref_load(parent,1,&right) || !right) return 14;
        if (left==right || !pcc_rt_managed_identity_equal(left,right)) return 15;
        if (pcc_gc_scheduler_root_count() != roots+3) return 16;
        pcc_rt_managed_drop(parent); parent=0;
        pcc_rt_managed_drop(left); left=0;
        if (pcc_rt_managed_collect() < 0) return 17;
        if (*(int *)pcc_rt_managed_data(right) != 137) return 18;
        pcc_rt_managed_drop(right); right=0;
        if (pcc_gc_scheduler_root_count() != roots) return 19;
    }
    if (NOMINAL_RUN()!=42) return 20;
    static_roots = pcc_gc_scheduler_root_count();
    if (static_roots != roots+2) return 21;
    for (i=0;i<4;i++) {
        if (pcc_rt_managed_collect()<0 || NOMINAL_RUN()!=42) return 22;
        if (pcc_gc_scheduler_root_count()!=static_roots) return 23;
    }
    return 0;
}
