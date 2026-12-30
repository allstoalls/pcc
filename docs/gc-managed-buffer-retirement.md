# The GC's private C buffer owner

Previously a view's private capsule held a raw Py_buffer and the actual
returned exporter was invisible to GC. Multiple derived views shared that
one acquisition, so manufacturing one exporter edge per view would also
have been wrong. The new private managed-buffer object reports exactly
one counted owner field, containing Py_buffer.obj (not the object passed
to the exporter request). The raw record retains its alias for the actual
C release protocol. No public capsule is interpreted as a private buffer.

Normal last release detaches both fields and returns the intact record
through PyBuffer_Release. The collector's additional late resource-cut
phase acts only on still-unreachable, actually held managed buffers. It
rechecks active exports and the candidate views first. It clears the
late weak targets, invalidates each chosen view's start and gives back
its counted base before taking the resource. The record owns the returned
exporter's one count until its real release callback; it is not nulled as
an ordinary GC slot. The callback executes with all world and tracked-table
depths released and no graph-lock ownership. On restoration, exact batch
identities are revalidated and the verdict and pending finalizers are
rechecked. A callback that roots a previously unreachable view finds it
released; rooting the exporter preserves that object. Direct disposal
fails closed if a selected managed buffer still has an intact record.

Published owner fields are immutable until the stopped resource cut or
ordinary untracked terminal release. The bounded incremental slot visitor
reports the same one field without adding a stop-only type classification.

## Scope

The source-bound resource proof projects one owner, the actual callback
order, the repeated counted view debits, and the rejection of active
external leases. It composes with the existing exact collection admission,
callback-hold, table/world handoff, and graph verdict premises. It does not
prove arbitrary third-party buffer implementations, concurrent raw cached
pointer use outside the C buffer API, or full GC. In particular, forwarding
to another memoryview can still be conservatively retained by the existing
active-export check, until internally held leases can be distinguished
from genuinely external ones.

The ordinary batch hold loop only records whether a managed resource is
present. Resource-specific work searches the candidate batch, validates
and clears its matching views, returns the callback record and rechecks
the batch. The source retries at most the batch size. There is no new
unconditional stopped scan of non-resource batches; the bounded callback
count does not imply bounded callback time or a hard pause budget.

## Original Linux evidence

Common runtime/compiler source revision: `3a70fdf646158bf8902c6f5e23e79ee8aa12829e`.
The later parent `7e357f27c80415f6e8cfba3c1392f2aac15ee227` changes only
the timeout of the owned C fixture runner, not the compiled source.
Both archives were built and strictly admitted on original Linux x86-64,
with threads and atomic reference counts enabled.

Identical fixture, 10 runs for each of three arms on each archive:
- Old: all 30 leaked the owner cycle; zero collector retirements, no
  releasebuffer call, no terminal exporter deallocator.
- New: all 30 passed. Ordinary cut collected four objects, invoked one
  release and one terminal exporter deallocator; a rooted resurrected
  released view collected three in that cut; a rooted resurrected exporter
  collected three, did not deallocate until its new owner was dropped.
  A distinct forwarding exporter was never given a spurious release.
  In every case a rooted clone and a separate external C lease preserved
  the actual bytes before the final cut. The callback checked no world,
  table or graph lock, and performed a reentrant collection attempt.
- The local resource proof passed 147 kernel declarations and 149
  independent checks; changed order, ABI, ownership and missing
  revalidation controls are rejected.

SHA-256:
- Parent archive: `9bb96fb702592eaf8250920b35544ef16b9b9c4b6fc02e711febbf1126c704ba`
- Candidate archive: `d4b9c9dbb8e2f6d5682558a343604eefc3c8725c8a893aab9e8d420bd2951096`
- Identical fixture: `a9558b248ffcb81c070dc22223781edcf7d7abc5001c80f3e5032b6124e6a565`
- Parent executable: `b62b2d1ef7a63647d3cff5ee835bb962af34e0bf6653e86704b4d9e993df6c5e`
- Candidate executable: `64fd0def55adeec080539c6d2390abe62de39ad9bc01929a6f8b5d80865ba047`
- 174 tests in the first directed host/proof run passed, with two matrix
  omissions corrected by adding the new type's layout and actual release
  record path. The matrix then passed all 17 checks. A further 99
  source/proof regressions passed; the final 68 targeted tests and seven
  original-Linux native regressions passed on the final runtime.

The final publication parent advanced once more to
`465678a7960c27813bd7c229605ea7f3d4c1e3bc`, changing only a separate
Linux graph-lock telemetry test. The runtime/compiler and all directed
tests for this resource cut remained identical.
