# Synchronize tracked native-instance payload publication

`py_instance_new` has already registered the instance with GC when its
caller receives the new reference. Being a constructor or copy-local
object does not make the payload fields private to the incremental
collector. A concurrent scan holds the object's own stripe while
visiting its class and owning fields. The old raw retaining store did not
take that stripe, including when publishing a fresh bytearray copy into
an existing destination.

Use the existing retaining field transaction at the seven native
builtin-payload construction/copy routines: the bytearray-copy branch,
frozenset subclass allocation, generic numeric/bytes/bytearray subtype
construction, tuple and string subtype construction, visible and hidden
struct-sequence owners, and weakref subclass/proxy payload ownership.
That is eight individual publications. In particular, GC can inspect a
struct sequence before both owners have been installed; the registered
constructor roots keep the receiver and inputs live, and both writes now
take the same object stripe that its physical scanner takes.

Do not change the immutable-payload copy's already synchronized pair-lock
branch, its graph-locked non-concurrent fallback, the existing
if-empty container payload publication, or the nonresurrected terminal
instance disposer. The weak reference's callback is a different field on
a different object and its initial graph publication is unchanged.

## Proof and scope

The extractor binds all seven actual changed function bodies, the
constructor (tracking before return), their owned/rooted caller routes,
their field-slot geometry, and the actual field-store ABI. It composes
the class-size seal, incremental scan and counts-word certificates. The
sole-thread word is zero before a second thread can execute; incremental
worker admission also requires actual threaded atomic container mode.
Consequently both ordinary field-store variants (the inline atomic
owner path and the store-plan path) acquire the same instance stripe,
even when the payload owner was just constructed. Neither the new-owner
retain nor the displaced-owner release is omitted. The projected
ownership transfer preserves the total new and old counted edge at
publication; the displaced owner is consumed exactly once, including
a same-object replacement. Terminal/reference finish occurs after
unlock. Debug-invalid or unowned arbitrary raw pointers are not
admitted by the proof.

The source model executes the actual fast and plan field-store bodies
with a held object and both distinct/same-object assignments. It checks
retain, stripe, slot publication, unlock and release order. The native
witness holds a valid destination's stripe and starts the actual
bytearray-instance copy on another registered thread. It tests completion
under that lock, not a deliberately induced invalid memory access.
Neither thread observes the destination's payload until the join.
After the copy it checks distinct storage with equal bytes and retention
through a full collection.

This is not an assertion that all instance mutations, reference readers
or every heap identity are now synchronized. Descriptor subclass lazy
and replacing payload paths, iterator state ownership moves, module
namespace owner rebinding and other runtime instance field writers still
need their own production-path audits. No new stop-only instance
classification, GC algorithm or generic performance claim is introduced.

## Verification

The exact baseline was `ee8a034324d7c4b01e558c81f57dc2f5bb2ed5b3`.
Both Linux x86-64 runtime archives were freshly built with threads and
atomic counts: baseline SHA-256
`7a4e99474b601524295cf5fdc2b6ff09d530f20d5e216e86855534d3df7ddfa8`;
candidate SHA-256
`d719fd180e7ce904d775b048e11ee163b040a146c5b7f469eacabf52455cb577`.
The actual baseline destination copy returned before its stripe was
released in all five runs, despite the live owning field's shared-scan
contract. No object access raced that store in the witness.

The final kernel checked 1,065 declarations including dependencies;
the independent checker rechecked 1,118. Certificate SHA-256
`165ed0672fec6945a836bef914be8bf32812666fac7008c44091176399a82d97`.
Fourteen final source/model cases and the independent certificate check
passed. The existing instance, tuple and struct-sequence ownership
models passed 178 cases, and a 29-case instance model rerun covered both
field transaction modes (179 distinct cases). The instance model runs
the actual class-layout seal added by the previous change; the tuple
model distinguishes the field publication order from the raw owner
store. These model runs are not counted as native tests.

The repaired archive's native witness waited for the held destination
stripe in all five test repetitions and in one additional direct run,
then completed with a distinct retained payload and equal bytes.
The old and new executable SHA-256 identities were respectively
`11ae26ca57209b244e05312f8ac6d109b5854662aed48473dd7b8284c427977a`
and `6d8a1038264f9d6461e09e1dc2569d4f3ac0b9519654079bf07e11dc921a5b8e`;
the common C witness SHA-256
`3d75499ee0b1c8c9602e4ae4c4ab84b9c89797f5e4609f741f1d503cc9fae05f`.

On the source-current repaired archive all 12 selected native tests
passed: six destination-stripe, class-layout and builtin-subclass
regressions; two pcc0 string constructor/finalizer tests; two stat
record/numeric subtype tests; and two proxy runtime tests. Native pcc1
variants were not run. No hosted CI was started.
