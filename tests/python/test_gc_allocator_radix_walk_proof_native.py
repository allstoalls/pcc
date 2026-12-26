"""Real live managed objects resolve through the allocator's published radix."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_primary_side_index_proof_native import SOURCE

CHECK = r'''
extern void *pcc_allocator_granule_radix_walk(int64_t);
extern void *pcc_allocator_granule_radix_span_probe(int64_t);
extern void *pcc_allocator_granule_radix_span_key(int64_t);
extern void *pcc_allocator_granule_exact_object_span(void *);

static int check_radix(PyObject *obj) {
    uint64_t key = (uintptr_t)obj >> 12;
    if (!key || key >= ((uint64_t)1 << 48)) return 0;
    void *exact = pcc_allocator_granule_exact_object_span(obj);
    if (!exact) return 0;
    return pcc_allocator_granule_radix_walk(key) == exact &&
           pcc_allocator_granule_radix_span_probe(key) == exact &&
           pcc_allocator_granule_radix_span_key(key) == exact &&
           pcc_allocator_granule_radix_walk(key) == exact;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_live_objects_resolve_through_actual_radix(tmp_path, pcc_runtime_archive):
    entry = "static PyObject *entry("
    release = "\nrelease_view:"
    assert SOURCE.count(entry) == SOURCE.count(release) == 1
    program = SOURCE.replace(entry, CHECK + "\n" + entry).replace(
        release,
        '''
    if (!check_radix(roots[1]) || !check_radix(roots[2])) {
        status = 25; goto release_view;
    }
''' + release,
    ).replace("side-index-materialized-ok", "allocator-radix-walk-ok")
    result = run_witness(tmp_path, "allocator-radix-walk", program, pcc_runtime_archive)
    assert result == b"allocator-radix-walk-ok\n"
