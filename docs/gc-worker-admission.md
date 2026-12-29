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
