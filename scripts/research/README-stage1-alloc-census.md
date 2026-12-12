# Native Stage1 allocation origin census (Linux x86-64)

The diagnostic is opt-in, not a production runtime or a benchmark. It reuses the
actual successful Stage1 ordered PCO/ASM input list and original runtime archive.
The normal Stage1 bundle, function map and selected PCO receipts must all validate
before the diagnostic starts. The private link inputs are retained by hardlink;
no object is regenerated or substituted for the control relink.

A normal master push requesting this observation must contain all three markers:
`[stage1-x64-function-map]`, `[stage1-x64-pco-inputs]`,
`[stage1-x64-alloc-census]`. The independent diagnostic runs only on Linux x86-64.
Do not enable it for ordinary pushes or a second concurrent workflow.

The original image must be byte-identical after relink. The diagnostic sibling
replaces the audited runtime members, runs the same frozen singleton `class_gen`
frontend worker, and must emit an identical PIDX. Its bounded raw receipt reports
successful managed allocations by tag and bytes, canonical tuple count/arity,
per-call-site counts, class labels, and unresolved/residual buckets. A missing
or overflowing counter, inconsistent total, source drift, worker failure, or
changed frontend output invalidates the census. See `stage1_alloc_census.py`.

The count window is process startup through successful `main` return. It is
not a stage-only timing measurement and includes worker setup and teardown.
Do not compare timing of the instrumented sibling to production performance.
Only after complete attribution should the highest-frequency temporary object
creation be considered for removal, with independent correctness and uninstrumented
paired performance validation. Neither the partial earlier event log nor the
small native fixture establishes the complete `class_gen` distribution.

Evidence from the admitted diagnostic is `receipt.json`, `report.json`, and
`allocation.raw`; the private full input set and diagnostic executable are not
published. A HOLD receipt is a blocker, not a successful result. Ordinary Stage2
and Stage3 qualification remains unchanged.

## First real diagnostic and the retry boundary

[Run 694](https://github.com/ikshengmin/pcc/actions/runs/47099824414) retained
an exact Stage1 image and input receipts and completed the original byte-identical
control relink. The diagnostic then stopped at native compilation of its C
helper, before the class_gen worker executed. Its 359-byte HOLD receipt is not an
allocation census. The Python worker environment had leaked into the independent
C helper: the compiler rejected a valid comparison-result extension in that
context. Commit `7bd785576` isolates the helper's normal owned C environment;
both full helper translation units passed with the original native Stage1
compiler and unchanged guards. The next ordinary cumulative run must still
prove the diagnostic sibling, the identical frozen worker output, and complete
allocation totals. No Stage2 performance improvement is claimed from this fix.

## Complete run 695: allocation evidence and next comparison

[Run 695](https://github.com/ikshengmin/pcc/actions/runs/47131178409) at
`b8f929700c90254fc780033520cbfd73a628ff44` produced the successful
whole frontend-only class_gen allocation artifact (15742910350). The exact
control relink and diagnostic worker emitted identical PIDX bytes. There were
72,360,273 managed allocations (3,893,212,242 requested bytes), including
41,269,842 canonical tuple allocations (1,670,777,816 bytes), 13,309,508
string allocations, and 5,846,510 list allocations. No tuple call sites were
unresolved, and the shared tag-7 residual was zero. Empty allocations were
2,453,201; arities 1 and 2 were 14,906,020 and 15,338,134 respectively.
The largest direct tuple caller was bound-signature wrapping, 20,380,338
allocations, on 3,396,723 binds. This is process-start through successful
main return, not an instrumented timing or a full Stage2 measurement.

The following production changes are now in master: canonical empty tuples
(`37444c9d`), immutable prepared receiver-elided signatures (`c75a87587`
plus strict oracle `98c96e693`), cold/dynamic loaded methods (`d10911c5f`),
and lookup-time prepared signature snapshots for complex immediate method
calls (`417649f7`). The latter changes 56 classified static attribute call
sites in the real 741-function class_gen module to loaded paths, including
52 snapshot routes; static sites are not dynamic call counts.
Their isolated native performance and correctness were validated, not a
whole Stage2 speedup. Re-run the same complete singleton worker on the next
new Stage1 image before drawing a conclusion about actual allocation reduction.
The empty singleton early return is deliberately excluded from the heap
allocation counter, not counted as a new allocation.

Diagnostic v2 (`0e2a55856`) retains the original tag and tuple totals and
adds two bounded string PC planes: direct ordinary allocator callers for tag
4 and canonical `py_str_new` callers, with independent count/byte
reconciliation, residual accounting, and machine direct-target validation.
In an actual owned linked fixture, 200 direct calls and 100 concatenations
were attributed exactly; unknowns remain explicit. Older v1 raw receipts
are still accepted by the decoder. The next complete worker must prove
these planes under the same correctness and process-window requirements;
no diagnostic timing is promoted as production speed.
