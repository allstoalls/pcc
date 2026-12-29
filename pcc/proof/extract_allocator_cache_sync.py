"""Bind all span-cache consumers and the raw retirement compare-exchange."""
import ast
import hashlib
import sys
from pcc.proof.extract_allocator_radix_cache import SOURCE, translate as cache_translate
from pcc.proof.extract_allocator_retire import translate as retire_translate
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

FINGERPRINTS = {
    "_granule_radix_span_probe": "9253c1811189d9c3e9d9eba84df565d5d0cca594131c93566b171afb1015da40",
    "_granule_radix_span_key": "13a5bc951167696e31c3330a771d39a5dc9cabfb7c188634c559ea118aaae195",
    "_granule_retire_slab_locked": "2118fda10b98efe1e0d62efcdae5b19b0e408d2b2100054e99f49cf57a30a0c7",
    "_granule_span_locked": "7c9eab52893b01106a7c20d9dfa814d81d7028117480eb23a22f6ceaa6ab0a4a",
    "pcc_allocator_object_side_slot": "34e8f8ff8bf3dad3dc2a1b68e118ea85d8a2a1711adcd15845a3d7dc94b28627",
    "_granule_object_start_uncached": "9a7a483a7ea63658fe3309835ce86f7cbdbcfd77b9183b145e849216fb6cdf3d",
    "pcc_allocator_granule_span_cache_set_fill": "7234e962ce0cda1b55dba3243bbda26115e9bc86210e4c327fe559102c48fc08",
}

def translate(allocator=SOURCE):
    cache_translate(allocator)
    retire_translate(allocator)
    matrix = ast.parse(allocator.read_text())
    validate_bindings(matrix, {
        **{n: ("pcc.unsafe", n) for n in (
            "atomic_load_i64", "atomic_store_i64", "atomic_cas_i64",
            "atomic_load_i32", "atomic_store_i32", "global_addr")},
        **{n: ("function", n) for n in FINGERPRINTS},
    })
    for name, digest in FINGERPRINTS.items():
        if hashlib.sha256(normalized(function(matrix, name)).encode()).hexdigest() != digest:
            raise ValueError("unsupported span-cache synchronization: " + name)
    census = set()
    for fn in matrix.body:
        if isinstance(fn, ast.FunctionDef) and any(
            isinstance(n, ast.Constant) and n.value in (
                "pcc_allocator_granule_span_cache", "pcc_allocator_granule_span_cache_fill")
            for n in ast.walk(fn)
        ):
            census.add(fn.name)
    if census != set(FINGERPRINTS):
        raise ValueError("unaccounted span cache access")
    return '''"""Actual cache word projections at atomic linearization points.

Raw fills and retirement serialize under the allocator lock; raw descriptors
remain mapped but their slab binding may retire. Unlocked fills publish only
kind-1 descriptors after acquiring a radix leaf, and cached reads acquire the
published descriptor. Kind-1 descriptors never retire. The cache projection
retirement is a compare-exchange against the exact raw descriptor, so it does
not clear a competing object fill. The sweep over all 16 page keys visits
every slot that could contain that raw descriptor. Object slab coverage uses
the completed registration premise; initialization is not itself a cache
transaction. The benchmark toggle is only exact under quiescent callers.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat

def retire_slot(current: Nat, raw: Nat) -> Nat:
    return 0 if current == raw else current

def unlocked_fill(current: Nat, span: Nat, kind: Nat, enabled: Bool) -> Nat:
    return span if span != 0 and kind == 1 and enabled else current
'''

if __name__ == "__main__":
    sys.stdout.write(translate())
