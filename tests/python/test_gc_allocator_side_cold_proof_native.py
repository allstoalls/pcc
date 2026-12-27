"""Observe first publication on two genuinely live object-family cells."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_primary_side_index_proof_native import SOURCE

COLD_CHECK = r'''
extern void *pcc_allocator_granule_exact_object_span(void *);
extern int64_t pcc_allocator_object_cell_number(void *, void *);

static int check_cold_cells(PyObject *a, PyObject *b) {
    void *span = pcc_allocator_granule_exact_object_span(a);
    if (!span || pcc_allocator_granule_exact_object_span(b) != span) return 0;
    int64_t i = pcc_allocator_object_cell_number(span, a);
    int64_t j = pcc_allocator_object_cell_number(span, b);
    int64_t count = *(int64_t *)((char *)span + 24);
    uintptr_t *published = (uintptr_t *)((char *)span + 40);
    if (i < 0 || j < 0 || i == j || i >= count || j >= count ||
        count <= 0 || count > 8192 || *published != 0) return 0;
    if (pcc_allocator_object_side_slot(a, 0) ||
        pcc_allocator_object_side_slot(b, 0) || *published != 0) return 0;
    void *first = pcc_allocator_object_side_slot(a, 1);
    uintptr_t base = *published;
    if (!first || !base || (uintptr_t)first != base + (uint64_t)i * 8) return 0;
    /* The legitimate descriptor owns count initialized words. */
    for (int64_t k = 0; k < count; ++k)
        if (((uintptr_t *)base)[k] != 0) return 0;
    void *second = pcc_allocator_object_side_slot(b, 1);
    return second && first != second &&
        (uintptr_t)second == base + (uint64_t)j * 8 &&
        pcc_allocator_object_side_slot(a, 0) == first &&
        pcc_allocator_object_side_slot(b, 0) == second &&
        *published == base;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_first_side_array_publication(tmp_path, pcc_runtime_archive):
    entry = "static PyObject *entry("
    materialize = "    int64_t count = pcc_gc_tracked_materialize();"
    assert SOURCE.count(entry) == SOURCE.count(materialize) == 1
    program = SOURCE.replace(entry, COLD_CHECK + "\n" + entry).replace(
        materialize,
        """    if (!check_cold_cells(roots[1], roots[2])) {
        status = 24; goto release_view;
    }
""" + materialize,
    ).replace("side-index-materialized-ok", "allocator-cold-side-ok")
    result = run_witness(tmp_path, "allocator-side-cold", program, pcc_runtime_archive)
    assert result == b"allocator-cold-side-ok\n"
