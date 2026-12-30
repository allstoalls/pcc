# Descriptor subclass payload ownership

A property, staticmethod or classmethod subclass is an ordinary tracked
instance. Its appended builtin payload is an exact descriptor, not an
inline array of descriptor fields. The scanner already uses the instance
stripe. A replacement of this appended field must obey the same field
transaction as other tracked instance owners.

Previously subclass initialization used a retaining store without taking
that stripe and lazy property construction replaced the slot even if
another initializer had already installed a descriptor. The borrowed
payload helper returned an address, then its caller took a reference in
a separate operation. That ownership contract is insufficient for a
replaceable field.

The new internal snapshot ABI returns a new reference. It uses the
existing instance-field load/retain transaction, preserving the caller's
snapshot even when the receiver subsequently replaces its payload.
Exact descriptors return an incremented self reference instead. All
three consumption routes release their temporary snapshot exactly once
(member entry, builtin slot access, property own-name lookup). The
own-name lookup separately retains its getter before releasing the
descriptor. No callback is moved under a container lock.

Lazy property construction installs its empty descriptor using the
conditional field store. The initial check is only advisory; the
conditional store decides under the writer's stripe. If another
initializer has published first, the unused empty candidate is released,
and the reader takes a retained snapshot of the current field. A
successful conditional install already holds the original candidate
reference and returns it without reloading. Explicit initialization
continues to replace the payload using the normal retaining field
transaction, preserving the previous initialization semantics.

## Proof boundary

`extract_descriptor_payload` checks the actual snapshot, lazy store,
replacement, consumers, load/retain and store-plan bodies and rechecks
the instance publication, geometry and scan dependencies.
`descriptor_payload` proves the one-winner empty admission, conservation
of reader vs. displaced slot ownership and same-stripe collection for
ordinary and dynamic instances. The proof assumes a valid live receiver,
sealed compatible layout, valid retained references and actual lock
exclusion; it does not turn the entire arbitrary native heap into a
verified model. It does not claim atomic multi-field reinitialization of
an exact property or prove every borrowed read of exact descriptors. Nor
does it prove all other builtin payload, C-extension, iterator, module
or file resource writers.

## Original Linux x86-64 verification

Both threaded atomic runtime archives were built from the same parent
`d03ea1dba4b12ea560e240e27c6ed0fdd2f7c335` with three build workers.
Baseline archive SHA-256:
`13924ef4b3d97e54922bb975e585387646298a7882b2927c6fc1a479dcacc152`.
Candidate archive SHA-256:
`a28e64f2c9a95bb9c36960504731267f85e32964be485095d00ca1069942f917`.

The same native C fixture uses `PCC_GC_DESCRIPTOR_BASELINE` against the
baseline archive. In five runs the old reader completed while the instance
stripe was held; in five candidate runs it waited until release. This
control performs no concurrent field mutation and does not dereference
a displaced borrowed payload. The candidate additionally checks one
lazy descriptor identity, three outstanding reader owners after a
sequential field replacement and a full GC, and the current payload's
three owners. Fixture SHA-256:
`c481cbbe4f1db73924cb83e728d6f4c7394519cf3074f6b60ec088d6f5e0b2ea`.
Baseline ELF SHA-256:
`4fdda8e830d4e958756f76a1314a6210ff8f9b07777276f2330c4b0b186e506a`.
Candidate ELF SHA-256:
`f9676f04a270389bc89d223a0b4a3ea497e08682d1bbd4dea6ca45853e9f5cf0`.

The project checker accepted 1,083 declarations (including dependencies);
the independent checker accepted 1,136. Certificate SHA-256:
`ca0246a38872320f4ce197ba9766247ca0caa64e5962a08744fe00648b12fe3b`.
Sixteen distinct new proof/source regressions and 23 existing
ownership/source tests passed. Eight candidate Linux native tests passed:
the new C snapshot witness, two existing descriptor scan tests and five
pcc0 integration cases (including descriptor subclasses and explicit
reinitialization of all three native descriptor families). The baseline
also passed the sequential reinitialization integration case. This is
not a measurement of speed or a hard pause bound. pcc1 was not run;
hosted CI was not triggered.
