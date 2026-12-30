# User instance finalizer method ownership

The user finalizer path formerly borrowed `__del__` from the class table,
ran the temporary-self and exception setup, and only then acquired a
counted owner of the selected method. A namespace writer may replace and
retire the method-table alias in that interval. The source and deterministic
owner model exposed the missing read/retain synchronization, rather than a
reproduced native memory fault.

The actual selected-method lookup and managed-pointer classification,
managed method retain, finalization claim and creation of the temporary
self owner now share one graph lease with the existing class method-table
writers. The finalized bit is rechecked inside the lease; the claim and
terminal revival/restoration use atomic masked updates so independent
header bits survive. The lease is released before the callback, and the
selected managed callable remains owned through the unraisable-reporting
step, even if the class replaces it. A raw native callable is not counted
or read as an object. The self owner is returned without recursively
forcing deallocation, reinstating the dying bit only for the enclosing
terminal release if no resurrection owner remains.

This scope is the user-instance `__del__` dispatch branch, with a valid
caller object/class owner and the graph/refcount primitives' existing
contracts. The pending test used by the exact collector stays in its
stopped-world admission; C-extension and generator/file finalizers, other
class-method lookup readers and whole-graph completeness are separate
obligations. No arbitrary callback is added to the new lease interval.

## Evidence

Exact parent `6dd67a022398f2acdb1d01ce3994352fce35b039`; original Linux x86-64,
PCC-owned runtime with threads and atomic counts. The old exact dispatch
body fails the host model's assertion that lookup and retain occur inside
the lease; the new one passes, including the class-owner retirement as
soon as the lease is released, separate raw/native callable controls,
self resurrection, exception restoration, and independent header updates.

The real native threaded program replaces the class's `__del__` while the
original finalizer is running, triggers another collection inside that
finalizer, and later invokes the replacement on a second object. It must
produce exactly one completed original and one completed replacement.
All 20 repeats passed; the native pcc0 regression matched CPython. Two
existing native finalizer program regressions also passed. These do not
claim a reproduced native stale-pointer crash or native pcc1 qualification.

Combined source-bound graph lease/late-finalizer/selected-method proof:
946 kernel declarations, 966 independently checked declarations. The broad
selection passed 112 tests (four deselected); the final focused host model
passed 16 tests including the extra independent-bit control.

- Parent runtime archive SHA-256: `8497875903de9e08a1bcefb2d4d92519cd40138b0709a866cea369c7c6a598e5`
- Candidate runtime: `b3fc7ce23a2307c061f009c7ce61b2c13c841a4d0dbed7a46150036a54ad0e4c`
- Repeat source: `f506169eaaec8063e487ced86301fa681e988119a54b48d29c4c15585babe886`
- Repeat executable: `7dc1ce3fbcf512a06aba9c5cdbd4bdf8d846bead5b71a9ea8935eb42732f0b95`
