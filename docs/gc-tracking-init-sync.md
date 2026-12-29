# Once-only tracking mode publication

The tracked representation is initialized once, when the backend is
fixed. The mode word was a release-published flag, but some collection
entry, snapshot and permanent-generation readers still used plain loads;
the young-generation policy bit was also accessed as an ordinary word.
The policy bit and mode now use acquire observations and release stores.
The first caller initializes the age policy before releasing the mode.
This is a source synchronization fix, not an assertion that the previous
implementation reproduced a particular native crash.

The exported helper also independently rechecks the mode **after**
taking the entire tracked table lease. The usual caller already holds
the graph lease and rechecks the backend-frozen flag. The inner recheck
makes the helper's once-only contract explicit: a contender that read
zero and waited must not repeat retirement of the old representation or
reset a subsequently populated young log. Only the successful exclusive
initializer may retire old tracked nodes and publish the completed
representation. Other operations may legitimately materialize the
tracked view later; the initialization proof does not forbid that.

The source projection binds every runtime reader/writer of the two
words, the declarations, the actual backend entry, the exclusive
recheck and the dematerialization path. The model proves publication
from the initial state, idempotence across a stale zero observation,
and two contenders producing exactly one retirement. The separate
root/graph/table proof supplies the exclusivity contract. This is not
a complete hardware memory-model proof or proof of arbitrary callers
that bypass runtime admission.

Linux x86-64 source-current archive manifest verified, SHA-256
`f7101e8b7a3a0e887b59225489b118c5af9a08f91763c28d61fe6812fc91cb55`.
The local proof kernel checked 49 declarations and the independent
checker rechecked 57; the composed ordinary-tracking/initialization
certificate independently rechecked 1,482 declarations (1,338 kernel). Six new source/negative/AArch64 actual object
checks passed, including two acquire tests and release publication
in the initializer's emitted code. The real native two-contender
test held the table lease while both threads approached initialization;
neither completed before release. Both observed published mode,
young policy and no materialized view; subsequent exact young
collection reclaimed its one cycle exactly once. Four real
freeze/linked-handover regression tests also passed.

The existing count-note and ordinary-tracking proof projections still
read the age policy as a numeric word in their admitted exclusive
snapshot. Their source bindings recognize the new acquire primitive;
they do not reinterpret that word as a truncated flag bitset.

Nine targeted source projection and mutation controls passed after
regenerating the numeric count/log projection. The exact masked color/
tracking write source test also passed. All modified proof extractors
were rerun and matched their generated files.
