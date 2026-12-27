"""Real pooled duplicate materialization under the stopped-world table lock."""
import re

import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_primary_side_index_proof_native import SOURCE

POOL_CHECK = r'''
extern int64_t pcc_gc_materialize_one(PyObject *);
extern int64_t pcc_gc_tracked_node_pool_cached_count(void);
extern void pcc_gc_tracked_node_pool_drain(void);
extern int64_t pcc_gc_tracked_shard_index(PyObject *);
extern void *pcc_gc_tracked_shard_address(int64_t);
extern void *py_gc_head;

static int check_pooled_duplicate(PyObject *obj, void *existing, void *side) {
    int64_t dest = pcc_gc_tracked_shard_index(obj);
    if (dest < 0 || dest >= 32) return 0;
    void *view_head = py_gc_head;
    void *prev = *(void **)((char *)existing + 24);
    void *next = *(void **)((char *)existing + 32);
    int64_t tracked = py_gc_get_count(0);
    int64_t total = pcc_gc_tracked_node_pool_cached_count();
    /* A duplicate with an empty pool creates and recycles a private node. */
    if (!total) {
        if (pcc_gc_materialize_one(obj) != 0) return 0;
        total = pcc_gc_tracked_node_pool_cached_count();
        if (total != 1) return 0;
    }
    if (total <= 0 || total > 4096) return 0;
    int32_t counts[32];
    void *heads[32];
    int64_t donor = -1;
    int64_t sum = 0;
    for (int64_t probe = 0; probe < 32; ++probe) {
        int64_t i = (dest + probe) & 31;
        char *shard = (char *)pcc_gc_tracked_shard_address(i);
        counts[i] = *(int32_t *)(shard + 24);
        heads[i] = *(void **)(shard + 16);
        if (counts[i] < 0 || ((counts[i] == 0) != (heads[i] == 0))) return 0;
        sum += counts[i];
        if (donor < 0 && heads[i]) donor = i;
    }
    if (donor < 0 || sum != total || heads[donor] == existing) return 0;
    void *candidate = heads[donor];
    void *following = *(void **)((char *)candidate + 32);
    if (pcc_gc_materialize_one(obj) != 0 ||
        pcc_gc_tracked_node_pool_cached_count() != total ||
        py_gc_get_count(0) != tracked || py_gc_head != view_head ||
        py_gc_index_find(obj) != existing ||
        pcc_allocator_object_side_slot(obj, 0) != side ||
        *(void **)side != existing ||
        *(void **)((char *)existing + 24) != prev ||
        *(void **)((char *)existing + 32) != next) return 0;
    for (int64_t i = 0; i < 32; ++i) {
        char *shard = (char *)pcc_gc_tracked_shard_address(i);
        int32_t expected = counts[i] - (i == donor) + (i == dest);
        void *head = i == dest ? candidate : i == donor ? following : heads[i];
        if (*(int32_t *)(shard + 24) != expected ||
            *(void **)(shard + 16) != head) return 0;
    }
    if (!(*(void **)candidate == 0 &&
        *(void **)((char *)candidate + 24) == 0 &&
        *(int32_t *)((char *)candidate + 20) == dest &&
        *(void **)((char *)candidate + 32) ==
            (donor == dest ? following : heads[dest]))) return 0;
    printf("pool-donor-%lld-dest-%lld\n", (long long)donor, (long long)dest);
    return 1;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
@pytest.mark.parametrize("drain", [False, True], ids=["original", "empty"])
def test_real_duplicate_recycles_private_pooled_node(tmp_path, pcc_runtime_archive, drain):
    entry = "static PyObject *entry("
    release = "\nrelease_view:"
    assert SOURCE.count(entry) == SOURCE.count(release) == 1
    setup = """
    /* Drain the private spare nodes, never the indexed live nodes. The
       first duplicate must allocate and recycle, the second can borrow. */
    pcc_gc_tracked_node_pool_drain();
    if (pcc_gc_tracked_node_pool_cached_count() != 0) {
        status = 23; goto release_view;
    }
""" if drain else ""
    program = SOURCE.replace(entry, POOL_CHECK + "\n" + entry).replace(
        release, setup + """
    if (!check_pooled_duplicate(roots[1], first, first_side) ||
        !check_pooled_duplicate(roots[2], second, second_side)) {
        status = 24; goto release_view;
    }
""" + release).replace("side-index-materialized-ok", "pooled-duplicate-ok")
    observed = run_witness(tmp_path, "pooled-duplicate", program, pcc_runtime_archive)
    lines = observed.splitlines()
    assert len(lines) == 3 and lines[-1] == b"pooled-duplicate-ok"
    for row in lines[:2]:
        match = re.fullmatch(rb"pool-donor-(\d+)-dest-(\d+)", row)
        assert match is not None and all(0 <= int(x) < 32 for x in match.groups())
    print(observed.decode(), end="")
