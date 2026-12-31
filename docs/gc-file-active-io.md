# Retiring a native FILE while its lower layer has active I/O

The earlier blocked-reader theorem establishes that a retained FILE and its
strong lower chain cannot themselves be selected for reclamation. That is
not enough for resource custody: an unreachable upper file may be finalized
even though an external operation owns the lower file. Its former close
body recursively closed the lower layer, irrespective of that ownership.

In the actual source host model, with a real descriptor and an additional
lower owner, finalizing only the upper file invoked the physical close hook
once and marked the retained lower file closed (its count was still 3).
The old control intercepted the physical retirement and did not execute
concurrent native I/O on the retired stream. Closing an idle externally
referenced lower is normal wrapper behavior; the defect here is retirement
during an admitted operation, not that idle behavior.

## Native-operation lease

The native FILE constructor size is now 80 bytes. Offsets 72 and 76 are
zero-initialized graph-lease protected scalar words for the number of
active operations and a GC-close request. The traced lower and dict slots
stay at 56 and 64.

The existing owned operation frame is supplemented by a three-owner frame
for the native text/buffer/raw chain. Under the same graph lease used for
close and layer publication, admit each actual layer, retain it in its
registered slot and increment the active count. Unexpected longer internal
chains, other object kinds, counter overflow or an existing pending close
reject admission; even a partially admitted prefix is released normally.
This is the ordinary native three-layer shape, not a claim about arbitrary
C-created layer graphs. Neither the active count nor the pending word is
a GC pointer. Release follows the retained snapshot rather than re-reading
a lower edge that a callback might have changed.

Read, readline, read-all, write, readlines and writelines use the guard for
their entire existing operation body, not merely the blocking syscall.
The auxiliary native seek/tell/truncate/flush/fileno paths, dynamic
read1/readinto/peek/readall and descriptor queries use the same lease.
The result slot is retained until any deferred retirement finishes. The
source extractor checks the known constructors and private lower/read-all
helper callsites, the frame declarations, guard/cleanup, finalizer and
root/graph primitives.

A native GC finalizer delegates with the GC-close mode. Before clearing
a decoder or surrendering a raw stream in that mode, if the target has
an active borrow it records one pending close and returns. The collecting
thread never waits for the operation: it could itself be responsible
for supplying the bytes on which the reader is blocked. An ordinary
unreachable ancestor can still relinquish its own state and lower owner.
At exit the guard releases the active counts on the exact acquired
layers under the graph lease. The last operation for a pending target
can claim retirement, with all frame owners still held. The pending
bit forbids new admissions until the ordinary close claim publishes
closed state. A competing GC close after the counter reaches zero can
win the same idempotent claim; no second physical close follows.
Retirement, unraisable error reporting and frame-owner drops occur
outside the graph lease, preserving the exception that was already
pending.

This cut covers GC-driven native layer delegation during an admitted
native operation. It does **not** prove arbitrary explicit concurrent
close/reconfigure/detach, foreign Python wrappers/callbacks, shared
decoder mutation, or the whole GC. The prior sequential retirement
and stream-custody proofs apply to the actual inactive close path,
after the pending request becomes eligible. The local guard has at
most three layer admissions and three counter releases, not a wall-clock
bound on lock contention or final close I/O.

## Formal and native verification

The source-bound `file_io_lease.py` models active and retiring owners,
pending admission refusal and the idempotent logical close claim.
Induction over arbitrary local admit/release/claim transitions preserves
the one close right and bounds claims by one. The active-count decrement
does not drop its root; the owner remains until retirement callbacks
finish. The last pending borrower cannot admit another before retirement.
The composition theorems pair the actual registered-frame or counted
external owner premise with the existing stopped-view collector verdict:
the admitted object cannot be reclaimed, and GC close must defer.
Those stopped-view roster, exact-count and graph synchronization
premises remain explicit. The proofs do not equate a logical claim
with a completed external system call.

Original Linux x86-64, exact parent
`a01e93fc7f9995129e57dfa37423819e29918382`.
Threaded atomic parent archive SHA-256:
`c21c9415c212e5f0368a7ff7fa8d885938d7e912d2b3f8cc6de1cbd8ce8f579d`.
Rebuilt candidate archive SHA-256:
`a5f277f8becd21e45a9be2c2305be425b4e5b048be81c155640cc819f2238845`.

The pcc0-owned native ELF
`a8e563e0986f7feb2d27a116767398012eb67a63f1e0ab4dfe4c085ed7db1e3f`
runs a real blocked pipe reader which owns only a raw lower; a cyclic
upper has no program owner. The collector inspects the actual worker
record under stop-the-world and sees the published exited frame. It
collects the unreachable parent and three more times while the worker
is still blocked, checks that the descriptor remains valid, supplies
two bytes, and joins the worker. The bytes arrive and the pending close
retires the descriptor before the guarded read returns to its caller.
Three processes of ten cases at each provenance probe 0 and 2 passed
(60 real blocked cases), without running a dangerous old native
concurrent-retirement scenario.

Four other pcc0/native controls pass: the original blocked chain,
publication/close/detach, linked recode custody, and cyclic-file
retirement. The four pcc1 integration variants did not run: no matching
current pcc1 is present, and automatic bootstrap was disabled for this
GC-only verification. No pcc1 or cross-platform claim is made.

The combined project checker accepted 1,441 declarations in 41 modules
including the prior root, retirement and stream-custody checks; the
independent checker accepted 1,546. Certificate SHA-256:
`7581be7429459a96756b00aa17fb3ad2507f3eb9cba83d2fbffd9f122a2eb53e`.
94 related proof/source regressions passed; the final direct-source
check suite passed 13 (including two additional callsite/allocation
mutation controls).

168 existing file host/source regressions and six new actual-body
admission tests passed. The ownership matrix initially had pre-existing
source-model failures on this exact parent: it missed the local
acquire-loaded instance tag, treated valuebox retagging as unregistered,
and counted a temporary FILE close owner as a second graph-slot release.
The matrix now resolves the actual constructor/tag path, checks the
retagged value is the registered instance, nets temporary retain/drop,
and explicitly initializes the new scalar FILE lease words to zero for
idle disposal. Its negative controls still reject forgotten graph-slot
release, registration and late finalization, now also missing the
temporary lower drop and the valuebox's registered allocator. All 20 matrix tests now pass. No class
runtime was changed by that test correction.

## Follow-up

[Linked native parent retirement](gc-file-linked-active-io.md) extends
this contract to the private linked text wrapper and moves the scalar
lease fields to offsets 80/84, adding the traced wrapper field at 72.
The offsets and archive above describe the earlier 80-byte layout.
