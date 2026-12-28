"""Observe real cache words and authoritative reads for live object slabs."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_allocator_radix_publish_proof_native import CHECK, SOURCE


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_live_slab_cache_hits_match_the_actual_walk(tmp_path, pcc_runtime_archive):
    declarations = "extern void *pcc_allocator_granule_radix_span_probe(int64_t);"
    assert CHECK.count(declarations) == 1
    check = CHECK.replace(declarations, declarations + r'''
extern void *pcc_allocator_granule_radix_span_key(int64_t);
extern uint64_t pcc_allocator_granule_span_cache[4096];
extern int32_t pcc_allocator_granule_span_cache_fill;
''')
    old = '''        if (pcc_allocator_granule_radix_walk(key + i) != span ||
            pcc_allocator_granule_radix_span_probe(key + i) != span)
            return 0;'''
    assert check.count(old) == 1
    check = check.replace(old, r'''
        size_t slot = ((key + i) >> 4) & 4095;
        if (!pcc_allocator_granule_span_cache_fill ||
            pcc_allocator_granule_radix_span_key(key + i) != span ||
            pcc_allocator_granule_span_cache[slot] != (uintptr_t)span)
            return 0;
        uint64_t before = pcc_allocator_granule_span_cache[slot];
        if (pcc_allocator_granule_radix_span_probe(key + i) != span ||
            pcc_allocator_granule_radix_walk(key + i) != span ||
            pcc_allocator_granule_span_cache[slot] != before)
            return 0;''')
    entry = "static PyObject *entry("
    release = "\nrelease_view:"
    assert SOURCE.count(entry) == SOURCE.count(release) == 1
    program = SOURCE.replace(entry, check + "\n" + entry).replace(
        release,
        '''
    if (!check_slab_pages(roots[1]) || !check_slab_pages(roots[2])) {
        status = 27; goto release_view;
    }
''' + release,
    ).replace("side-index-materialized-ok", "allocator-radix-cache-ok")
    result = run_witness(tmp_path, "allocator-radix-cache", program, pcc_runtime_archive)
    assert result == b"allocator-radix-cache-ok\n"
