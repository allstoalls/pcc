# Scalar memoryview preparation frame

The resource-tail collector invokes `pcc_memoryview_gc_prepare_clear`
before clearing any selected object's owner slots. A view's start pointer
is not its owning base pointer. The resize exclusion is on the actual
bytearray payload, which can be held indirectly by a subclass. The stopped
preparation decrements that storage's positive export count once and
sets the view's start pointer to NULL. It neither unlinks nor debits the
base. A null base takes the no-write path.

The source binding checks the same production functions, ABI offsets,
stopped admission and load/store boundaries as the memoryview retirement
proof, including subclass payload resolution. The physical scalar write
projection uses the actual loaded storage count, not a count supplied as
a substitute for the read. A `PreparedRow` witness identifies the resolved
view and storage, the positive pre-count and existing typed cells, and
the non-node allocation identities. Success of each row and its exact
result memory are proved. Each row preserves every collector node word
and every physical word except offsets 32 and 40; in particular, the
object count header (0) and view base (16) are unchanged. Sequential
`PreparedRows` threads the actual result memory between rows, including
when successive views share one payload.

The end-to-end wrapper supplies the scalar suffix's successful run
equality and node-word frame to the actual fresh recheck / lease mark /
raw rearm / late weak clear / physical disposal composition. It does
not replace the final same-heap `Prepared` witness or the real graph
mark verdict. The branch represented here takes the actual raw rearm
route; the no-rearm branch and the final source array selection,
resolved owner identities and cross-callback realization of all heap
premises still need a joined proof. This is not a proof of arbitrary
foreign callbacks, all GC or wall-clock pause bounds.

## Original Linux native evidence

Parent `43526794a84eeb767c2dfaf54107bb691528b085`; no runtime code
change. The pcc0-owned threaded native archive SHA-256 is
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.

The existing retirement fixture now includes a cyclic subclass with
two selected views of the same payload, a separately rooted payload
and a third, live view. The initial storage exclusion count is three.
The real collector reclaims exactly four selected graph members
(the subclass, its list and two views), leaves the live view managed,
and returns exactly two exclusions. Releasing the remaining view
returns the final exclusion; the payload can then grow. Five native
process trials passed in 24.25 seconds, together with the existing
ordinary and concurrent release/scan tests.

ELF SHA-256:
`4fb710ed524f51e6a9d7a863b9222db3ee173a64a109b1a29fa67b663c94d957`.
Three source controls passed (including rejection of a wrong decrement
and mistakenly clearing the owning base instead of the start).

A fresh rerun of all three native tests completed in 44.93 seconds:
five processes for each of retirement, strided publication and C lease
admission. The new retirement ELF was byte-identical to the previous
run. Strided and lease-admission ELF SHA-256, respectively:
`80ebdd514375d9ed049861d9bca06fc29a4e58fe80280f2918772c57ba007c81`
and
`648361f6e22c7b651e92d877dee216b495a43b5a069be5750d448444e9eb12a7`.

The final project checker accepted 2,164 declarations in 68 modules,
including the scalar frame, its actual-disposal composition and the
existing retirement proof. Independent certificate recheck accepted
2,396 declarations. Certificate SHA-256:
`4c47c253a134f29546156c104f7ae465d241fcf2429639dcdf76079ec20a6c71`.
The independent-certificate pytest case was not counted among the three
source controls; the two proof checkers were run directly.

The [final positive-export admission proof](gc-positive-export-admission.md)
covers the actual candidate-array admission loop and its result,
including the conservative treatment of positive counts. The physical
mark overlay and final selected-row realization are still separate.
