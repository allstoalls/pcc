"""Check every actual radix page of a live object's admitted slab."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_primary_side_index_proof_native import SOURCE

CHECK = r'''
#include <string.h>
extern void *pcc_allocator_granule_radix_walk(int64_t);
extern void *pcc_allocator_granule_radix_span_probe(int64_t);
extern void *pcc_allocator_granule_exact_object_span(void *);

static int check_slab_pages(PyObject *obj) {
    void *span = pcc_allocator_granule_exact_object_span(obj);
    if (!span) return 0;
    /* Source-bound layout of a live descriptor: kind at 0, base at 16.
       Read only these initialized words, not arbitrary object memory. */
    int64_t kind = 0;
    void *base = 0;
    memcpy(&kind, span, sizeof(kind));
    memcpy(&base, (const char *)span + 16, sizeof(base));
    if (kind != 1 || !base || ((uintptr_t)base & 4095)) return 0;
    uint64_t key = (uintptr_t)base >> 12;
    uint64_t objkey = (uintptr_t)obj >> 12;
    if (!key || key + 15 >= ((uint64_t)1 << 48) ||
        objkey < key || objkey - key >= 16) return 0;
    for (int i = 0; i < 16; ++i) {
        if (pcc_allocator_granule_radix_walk(key + i) != span ||
            pcc_allocator_granule_radix_span_probe(key + i) != span)
            return 0;
    }
    return 1;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_every_page_of_actual_live_slab_maps_to_its_descriptor(tmp_path, pcc_runtime_archive):
    entry = "static PyObject *entry("
    release = "\nrelease_view:"
    assert SOURCE.count(entry) == SOURCE.count(release) == 1
    program = SOURCE.replace(entry, CHECK + "\n" + entry).replace(
        release,
        '''
    if (!check_slab_pages(roots[1]) || !check_slab_pages(roots[2])) {
        status = 26; goto release_view;
    }
''' + release,
    ).replace("side-index-materialized-ok", "allocator-radix-publish-ok")
    result = run_witness(tmp_path, "allocator-radix-publish", program, pcc_runtime_archive)
    assert result == b"allocator-radix-publish-ok\n"
