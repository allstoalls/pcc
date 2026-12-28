"""Witness successful ordinary registrations without duplicate live hash keys."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_allocator_reserve_proof_native import SOURCE


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_every_live_key_is_reachable_once_after_ordinary_registrations(tmp_path, pcc_runtime_archive):
    declaration = "extern int64_t pcc_allocator_granule_count;"
    observe = "            if (key!=0) occupied++;"
    assert SOURCE.count(declaration) == SOURCE.count(observe) == 1
    # The existing batch already holds the allocator lock for each census.
    # No synthetic keys, writes, or stale table references are introduced.
    # A duplicate key cannot resolve to both of its physical indexes.
    program = SOURCE.replace(declaration, declaration + "\n" +
        "extern int64_t pcc_allocator_granule_find_slot(void *, int64_t, int64_t);").replace(
        observe, observe + '''
            if (key>0 && pcc_allocator_granule_find_slot((void *)keys,cap,key)!=i) ok=0;
''').replace("allocator-reserve-batch-ok", "allocator-bind-unique-ok")
    result = run_witness(tmp_path, "allocator-bind-unique", program, pcc_runtime_archive)
    marker, *nums = result.decode().strip().split()
    first, old_count, last, count, grows, changes = map(int, nums)
    assert marker == "allocator-bind-unique-ok"
    assert last == first * 2**grows and grows > 0 and changes > 0
    assert old_count <= first//2 and count <= last//2
    assert count >= old_count + 16
    print(result.decode().strip())
