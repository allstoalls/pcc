# Memoryview publication and stopped resource retirement

A live view owns its base and, for a bytearray (including subclass
storage), one resize exclusion. Previously the view itself was omitted
from the tracked census. A list holding a view of its own storage could
therefore leak. Merely registering a subclass view was insufficient:
the generic sweep cleared the base before the view deallocator could
return its resize exclusion.

All view constructors publish the complete base, export count, start,
shape, stride and length before tracking. The C exporter supplies its
actual stride/byte size before that publication, including non-contiguous
views. The scanner and public release's base-field transaction use the
same owner stripe under concurrent container mode. The application's
existing restriction on unsynchronized simultaneous use/release of
one view is unchanged.

An active C buffer lease must keep the view and everything it reaches
alive. The initial cut conservatively marks those graphs in read-only
C-edge mode and compacts before weakref candidates or callback holds
are captured. After any callbacks, another admission pass conservatively
preserves active exports and any newly reachable peers without compacting
the callback identity array. Before any candidate owner's slots are
cleared, the final stopped resource pass resolves each selected view's
actual bytearray storage (the subclass payload is still intact), returns
one resize exclusion and invalidates the view's start. It performs no
callback, frees no object, and leaves the actual base edge intact for
the ordinary slot-clear pass. Deallocation after clear sees a NULL base
and does not return that exclusion twice.

The source-bound phase machine now requires memoryview preparation after
the last callback verdict and before weak/owner slot clear; the local
resource proof checks base identity conservation, export-count decrease
for an arbitrary number of distinct selected views, compact-prefix
bounds and stable order, and the common stripe's ownership exclusion.
The kernel checked 379 declarations and the independent checker
rechecked 336. This is conditional on exact selected identities, counts,
the actual storage owner graph and successful stopped/lock admission.
It is not a proof of arbitrary C exporter callback lifetimes.

On the same Linux x86-64 owned threaded atomic runtime configuration,
base `4aa2e8df6e9dbb113e2cf80ce2ca3f40c49c09f4` yielded ten repeats of:
untracked list/view cycle, zero collected; manual subclass view tracking
collected two objects but left its independently held storage with one
export. Thirty final repetitions of the ordinary fixture recovered two
objects in each cycle, returned the export to zero, let the storage grow,
and preserved a live C buffer until its release. Actual background scan
and view release completed. The separate strided C exporter/clone
fixture verified layout, exact release/deallocation once, and safe
publication, also thirty times. Ordinary pcc0 bytearray subclass and
exporter attribute programs matched CPython.

The hidden C `Py_buffer.obj` ownership through the managed-buffer capsule
is a separate unresolved edge: a real extension/view/capsule/exporter
cycle still collected zero, release zero, deallocation zero in ten
repetitions with this build despite the view now being tracked. Active
C exports are conservatively preserved, not declared fully collectible.
No full GC, native pcc1, other-platform, or measured performance claim.
The added resource passes are linear in candidate count and separate
from the final measured pause/cost acceptance.

- Baseline runtime SHA-256: `976dc4408a46274024c9a123a2c3f7bebbd390fc08d40cfcd6d957058d5acfbf`
- Final runtime SHA-256: `5a12015684a598f668e504c88e5f6df9622bfbb29c502b9273a721ff18ae85d3`
- Ordinary fixture SHA-256: `f39986c8832269cffcc044a49701bd174a8891715dcc06c9d2cdc63d40c304c8`
- Strided fixture SHA-256: `d47e528c91e91140b5d25ee6a0d300a33a25e79579749c41167d30b9938eaf25`
