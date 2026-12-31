# Numeric initializer lookup after allocator code starts another thread

The checked numeric constructor's initial selection requires the sole count
carrier. A Python `__new__` may itself start threads. The former direct
initializer path then used borrowed method-table lookup without re-reading
that admission. The class namespace's method alias is mutable: binding an
attribute may replace its pointer, and appending a new method can reallocate
the table under the graph lease. The old source did not establish the
reader's lifetime boundary after the callback.

For every class whose allocator ran, `_hold_class_function`, which
`_direct_class_init` calls, now rechecks `pcc_gc_counts_alone()` after
allocator return. The sole-carrier
path still needs no extra lock. Otherwise a graph lease spans the borrowed
lookup, type check and retaining store into the registered, empty init
slot. The method alias writers already own that same graph lease. The
class's reference remains valid until acquired; the store is into an empty
slot, so no displaced callable is released under the lease. The lease is
released before the Python initializer runs or an absent/nonfunction
result is reported. The proof assumes the existing graph lease/sole-count
contracts, valid constructed instance ownership and numeric layout.
It does not cover all other class lookup users, all concurrent lookup
linearization or arbitrary descriptor behavior.

## Evidence

Exact parent `cbb9e62bcecaa73cfe4aa9a7c9ae2ee965eef2c6`, original Linux x86-64,
PCC-owned runtime, threads enabled, atomic counts. The changed host test
runs the actual direct call bodies with the allocator retiring sole-carrier
admission. The exact old `_direct_class_init` body failed the graph-depth
assertion in all five post-allocator lookup cases; three no-lookup cases
passed. The candidate passed all sixteen cases, covering both admission
states, successful and failing allocation/initialization. This was a
source synchronization witness, not an observed native memory fault.

The native regression starts a real thread in `__new__`, lets it replace
`__init__`, and keeps it live until the replacement initializer collects an
unrelated cycle and signals it. The expected replacement executes once,
retains the initialized result, and the worker joins. Native pcc0 output
matches CPython; 30/30 repeat executions of the compiled program passed.
The existing forced-collection numeric-root native regression also passes.
No new claim of precise emitted IR for the threaded closure is made: its
bounded indexed capture exceeded the receipt size; the smaller numeric
root regression retains exact executable IR. Native pcc1 is not assessed.

- Combined kernel: 840 declarations; independent recheck: 879 declarations.
- All 88 selected source/host/synchronization regression tests passed.
- Parent archive SHA-256: `0f9c8b003e4bfbbe80c614f67b89d721b0afa92a92c53bdd2bc2166e040df648`
- Candidate archive: `8497875903de9e08a1bcefb2d4d92519cd40138b0709a866cea369c7c6a598e5`
- Repeat program source: `5a33b0378968575508b67736f41ea872c58ff4e7aca9cd418f3552a28337e399`
- Repeat program executable: `21d7b0f764638ca9ddcdc02187699b022cf321f50ed3400af2e8de7269249179`
