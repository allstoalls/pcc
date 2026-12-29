# Synchronizing exact descriptor visits without a stopped turn

The earlier stopped admission for property documentation was safe but
conservative. A property is already tracked during derived doc lookup.
That lookup can execute Python and expose the same property via
`gc.get_objects()`, as in CPython. Delaying tracking would change observable
behavior. Take the private lookup decision before tracking and retain the
derived doc with the shared field transaction after lookup. All initial
private writes still precede registration.

The exact property, classmethod and staticmethod tags are below the ordinary
user-class stripe threshold. The public descriptor `__init__` replacement
writes their fields using the field transaction, including classmethod and
staticmethod's function slot. A background scan must therefore hold the
same owner's stripe in container mode. All three exact descriptors now use
that existing stripe route. The graph lock still surrounds the concurrent
batch; the existing single-thread shortcut remains conditional on no other
thread. The visitor holds the object and the stripe until the slot walk
finishes, then releases both in their established order.

The source projection binds constructors, replacement and setters, field
transaction, actual scan branches, worker admission, physical stripe CAS
and unlock, and slot visitor. The kernel checked 581 declarations; the
independent checker rechecked 596. The existing physical ownership theorem
excludes a second owner of the same stripe. The result concerns GC slot
visits, not arbitrary simultaneous descriptor application or reinitialization,
and is conditional on the established lock and tracked identity invariants.

On exact Linux x86-64 base `b24bcc2280b5af39be4de9f0f05880343024298d`,
ten paired native runs found property requests stop (-2), and classmethod
and staticmethod completed (-1) even while a second thread held the owner's
field stripe. Thirty final runs of each real fixture (five via pytest plus
25 repetitions) found each descriptor's scan waited for its stripe then
completed (-1). The worker doc mutation/readback, independent young cycle,
property/list cycle (two members), and repeated collection all passed;
ordinary pcc0 doc output, including the tracked-constructor callback,
matched CPython 3.15.3. No pcc1 native compiler or other platform was run.
The local exclusion repair removes this reason for a forced stopped scan;
it does not establish a measured pause-time or throughput improvement.

- Baseline owned threaded atomic runtime SHA-256: `d6c7b8a1d53105c3df00fa8a9f6e753c7fb98aeda94b2016c2ef88d2b7d1a569`
- Final owned threaded atomic runtime SHA-256: `6b0207d51d3a596b35aff2d3c4803a7a5b7bba18aa2f85f04d567d9226688e7f`
- Property fixture SHA-256: `eb758877d3285866b4a18da713aee3d6d62baf5dbbd01d8c2f38760a5409aba6`
- Stripe fixture SHA-256: `5e55f421184ed3d9f0b90e7e1d3cbe12ae1b6034e78114ac9ca6e02ad5c14b37`
