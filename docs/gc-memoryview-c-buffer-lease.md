# C buffer admission and view release

A live view's C buffer registration has two graph transactions separated by
record allocation. The old implementation borrowed the base across that gap and
sampled a view's start after taking its payload stripe. The ordinary view
release checked its export count and cleared start without the graph lease.
Consequently a registration could succeed with a NULL buffer address while
release also succeeded.

The fix makes admission linearizable against ordinary release. Only the
original is registered as a borrowed root between transactions. Its base is
read once, after the second transaction checks that start remains live. The
existing export count is incremented before returning the graph lease.
Release checks that count and closes admission under the graph lease. Only
the winning release decrements the base's resize exclusion and clears the
counted field, outside the graph lease so a last-owner callback can run.
Returning an existing C buffer may reduce the export count concurrently,
but it cannot reopen admission. A failed revalidation does not publish an
entry, retain an owner, or debit a resize exclusion.

The source-bound proof checks these local count and admission transitions
and binds the actual borrowed-root map and graph lock paths. This is not
a proof of all memoryview APIs under simultaneous application-level access,
the hidden managed-buffer C exporter graph, FILE resources, or the complete GC.

## Native evidence

Common parent: `7119ca240bde784294fc25494961f14520aad4fa`.
Both archives were built and admitted on the same Linux x86-64 machine,
with threads enabled and atomic reference counts, using the same owned
compiler. The identical C fixture held the bytearray stripe across the
second graph acquisition and then started release.

- Parent: ten of ten attempts returned success with a NULL data address,
  and release also succeeded.
- Candidate: thirty of thirty returned the actual bytes and refused
  premature release with BufferError. Another 720 races with the
  view as the sole base owner passed, including the valid failure path
  and final owner retirement.
- 128 targeted source/proof and ordinary model regressions passed;
  the two native compiler-program nodes were excluded from that count.

SHA-256:
- Parent archive: `e634bde2fc590c1763b54d45e4f856cb8d2a341e62625bf02956b7550f820954`
- Candidate archive: `346c1efe7e31de3f8ccbfb0e16bd2f90f6e3437599bbc8c959ca562cf294887a`
- Fixture: `5849fd5f418d84f6e154b25e2db84e0d05f7504a980df67bcca4ecd46f4f74c2`
- Parent executable: `fcb604e97f7a7e0194446a65306588a1b4c82760d1428d44009fd4315a1bc348`
- Candidate executable: `3bd14131de0002f35ce6ce56d13c309e187b7dc9df3a23892b7bdd94ee4522a7`

The same 10 / 30 / 720 before/after results were independently repeated
on source revision `13d97063b3f37d356b2ec1666658f0e1132acfe9`. The
submission parent `ee6267eb6942b2835e32eaaf4c1e8a2e4b5c5c5a` differs
solely by timeout increases in unrelated proof test drivers; the compiler,
runtime and targeted test sources are unchanged. 128 targeted checks and
17 additional file, immortalization and memoryview regressions passed.
The same fixture was used with:

- Parent archive: `beefde5f27c6ca3e1652b2434348e9baa920770542a628d2e64577f6f90640bc`
- Candidate archive: `ba0f9026d0e7ab664ab8d2c3d0dad7b8141ffc63ed4c317498372a14999d4e24`
- Parent executable: `cda99513f3bf04bba803538091eea6fbb97d4840c451d93920878dbd1d8c8eff`
- Candidate executable: `76104e8dde10b93c21c30ba6a56a982b688ae7379572844d12cdfbd4a5ee74b3`
