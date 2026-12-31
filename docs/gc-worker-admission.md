# GC worker admission before non-atomic counted objects

The counted-object runtime changes reference counts using ordinary loads and
stores, so it permanently disables concurrent full GC before publishing its
ready word. The existing `collector_counted_thread` proof was deliberately
conservative: a starter with a stale positive-mode hint could still create a
thread after the permanent bar, but that thread was required to observe the
bar before entering a batch. Returning from preparation merely observed
the worker's live word at zero, not completion of the lifecycle/handle
handoff. This is weaker than the runtime's "no collector thread runs from
here on" contract.

## Source closure

The starter rechecks the positive concurrency mode **under the lifecycle
CAS lease**, before creating a worker. The counted preparation first
permanently bars concurrency using the existing negative CAS transition,
then takes that same lease and joins the previously published handle
before releasing it. This orders behind any admitted starter which read
the old mode and had not yet published its handle. The worker can clear
its live flag before the thread trampoline finishes unregistering; joining
the handle, not merely observing that flag, also waits for teardown.
Joining the same handle twice is excluded by the shared lease and the
null store following successful join. Allocation gains a matching acquire
read of the preparation-ready release publication.

A post-closure starter which had read a stale outer hint must acquire
the lease and recheck the mode. The bar precedes the barrier's release
and therefore happens before a later successful acquire. The existing
negative-mode theorem excludes a subsequent write to positive mode. An
earlier successful starter is included in the lease-protected handle join
even if its worker already returned. A start failure does not publish a
handle. A failed join fail-stops instead of returning a prepared state.

The [source-bound worker admission ledger](../pcc/proof/extract_gc_worker_admission.py)
pins the actual starter, permanent switch, join, shutdown, worker
exit, thread start/join/trampoline and ready publication; the owner
census rejects an unaccounted lifecycle or ready-word access. Its
[checked projection](../pcc/proof/gc_worker_admission.py) conserves
the prior handle plus any successfully started in-flight handle through
the two possible joins, then proves no sequence of later barred starts
reopens handle ownership. The regenerated actual counted-object source
and existing `prepares` theorem include the additional gate before the
worker-zero observation and the publication of ready. Source mutations
which omit the in-lease mode test, drop the join, or read ready without
acquire are rejected.

This is a cut at completed lifecycle-lease transitions, with actual
atomic acquire/release, successful platform thread join and valid
thread/handle ownership contracts as premises. The single-survivor fork
reset is source-pinned but a full heap/OS fork memory refinement is not
established here. A counted prepare is a mutator admission boundary,
not code to call recursively from a non-resumable extension traversal
or a held world/graph lease. There is no hard bound on platform
join/rendezvous time, and no claim of complete GC correctness.

## Linux verification

Both owned archive manifests were checked against their respective sources
on the original Linux x86-64 executor. Parent
`9e0baa7d091369d59f990c04cd43fb57aacb67ca`.
The original [C witness](../tests/python/fixtures/gc_counted_worker_join.c)
uses the actual full worker and waits for real worker batches, then invokes
the actual counted preparation either with one caller or with two
registered mutators preparing together. Three repetitions of each mode
with the same original binary all returned exit 8 with
`ready=1 worker=0 handle=1`. The candidate binary returned 0 in all six
repeat observations with `ready=1 worker=0 handle=0`, rejected later worker
admission, then allocated and freed a genuine counted object and verified
the original 32,000-child list remained intact. The baseline is a concrete
incomplete handle-handoff witness, not an observed erroneous scan or
memory corruption; the in-flight starter issue follows from the source
ordering. The measurements are correctness observations, not a speedup
benchmark.

[Raw observations and exact source/archive/binary hashes](evidence/gc/gc-counted-worker-join-linux-x86_64.json).
The actual counted-source certificate checked 522 declarations, independently
rechecked 535; the new admission ledger checked 140, independently rechecked
142. Twenty selected source and model tests passed, including source/current
and mutation checks; six fresh admission controls passed after expanding the
owner census.
The complete 43-case neighboring counted-object, shared-control, stopped
extension-resume and handover proof suite passed after the worker-main
negative mutation was retargeted to its specific loop (two positive-mode
guards now exist). Nine native regression cases passed, including both
new counted-preparation modes, normal/explicit worker exit, concurrent
mutator activity, and the direct-value extension automatic-cycling control.
No CI run was used as evidence.

### Inherited worker handle across a POSIX fork

The actual fork preparation stops the world and acquires the world and
allocator mutexes. The child publishes a different fork generation and
survivor identity, renews its runtime synchronization primitives, leaves
only the caller in the live-thread records, and resets the GC worker and
lifecycle words. It does not clear the inherited worker handle. For a
handle created in the parent's current generation and belonging to a
non-surviving worker, the parent's successful join uses the platform
join path; the child's successful join takes the vanished-thread path
and disposes its process-local wrapper without waiting for the parent
thread. Both null their own handle. The parent and child address spaces
are distinct, not two logical owners of a single writable wrapper.
Mutations that omit the fork generation advance, bypass the vanished
branch or keep the old GC lifecycle lease in the child are rejected.

A program that loads extensions reaches the same preparation and finish
through `pthread_atfork` handlers, because an extension can call the C
library's `fork()` itself. `pcc_posix_fork` then calls that function in the
blocking state, and the handlers attach the thread before the preparation and
release it after the finish. Both routes and the handlers are pinned. That
the C library runs the handlers around its fork is a premise.

The extended certificate checks this completed fork/reset and join-route
composition (152 kernel, 154 independently rechecked declarations).
This is conditional on the actual OS copy/survivor contract, nonwrapping
generation increment, and a valid registered mutator calling fork
rather than the collector itself. It does **not** prove disposition of
all copied raw worker stacks, uncommitted starts, or the inherited heap
and roots; those are not counted as freed by wrapper disposal.

The [native fork witness](../tests/python/fixtures/gc_counted_worker_fork.c)
starts the real concurrent collector and observes worker activity.
In three repetitions on Linux x86-64, the actual `pcc_posix_fork` child
observed the inherited handle with the worker flag cleared, completed
counted preparation via its own vanished-handle join, and preserved
32,000 rooted children across exact collection. The parent independently
joined its original worker and preserved the same rooted graph. All
three parent/child executions returned 0.

Source SHA-256
`c55d7ee5ba2ca22e6303eb86edb9a904e44812321581f5008e8cf45dd44c254a`;
binary SHA-256
`06a98f438dfcd9a17288ffb60890e394fa74af9194124faa540f60f3bc3f623f`;
exact source-current runtime archive
`d7ec3c78b3735917c8009061edc7c195c9d208c67e17a0cb7ff8551c047d7a53`
from parent `c9e796805ed6cd396f4ed5fec391c33cf71e5f76`.

All nine source/mutation/certificate tests and the three selected native
regression cases passed after this proof-only extension.

### Ordinary inherited incremental cycle

The child reset clears the worker and lifecycle words, not the full
collector phase or its private state. The source-bound continuation
projection now pins `pcc_gc_cycle_full_step` and `_stop` as well as
the previously verified fork/reset route. For a nonterminal inherited
phase, no live worker means the pacing shortcut is unreachable whatever
the work counters say. If no exact collection owns the materialized
table, the step takes the stopped advancement route. The two exact
collection exclusion flags still cause deferral, and a zero phase
remains idle. This proves route selection conditional on a valid
inherited view, a successful stop, and the phase remaining active at
entry; it is not a theorem about all inherited heaps or termination in
the presence of a vanished finalizer owner. The bounded-wait fork path
can retain an exact collection's admission after its owner disappears;
that intentional retention boundary is not proven to resume here.

The [ordinary fork continuation witness](../tests/python/fixtures/gc_incremental_fork_resume.c)
forks after a completed bounded slice in each of build, subtract and
mark, without an active exact-collection callback. The parent and child
check their inherited phase and work counter, finish the same cycle
with stopped mutator steps, and independently collect a separate
unreachable cycle exactly once. The second young collection returns
zero; the anchored cycle and 36,864 list entries remain intact.
Nine parent/child runs (three per phase) passed on Linux x86-64. The
original concurrent fork handle witness and both counted join controls
also passed: four native test cases total. Eleven source/certificate
tests passed; 163 kernel and 164 independently rechecked declarations.
No production runtime source changed and no CI run was used.

Exact base commit `a8ee6a341205f52d4a6b4227201ce098ed16d009`,
source-current owned threaded runtime SHA-256
`418182a5fee5dd78c4feb6ef9568346bb019a33de510c3dfdf660d5fc953a3b2`,
witness source SHA-256
`8be0a2d2604a86c439fee943f6e03efe431fac3a6d1e7a139ea9aefd33e72b98`,
binary SHA-256
`5067a1282a6f9b746bdaaabc75b854f9bc24f46c467ab2cc2aa046fb3df7572f`.
