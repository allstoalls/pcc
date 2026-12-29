"""Check every live object in the actual stopped-world full view, then collect."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern void py_gc_track(PyObject *);
extern void py_gc_untrack(PyObject *);
extern int64_t pcc_allocator_object_cells_enumerate(PyObject **, int64_t, int64_t);
extern int64_t pcc_gc_managed_pointer_index_enumerate(PyObject **, int64_t, int64_t);
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern void *py_gc_index_find(PyObject *);
extern int64_t pcc_gc_tracked_materialize(void);
extern void pcc_gc_tracked_dematerialize(int64_t);
extern int32_t pcc_gc_tracking_materialized;
extern int32_t pcc_gc_tracking_flag_mode;
typedef struct Node {
    PyObject *object;
    int64_t refs;
    int32_t reachable;
    int32_t shard;
    struct Node *prev;
    struct Node *next;
} Node;
extern Node *py_gc_head;
#define CAP 8192
#define TRACKED 2
static PyObject *rows[CAP];
static PyObject *unique[CAP];
static Node *nodes[CAP];
static int64_t size;
static int64_t small_count, large_count;

static int flagged(PyObject *o) { return (*(int32_t *)((char *)o+12) & TRACKED) != 0; }

static int inspect(PyObject **roots, PyObject *cycle) {
    if (!pcc_thread_owns_stopped_world() || !pcc_gc_tracking_flag_mode ||
        pcc_gc_tracking_materialized || py_gc_head) return 10;
    small_count=pcc_allocator_object_cells_enumerate(0,0,TRACKED);
    large_count=pcc_gc_managed_pointer_index_enumerate(0,0,TRACKED);
    if (small_count<3 || large_count<1 || small_count+large_count>CAP) return 11;
    if (pcc_allocator_object_cells_enumerate(rows,small_count,TRACKED)!=small_count ||
        pcc_gc_managed_pointer_index_enumerate(rows+small_count,large_count,TRACKED)!=large_count) return 12;
    int small_seen=0, large_seen=0, cycle_seen=0;
    for(int64_t i=0;i<small_count+large_count;++i) {
        PyObject *q=rows[i];
        if(!q || !flagged(q) || py_gc_index_find(q) || q==roots[3] || q==roots[4]) return 13;
        if(i<small_count && q==roots[0]) ++small_seen;
        if(i>=small_count && q==roots[2]) ++large_seen;
        if(q==cycle) ++cycle_seen;
        int found=0;
        for(int64_t j=0;j<size;++j) if(unique[j]==q) found=1;
        if(!found) unique[size++]=q;
    }
    if(small_seen!=1 || large_seen!=1 || cycle_seen!=1) return 14;
    int64_t added=pcc_gc_tracked_materialize();
    if(added<0) return 15;
    int status=0;
    if(added!=size || !pcc_gc_tracking_materialized) status=16;
    Node *prev=0, *node=py_gc_head;
    for(int64_t i=size; !status && i>0; --i) {
        if(!node || node->prev!=prev || node->object!=unique[i-1] || node->refs || node->reachable ||
           py_gc_index_find(node->object)!=node) { status=17; break; }
        for(int64_t j=0;j<size;++j) if((void*)node==(void*)unique[j]) status=18;
        for(int64_t j=i;j<size;++j) if(node==nodes[j]) status=19;
        nodes[i-1]=node;
        prev=node;
        node=node->next;
    }
    if(!status && (node || py_gc_index_find(roots[3]) || py_gc_index_find(roots[4]))) status=20;
    pcc_gc_tracked_dematerialize(1);
    if(!status && (pcc_gc_tracking_materialized || py_gc_head)) status=21;
    for(int64_t i=0;!status && i<size;++i) if(py_gc_index_find(unique[i]) || !flagged(unique[i])) status=22;
    return status;
}
int main(void) {
    py_gc_init(); py_gc_disable();
    int32_t map=6;
    PyObject *roots[6]={0,0,0,0,0,0};
    pcc_gc_frame_enter(&map,roots);
    pcc_gc_store_root_take(&roots[0],py_list_new(0));
    pcc_gc_store_root_take(&roots[1],py_dict_new());
    pcc_gc_store_root_take(&roots[2],py_tuple_new(4096));
    pcc_gc_store_root_take(&roots[3],py_tuple_new(3));
    pcc_gc_store_root_take(&roots[4],py_str_new("leaf",4));
    pcc_gc_store_root_take(&roots[5],py_list_new(0));
    for(int i=0;i<6;++i) if(!roots[i]) return 2;
    for(int i=0;i<4096;++i) py_tuple_set_item(roots[2],i,py_int_from_i64(i));
    py_gc_track(roots[0]); py_gc_track(roots[1]); py_gc_track(roots[2]);
    py_gc_track(roots[3]); py_gc_untrack(roots[3]);
    py_list_append(roots[0],roots[0]);
    py_list_append(roots[5],roots[5]);
    PyObject *cycle=roots[5];
    pcc_gc_store_root(&roots[5],0);
    if(py_err_occurred() || pcc_stop_the_world()!=0) return 3;
    pcc_py_gc_minor_graph_lock(); pcc_gc_default_table_lock();
    int status=inspect(roots,cycle);
    pcc_gc_default_table_unlock(); pcc_py_gc_minor_graph_unlock();
    if(pcc_resume_world()!=0) return 4;
    if(status) return status;
    int64_t reclaimed=py_gc_collect();
    if(reclaimed<1 || !py_gc_is_tracked(roots[0]) || py_err_occurred()) return 23;
    PyObject *value=py_list_get(roots[0],0);
    if(value!=roots[0]) return 24;
    py_decref(value);
    printf("full-census %lld %lld %lld reclaimed %lld\n",(long long)small_count,
           (long long)large_count,(long long)size,(long long)reclaimed);
    for(int i=0;i<6;++i) pcc_gc_store_root(&roots[i],0);
    pcc_gc_frame_leave(roots);
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_full_census_roster_and_collection(tmp_path, pcc_runtime_archive):
    result = run_witness(tmp_path, "full-census-bridge", SOURCE, pcc_runtime_archive)
    kind, small, large, unique, action, reclaimed = result.decode().split()
    assert (kind, action) == ("full-census", "reclaimed")
    assert int(small) >= 3 and int(large) >= 1 and int(reclaimed) >= 1
    assert 4 <= int(unique) <= int(small) + int(large)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_materialized_census_enters_whole_mark(tmp_path, pcc_runtime_archive):
    # Run the production whole-heap marker on the same observed, held view
    # before releasing any node. Check that only scratch state changes and
    # that the rooted objects and the isolated cycle have the right verdict.
    declaration = "extern int64_t pcc_gc_tracked_materialize(void);"
    release = "    pcc_gc_tracked_dematerialize(1);"
    assert SOURCE.count(declaration) == SOURCE.count(release) == 1
    program = SOURCE.replace(declaration, declaration +
        "\nextern void pcc_gc_backend0_recompute_reachability(void);").replace(release, r'''
    if(!status) {
        pcc_gc_backend0_recompute_reachability();
        Node *last=0, *current=py_gc_head;
        for(int64_t i=size;i>0;--i) {
            if(!current || current!=nodes[i-1] || current->prev!=last ||
               current->object!=unique[i-1] || py_gc_index_find(current->object)!=current) {
                status=25; break;
            }
            if(current->object==cycle && (current->reachable&1)) status=26;
            for(int r=0;r<3;++r)
                if(current->object==roots[r] && !(current->reachable&1)) status=27;
            last=current;
            current=current->next;
        }
        if(current && !status) status=28;
    }
''' + release)
    result = run_witness(tmp_path, "full-census-whole-mark", program, pcc_runtime_archive)
    kind, small, large, unique, action, reclaimed = result.decode().split()
    assert (kind, action) == ("full-census", "reclaimed")
    assert int(small) >= 3 and int(large) >= 1 and int(reclaimed) >= 1
    assert 4 <= int(unique) <= int(small) + int(large)
