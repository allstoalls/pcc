"""Observe actual node/head/backlinks while a valid materialized view is held."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_primary_side_index_proof_native import SOURCE


NODE_CHECK = r'''
typedef struct MaterializedNode {
    PyObject *object;
    int64_t gc_refs;
    int32_t reachable;
    int32_t shard;
    struct MaterializedNode *prev;
    struct MaterializedNode *next;
} MaterializedNode;

extern MaterializedNode *py_gc_head;

/* Only traverse the currently held, stopped-world materialized list.
 * No node is read before acquisition or after releasing the view. */
static int check_materialized_nodes(PyObject *one, PyObject *two,
                                    void *first, void *second, int64_t count) {
    MaterializedNode *previous = 0;
    MaterializedNode *node = py_gc_head;
    int first_seen = 0, second_seen = 0;
    for (int64_t i = 0; i < count; ++i) {
        if (!node || node->prev != previous) return 0;
        if (node == first) {
            if (node->object != one || node->gc_refs != 0 || node->reachable != 0)
                return 0;
            ++first_seen;
        }
        if (node == second) {
            if (node->object != two || node->gc_refs != 0 || node->reachable != 0)
                return 0;
            ++second_seen;
        }
        previous = node;
        node = node->next;
    }
    return !node && first_seen == 1 && second_seen == 1;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_materialized_node_head_and_backlinks(tmp_path, pcc_runtime_archive):
    # Retain the existing real allocation, indexing, duplicate, teardown,
    # and callback checks. Add an observation inside the same held view.
    entry = "static PyObject *entry("
    release = "\nrelease_view:"
    assert SOURCE.count(entry) == SOURCE.count(release) == 1
    program = SOURCE.replace(entry, NODE_CHECK + "\n" + entry).replace(
        release,
        '''
    if (!check_materialized_nodes(roots[1], roots[2], first, second, count)) {
        status = 23; goto release_view;
    }
''' + release,
    ).replace("side-index-materialized-ok", "materialized-node-links-ok")
    result = run_witness(tmp_path, "materialized-node-links", program, pcc_runtime_archive)
    assert result == b"materialized-node-links-ok\n"
