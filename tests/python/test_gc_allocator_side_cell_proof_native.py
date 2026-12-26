"""Observe a real existing allocator side array using two live FUNC cells."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_primary_side_index_proof_native import SOURCE


CELL_CHECK = r'''
extern void *pcc_allocator_granule_exact_object_span(void *);
extern int64_t pcc_allocator_object_cell_number(void *, void *);

/* The caller owns the stopped world and materialized table; both objects
 * are live roots and their side arrays are already mapped. */
static int check_exact_cells(PyObject *a, PyObject *b, void *sa, void *sb) {
    void *span = pcc_allocator_granule_exact_object_span(a);
    if (!span || pcc_allocator_granule_exact_object_span(b) != span) return 0;
    int64_t i = pcc_allocator_object_cell_number(span, a);
    int64_t j = pcc_allocator_object_cell_number(span, b);
    if (i < 0 || j < 0 || i == j) return 0;
    if (pcc_allocator_object_side_slot(a, 1) != sa ||
        pcc_allocator_object_side_slot(b, 1) != sb ||
        pcc_allocator_object_side_slot(a, 0) != sa ||
        pcc_allocator_object_side_slot(b, 0) != sb) return 0;
    uintptr_t x = (uintptr_t)sa, y = (uintptr_t)sb;
    if (i < j) return x < y && y - x == (uint64_t)(j - i) * 8;
    return y < x && x - y == (uint64_t)(i - j) * 8;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_existing_array_exact_cell_resolution(tmp_path, pcc_runtime_archive):
    # Keep the existing materialization, index and teardown checks. Only
    # observe the existing side array in the same valid locked interval.
    entry = "static PyObject *entry("
    release = "\nrelease_view:"
    assert SOURCE.count(entry) == SOURCE.count(release) == 1
    program = SOURCE.replace(entry, CELL_CHECK + "\n" + entry).replace(
        release,
        '''
    if (!check_exact_cells(roots[1], roots[2], first_side, second_side)) {
        status = 24; goto release_view;
    }
''' + release,
    ).replace("side-index-materialized-ok", "allocator-exact-cells-ok")
    result = run_witness(tmp_path, "allocator-side-cells", program, pcc_runtime_archive)
    assert result == b"allocator-exact-cells-ok\n"
