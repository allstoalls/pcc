"""Costs of the actual incremental GC0 source (conditional).

Units are not machine instructions or microseconds. The full work counter
charges found+8 in build; subtract, mark, group, sweep and pack charge
completed batches and remainder of 32 loop units. It does not charge
all physical positions, every hash probe, demote, allocator waits, full
root visitors, kept-block free or terminal callbacks. The managed-buffer
resource cut additionally searches the candidate set, scans its views,
returns the record and rechecks after each chosen resource callback.
External raw lease marking walks the current lease list; blocked internal
dependencies advance the search, successful release restarts it. With N
candidates and at most N releases, the dependency search admits at most
(N+1)^2 row positions, apart from per-resource view checks, external lease
list walks, verdict rechecks and callback work. These are outside regular
slice units; none is a microsecond limit.

The regular/resumable slot loops advance cursor and examined together;
a nonfinal positive slice fills its 128 position limit.
Zero-slot and unsupported families count one final scan; unhandled C
extension traversal in a stop is a separate unbounded-by-limit cost.
For a fixed visited layout, at most one final scan per object in each
pass; every partial scan pays its full position limit. Build examines
at most 512+1 physical table/cell positions per slice
(the outer slot increment follows an inner loop), returns at most
64 addresses; rehash restarts are charged again, not ignored.
Group parent links are a forest (collector_groups); path halving jumps
towards the root. Without union-by-rank, bound each find by path length
at most the number of nodes, not an inverse-Ackermann claim.

In a successful stable cycle each node is admitted once, subtract and
group each finish it once, mark root roster checks it once and gray
publication reaches it once, sweep visits it once, packing visits
roster and packed ring once each. Block/phase-transition/root checks
and retries are separately charged. Arbitrary mutator churn, CAS retry,
hash probes, extended root/extension scans and graph rebuilds are
parameters, not constant time assumptions.

Regular deadline polls after at most 32 units (or immediately after
a partial slot slice); demotion checks at 64 units or block
boundaries. The piece limit 1024 is checked only after
a complete group, not within a connected group. The clock starts
after the successful world stop; table/allocator/scheduler delays and
uninterruptible roots, C traversal, startup, cleanup and exact young
verdict cannot be bounded by the configured budget alone.

Young input cost counts recorded hints (not distinct live objects),
handover addresses and optional middle hints. Complete log has at
most 128 chunks of 1018
entries, or one more than the tracked population divided by four
chunks' entries when that is more: _young_log_allocate reads the
population and ``quotient`` below is that division. A full log then
holds more than a quarter as many hints as objects are tracked, and
the limit of a small heap is the fixed one.
Blocks for middle and handover are additional. Successful
single-carrier log compaction removes at least half the entries, which
pays for the entry scan; failed sweep marks the log lost and selects
whole allocator/index enumeration. Sieve and exact verdict each
perform their own visits; charge physical positions and probes. The
late-finalizer loop permits at most N additional whole-batch rechecks;
its cost must charge each resumed callback and fresh graph. The raw-value
C-extension branch separately permits at most N clear attempts and N
value-graph rechecks, plus a final ordinary verdict. Only actual value-only callback probes check the current batch pending
finalizers. Each admitted attempt also re-arms candidates and clears the
current late weak list, preserving the window for subsequent refs. Charge
these roster and late-list scans per probe/attempt, not all N rows. No
constant-time or hard-pause claim applies to those callbacks. Deferred
release records use 16 bytes of payload per transferred actual counted
owner and one private drain per record (allocator overhead and CAS
contention are separate, as are arbitrary callbacks).
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.prelude import monus


def slot_limit() -> Nat:
    return 128


def build_return_limit() -> Nat:
    return 64


def build_examine_limit() -> Nat:
    return 512+1


def ordinary_poll_units() -> Nat:
    return 32


def demote_poll_units() -> Nat:
    return 64


def piece_target() -> Nat:
    return 1024


def chunk_entries() -> Nat:
    return 1018


def chunk_count_floor() -> Nat:
    return 128


def chunk_count_limit(quotient: Nat) -> Nat:
    return chunk_count_floor() if quotient+1<chunk_count_floor() else quotient+1


def chunk_bytes() -> Nat:
    return 8192


def block_nodes() -> Nat:
    return 1020


def block_bytes() -> Nat:
    return 40816


def pack_items() -> Nat:
    return 1024


def pack_bytes() -> Nat:
    return 8216


def scan_positions(left: Nat,limit: Nat) -> Nat:
    match left,limit:
        case 0,_:
            return 0
        case _,0:
            return 0
        case _,_:
            return 1+scan_positions(left-1,limit-1)


def metered_full(found: Nat,build_batches: Nat,subtract: Nat,mark: Nat,
        group: Nat,sweep: Nat,pack: Nat) -> Nat:
    return found+8*build_batches+subtract+mark+group+sweep+pack


def group_root_hops(depth: Nat) -> Nat:
    match depth:
        case 0:
            return 0
        case 1:
            return 1
        case _:
            return 1+group_root_hops(depth-2)


def group_hop_bound(edges: Nat,nodes: Nat) -> Nat:
    return 2*edges*nodes


def successful_log_sweep(entries: Nat,kept: Nat) -> Bool:
    return 2*kept<=entries


def discarded_hints(entries: Nat,kept: Nat) -> Nat:
    return monus(entries,kept)


def young_log_capacity(quotient: Nat) -> Nat:
    return chunk_entries()*chunk_count_limit(quotient)


def young_log_bytes(quotient: Nat) -> Nat:
    return chunk_bytes()*chunk_count_limit(quotient)


def piece_after_group(prefix: Nat,group: Nat) -> Nat:
    return prefix+group


def stop_work_time(before_poll: Nat,interval: Nat,tail: Nat) -> Nat:
    return before_poll+interval+tail


def observed_call_time(rendezvous: Nat,stopped: Nat,resume: Nat) -> Nat:
    return rendezvous+stopped+resume


def gated_slice_limit() -> Nat:
    return 1+8


def gated_verdict_limit() -> Nat:
    return 4


def pending_release_payload(records: Nat) -> Nat:
    return records*16


def late_retry_work(retries: Nat,max_recheck: Nat) -> Nat:
    return max_recheck*retries
