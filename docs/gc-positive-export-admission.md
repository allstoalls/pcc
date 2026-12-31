# The final stopped positive-export admission pass

The final resource preparation uses `_retain_exported_views`, which
is not the earlier linked-list scan of external C leases. It examines
the actual candidate array and current materialized node words. A live,
unmarked memoryview with a positive acquire-loaded export count runs the
real `pcc_gc_cycle_mark_reachable` worklist and sets the result to -1.
A live, unmarked memoryview without exports sets the result to 1 only
if it was zero. Null, gone, already marked and other-type rows leave
the result unchanged. In particular, a later dead view cannot erase a
prior retention signal.

The extractor uses the project's actual collector translator on this
source loop and the acquire-load helper. It projects the acquire read
to an ordinary word read only at the stable stopped epoch. The existing
retirement source binding rejects changes to both functions and their
ABI offsets. The one-row term is extracted from the loop body with only
the index advance removed. Its final continuation is abstracted
mechanically; the proof checks equality with the original source loop
body and with the extracted standalone row.

Each typed row constructor carries the actual array/owner/flag/tag/count
word evidence (as appropriate), including the actual mark ending memory
for a positive export. A trace consumes the next array index, executes
that row and threads its precise ending memory and result to the next
iteration. The complete loop theorem proves the result according to
the observed events, starting at zero: a mark event takes precedence
over dead-view selection, with both conditions distinguished from no
candidate. The proof covers any finite such trace at sufficient checker
fuel; it does not assert an upper bound on the mark worklist.

A positive export count can include an internal or pending-unlinked
lease and must not be equated with the number of linked external
records. The next proof must connect this trace's actual source mark
ending memories and retained identities to the augmented graph verdict,
then the conditional raw rearm and scalar selection. No arbitrary
cross-callback heap realization or full GC claim is made.

## Native original Linux verification

Parent `4457560cdf46c27fa9bd78ce5d51e2bf06cbecff`. Runtime unchanged,
owned threaded archive SHA-256
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.

The native C fixture uses real memoryviews of a bytearray subclass with
a separately tracked list cycle and a real active `Py_buffer`. With the
world stopped and the GC table locked, it materializes actual objects,
sets the diagnostic subset on four exact node identities and invokes
the actual source helper. All diagnostic subset flags and world/table
states are restored before resuming normal execution. This fixture
tests the actual helper under an explicitly constructed subset, not a
claim that every possible real collection constructs that subset.

Five independent processes correctly observed the results 0, 1 and -1,
including retained-first and dead-first order, duplicate positive rows,
three reachable graph members, an unexported view left unmarked, and
the no-retention result after releasing the real buffer. The normal
collector then reclaimed the two-member cycle. All five passed in
11.28 seconds. ELF SHA-256:
`fb28c254c8854466bc01fa27d9f223bf42170819b494047c6b142bb26d41da93`.

Five source controls passed, including four mutations (incorrect
acquire comparison, wrong negative result, dropped mark call, inverted
reachability predicate).

The project checker accepted 454 declarations in 12 modules (42 local
admission proof declarations); the independent checker verified 458.
Certificate SHA-256:
`b9150b8c533e04fb443a3f424879b3bbe3bd0627929828cb63311c706c26f97e`.
The independent-certificate pytest case was not counted among the
five source controls; the two checker steps ran directly.

The [physical mark overlay](gc-positive-export-overlay.md) joins this
actual admission result to the augmented graph verdict and proves the
unchanged-memory/flags frame for the nonnegative branch.
