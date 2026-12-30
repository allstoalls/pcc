# Module namespace ownership during import and re-execution

Native linked module objects are ordinary tracked instances. The first
reserved owner field (at `PYINSTANCEOBJECT_FIELDS_OFFSET`) holds the module's
dictionary. The compiled-module runtime can initially attach the pinned
namespace for a name, detach an older module to a copy on re-import, or
adopt a separately constructed module's dictionary contents. The references
are not immutable even when a module's native class geometry is sealed.

The old create/leave/take paths used a plain retaining store rather than
the field transaction used by the concurrent instance visitor. The
adoption path separately read a borrowed old dictionary then retained it.
All three writes now use the same retaining field transaction as instance
fields. The read of the old dictionary takes an owned snapshot under
that same transaction and writes the new owner directly into the registered
TEMP slot. It remains rooted through copying, publication, and cleanup.
Former-module identity comparisons use AUX after releasing the weak-reference
owner; TEMP holds the former module itself. The completed-module execution
test takes and drops a snapshot before deciding to run or skip the code.
The sys stream classifier separately retains and releases its class and
namespace snapshots; it does not claim a multi-field atomic snapshot.

The extractor binds the actual functions, including their callers,
field-load/retain and field-store helpers, frame cleanup, and the
ordinary/dynamic instance scan correspondence. The projection proves
that replacing a slot releases exactly the old field owner rather than
the reader's snapshot; dropping the snapshot once preserves the other
owners. The same-object case preserves the existing field owner, and
failure before replacement leaves the field's ownership unchanged.

This is a scoped reference-owner proof assuming valid live module receiver,
valid layout, actually pinned registry dictionary, field lock exclusion and
the import protocol's existing serialization contract. It does not prove
all registry cache admission, concurrent independent initialization,
the contents of dictionary-copy operations or arbitrary native aliases.
In particular, it does not claim the entire leave/copy/clear/replace
sequence is a single atomic transaction. No user callbacks are moved into
a container lock. The entire production GC correctness and hard pause
budget remain separate obligations.

## Source and native checks

The source proof was checked against the actual code (1,085 kernel
declarations including dependencies; 1,139 independent declarations).
Certificate SHA-256:
`576bd47edb92928650c426780fd26244a970acb69e18f1660a1701087e6b8cb0`.
The 14 new source/proof/stream-identity cases, 33 module-registry models
(including failure during load/copy/initialization), and three emitted
creator-root checks passed. The models do not claim to be native threads.

The first controlled Linux x86-64 comparison used threaded atomic runtime
archives built on the same machine with three workers:
baseline parent `f1e4c745b91989b5e31157fd6cc7dc7c6d1cb076`, archive
`af2963c55750169a8651255519cd27384a9a91acdeb72b0600fa316680ac00ef`;
candidate parent `b0bbaef620e0a264290e1758c0a6877cdd893078`, archive
`f82c382412935d1d18381235a4f0eced9ac5d83f01ae0473d4f133e16f853c83`.
The two target module sources were identical between parents before the
patch; other runtime/compiler sources advanced, so this control is a
locked-read behavior observation, not a same-binary performance comparison.
The baseline C fixture (`PCC_GC_MODULE_BASELINE`) completed the read while
the module stripe was held in 5/5 runs. The candidate waited until release
in 5/5 runs. Both preserve former module value 1, replacement value 2,
and its adopted own field 99 after a full GC. No concurrent mutation is
attempted in that observation.
Fixture SHA-256:
`d48f731b5e1c914a383346004f6c0a8fc97125571fb7168fa3111ca4b19848db`.
Baseline ELF SHA-256:
`9adba72ef524b8dbd08f833b5ff2634f0f33e8bf79fcb4db90741e949e609428`.
First candidate ELF SHA-256:
`86e57082ee385e13117350f3d16302862e6573f8c41354f45a82a6b9bda4d7ae`.

The full candidate runtime was then rebuilt on the updated parent
`3627ffc861b3db440f91cad6212708e0b5ddbc5c` after collaborators'
runtime and compiler changes. Archive SHA-256:
`0cd89fcdae83d01cfafa0c78c6386a29e817de29427d101c64716c745e936fbf`.
All 50 source/model/proof and creator-root tests passed again, with the
same certificate hash. The C lock/namespace witness passed five more
runs (ELF SHA-256
`d2251d13f8f7c83593d992a6702f39ade481bd8527e7b12f3cdd957153dd8f34`).
The targeted pcc0 native program re-imported a linked module after
deleting its sys.modules entry, collected garbage, and verified the
old list and fresh list independently (ELF SHA-256
`647ffdd636c083a847d131f162e2c4cd1bde3c63bce27e5263c3f566efb2d5e0`).
Broader importlib-based compilation attempts were stopped while still
compiling; they are not counted as passed. pcc1 and hosted CI were not run.

While that build ran, main advanced to
`c5ad06dca44baedc4f734a1b41dbf2a7b17a2cd3`, adding other ABC,
async method, buffer and expression changes. The two patched runtime
files and the field-load/store helpers are unchanged from the tested base.
The exact source projection and its dependency checks are rerun on the
integration parent. The Linux artifacts above are from the stated tested
parents, not a claim that all later collaborator runtime changes passed
a fresh full build. This verification is scoped to the module namespace
ownership transaction.

At `c5ad06dca44baedc4f734a1b41dbf2a7b17a2cd3`, 48 targeted source,
model and emitted-root cases passed again (the independent certificate
was already rechecked on the same projection; the independent-import
model was excluded by the selection). The final integration parent
advanced to `ff2a562ab25d19330397cde7820655c1680a7c4f` with only
stdlib generic-alias, benchmark and test changes; the checked runtime
sources and proof dependencies are identical.
