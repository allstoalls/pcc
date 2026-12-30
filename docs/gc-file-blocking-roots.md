# GC liveness of a blocked native FILE reader

## Scope

This cut concerns GC-induced retirement, not arbitrary user operations on
the same stream. It applies to a positive-length native binary read which
reaches `fread` on a valid native stream and has successfully retained its
input. During the wait the native lower chain has its normal strong links.
In particular a different thread explicitly closing, detaching, replacing or
reconfiguring that chain is not covered by this theorem. C stdio
synchronization and concurrent decoder state access remain separate.

## Source boundary

`py_file_read` uses `_file_guarded` for native files. The guard registers five
borrowed slots, registers eight owned slots, and copies the borrowed inputs to
owned slots before selecting the body. The FILE input is at byte zero. The
positive-length binary path through `_file_read_body`, `_file_binary_read`,
`_file_receive` or `_file_fill`, and `_file_receive_direct` reaches
`_stream_read`. Blocking entrance, `fread` and blocking leave occur inside
that owner's lifetime. The cleanup loop drops slot zero only after the body
returns; the maps are left afterwards.

On the registered-thread path, `_enter_exited` publishes state 2 and a frame
under the world lock; the configured conservative snapshot is captured
before advertising the state. The leave waits for a different stop owner
to resume before returning to managed operations. Failed/nested blocking
entrance does not make a new exited record. Registry admission itself can be
disabled or fail. There is a separate counted-owner route, applicable when
the actual retained reference contributes a counted external owner. Neither
route assumes that a failed registration has succeeded.

`extract_file_blocking_roots.py` binds the actual read, root-copy/frame
and wait bodies, validates the relevant extern ABI and derives the frame
layout and ordering. The existing fixed-owner proof also establishes that
the first FILE visitor slot is the strong lower reference at byte 56, rather
than the raw C stream address.

## Checked composition

`file_blocking_roots.py` takes the collector's previously established
`Marked` verdict over a stopped-view graph and exact counts. A
`LowerChain` is an arbitrary finite chain of witnessed strong edges. If the
last layer were selected for reclamation, the collector's `closed` theorem
would imply reclamation of its predecessor, repeatedly to the initial
FILE. This contradicts the `unrooted` theorem when its frame is in the real
root roster, or the `unowned` theorem when its retained count is an
external owner. The proof works for any collector batch; it does not assume
all layers are in the batch. The stop/roster and strong-edge premises have
to denote the actual same view, not different snapshots.

Together with the native custody theorem, a GC retirement of the live
chain is excluded under these premises. This does not establish global
completeness of all roots, all GC graph kinds, every possible stream alias,
or safety against an explicit concurrent close/recode operation. Nor is
it a proof of a hard latency bound for collection or I/O.

## Native control

The Linux x86-64 regression uses a real empty pipe and a worker blocked in
a native FILE read. The worker records its actual native thread record.
The collector thread stops the world and observes state 2 with a non-null
published frame before collection and again after each of three full GCs.
It checks that the descriptor remains valid, supplies two bytes, joins the
worker, and checks the bytes and eventual close. The reference program
uses the equivalent Python pipe operation. The test repeats ten cases per
process, and three native processes.
