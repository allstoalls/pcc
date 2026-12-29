"""Source-bound work and soft-deadline ledger for GC0's incremental cycle."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)
FILES={
    'freestanding_gc_backend0_incremental.py': {
        '_queue_release': 'c9e22b640c5c4c57a6d76632bde92bcd4233e5937ef20ca2ed5cced60c31d16e',
        'pcc_gc_backend0_full_drain_releases': '62dc9f743586484e71aa8402afd32a40cec06db2f83c02b55d57a0567032cb59',
        '_work': 'b88d32c2d04c7414fee5771f6154f1b3c2373109eb9504640795a2a80a8480fd',
        '_build': 'bc84ec8c208f7746446ba50932a852e5f57a83815242b93bbbd6a7b03d7acd6b',
        '_subtract_value': 'f8d5ad2eb13b7dd85d92b7d7540fa18a9ec696959e39867a549e68d3ecc8fdcb',
        '_group_value': '907d7edef9906bbbc0f3efaecb32285a8ac76305df0cef1c2898e5930b050285',
        '_mark_value': '183efb2fdedf5c83fe4814d694763cebe6c24dd0a26e9b7acca520c12f16c6e4',
        '_scan': '6b58cc6d3913e7b25cf60f557663b96ee395d3503d28e1cd49c27c3f25c6da1b',
        '_scan_requires_stop': 'bcc15265af4d5cc8cceeed6d2bb1d1d07d172c5c125d62dd471afe088deb5625',
        '_subtract': '26291cce9adca97f884e50b86e7dacfdab5799ec465b7877c22012552a614579',
        '_reach': '0e68d1c79ad1f250e63c666ece2a5b5b37b13ed60b0bd1cf049032444838bb69',
        '_mark_child': 'd2e3a563a53a7dca4e54a7c3839e855d50020bccb0401a542d22b648b07d137d',
        '_mark': '8b31707228289f2064a05731df15b6ec1b5de3f081efed8c5149a3fea00fd026',
        '_group_root': '5b97f09f8ee79ec863940642c6bd52feaab42351ff734855eabca6f814b18a93',
        '_group_start': '8655424c40cf76b26ae2e0695199b3bfa2fcb7bdfbbd5cc1b140ae9d6432c2ff',
        '_group_join': 'effa0894cc3916177a150acc7b0b89f2b9d6c571cdff6c7efa521149814962cc',
        '_group': '365410e2c7d3db7af9ad831e2ce55e8c916b41568cf4752b42c3f0f5fc1c9e1c',
        '_sweep': '237072d110d6bc366b9d1f96be6e7230db5dc10c776a9184ce8cd4336a6d5dae',
        '_pack_one': 'abf52329ce3075573eb511c569c362532e2f8953e30239c40e8623bdde31849e',
        '_pack': 'd530203d1c01d701fb7d9a9924b9620cbe37fa5ab442b816850f7fc0f1b948f1',
        '_release_kept': '9d8f83967947336fceb5b18e9be01a627e2aa111c063c4aff78bf08ae7099101',
        '_demote': '2923cf54aa396d3cfc9f3f9bbd90c6b7c9c00680203d44b146e3d61e22ce4cab',
        '_finish': '5bb97a840d88c1ec6ccfe19aa320dd6269cea088321e51d241a576c54b5da63a',
        'pcc_gc_backend0_full_abort': 'f6fafbf1e294b6e70e73c4e25be10c5f312552198e75157e95d6be2fe5132145',
        '_start': '45acf604fbfd85ea9ffab45b613fd761911c1030b19dd03e5f069eb7c7ec7af6',
        '_advance': '32fec243db7498d6f38438d435ab5c462c50c386ad7e53c34b3f209a245cbbc0',
        '_stop': '8706f888b12ab68399054a32c662f3c5238760cd5f6c704b356f24f7ed4b720a',
        '_concurrent_batch': '977104aa55c4fd4a51cd7d471a40cdcb68b3db9e79b05dd6a1bf008545c6563b',
        'pcc_gc_backend0_full_step': '59ea013b8f89124773e890fba52f7cbb6a9a49bfd948d9e32df8af6ae2ea40f3',
    },
    'freestanding_gc_backend0_collector.py': {
        '_collect': '3962ab3edced17a8a9de5e55c79647c87a4a19a7014b0a955056ddb4747e524e',
        "_settle_value_only_clear": "d462b5219ab869996fa7b7a766d6a11fabf3811bfd38815f0603c0bc7e95f641",
        '_settle_late_finalizers': '86c54f385b7e6894c96a48fe0489de22a8cad32ba6bc6e4c4c27a0a1aa6626b3',
        'pcc_gc_defer_last_drop': '7ca66c5f74ef8192e7d37bcb76a072bdd99659de5f4bccd825e237f254240b07',
        '_drain_deferred_drops': 'ab361e26b386da7a47d11e17179d3756bd41c6f3574e97632c5a915a057b9507',
        '_recheck_batch': 'a251f1284cb1f16ee6a25e7e4b48a48871c1a948137e4fae4eb472ea85012b49',
    },
    'freestanding_gc_object_slots.py': {
        'pcc_gc_visit_object_slots_slice': '35c78f6176c56301a2b662ea12d01184d478e322befd988a7bea96ef820d6296',
    },
    'freestanding_gc_described_layout.py': {
        '_visit_counted_slots': '72347b62f9db5ed82c10095369f8d3e89117264fcaa823bb4bacf9672ecb96a1',
        'pcc_gc_described_visit_slots_slice': 'cf7d4d3c4f10340a6743c0104d51631111290aa51587d7989a4dd1cdd09761fe',
    },
    'freestanding_allocator.py': {
        'pcc_allocator_object_cells_enumerate_slice': 'e817bf94b6567457551fb9827dd2e71eb2f58fd5bd015431d616e4a1b918d037',
    },
    'freestanding_gc_index_table.py': {
        'pcc_gc_managed_pointer_index_enumerate_slice': '445b69bc8165fa58998cefb8c3daa93648a5107ecda0557bd3842f635ab6bfc7',
    },
    'freestanding_gc_tracking.py': {
        '_young_log_allocate': '68aaac4c3763dec68030158a433810bb639c6a87c0cddb6c17190233dc1552d1',
        '_young_log_sweep': 'ec45c67cd32f49288324fd6e6c34f9f2cf21b6e3eb5ff93c70435f56bd53e4f6',
        '_young_log_note': '77ad8507743208703911f73ec99a62440ff6c32acdefc6fd6be9f37ed0b1933f',
        '_visit_young_log': '37dbec70a3079f470c8f0d08b94334412c54347842f2baae6e4c3e2217c0c836',
        '_collect_logged_items': '7261714e9caca7c4c58c7284b289570c4758ec526f9b61a6205f17979316b95f',
        '_middle_note': 'bf5e1f9b74abb668e7f1c9ea92ff60cd6cfec8a4a6d813f15f6db2f10a873d60',
        'pcc_gc_middle_drop': '649b28735a4d14f48a435c4e598ff8bc98ed6b4861f8f9fdd437c2ff17ce03df',
        '_middle_rejoin': '2dd214c022de6320a969db8055fa44f3d00a1dca219619394a37ccc0018350c5',
        'pcc_gc_tracked_materialize': 'ed1d38626c0ddccacf224ad4917405fe9466d7faa6986767beb689ad2d1a49b6',
    },
    'freestanding_gc_young_sieve.py': {
        '_gather': '9599a30285adbfead562f3770559c7bf3d8d76d54a8847a317c80c3be253d5de',
        '_subtract': '7708c2df7af8d6555c0c9ae772942ad64e0af1953764987d833ddbc08e821fb9',
        '_rescue': '608b24c9ec848bb752fc9527333ba493922c667813a31c57786610746e27d7e3',
        '_rescue_value': '1925f714ea4fc5c2a7ff908c3d83eb8d6cbd349bd00df75f8c530e924a50fea8',
        '_rescue_slot': '32d6f60af13dead901da1b4059c0f21c65a81065419875331e8949457bb4a843',
        '_view': 'dd1cc3aa32ce5e020f142d56ef3adc6c867c4e31124de419ac7d3f0545dedffd',
        '_named': 'dd59bdb8ea1ce404cde3628d7a2e3fb049db35242c084211caac286c1177f105',
        'pcc_gc_young_sieve': '6ac87490610414aca73bb51f50709dec4c415e589a74051e6c7634d7e8d04fc5',
    },
    'py_obj.py': {
        '_gc_full_turn': 'f41f9af6cba460e0c0ff76411012dc94f447b535985f166fb71d8ab5298872b0',
        '_gc_maybe_auto_collect': '584dd8329684db425b9ac794ff5662811ddab1be7fa5688adea4b46570a716b2',
        '_gc_generation_due': '84c1792803075f486bdd3e7209d99a06e7248f7da64f6a3bed4eeea4188b3fcb',
    },
}


def constants(tree,names):
    found={}
    for s in tree.body:
        if isinstance(s,ast.AnnAssign) and isinstance(s.target,ast.Name) and s.target.id in names:
            if s.target.id in found or not isinstance(s.value,ast.Constant) or type(s.value.value) is not int:
                raise ValueError("nonliteral cost constant")
            found[s.target.id]=s.value.value
    if set(found)!=set(names):
        raise ValueError("missing cost constant")
    return found


def translate(root=ROOT):
    root=Path(root)
    trees={}
    for file,hashes in FILES.items():
        tree=trees[file]=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in hashes})
        for name,wanted in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported incremental cost source: "+name)
    inc=trees["freestanding_gc_backend0_incremental.py"]
    tracked=trees["freestanding_gc_tracking.py"]
    c=constants(inc,("_BATCH","_SLOT_BATCH","_BLOCK_NODES","_BLOCK_BYTES","_PACK_ITEMS","_PACK_BYTES","_PIECE_ITEMS","_PACE_UNITS"))
    y=constants(tracked,("_YOUNG_CHUNK_CAPACITY","_YOUNG_LOG_MAX_CHUNKS","_YOUNG_CHUNK_BYTES","_MIDDLE_BLOCK_CAPACITY","_MIDDLE_BLOCK_BYTES"))
    build=function(inc,"_build")
    calls=[n for n in ast.walk(build) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
           and n.func.id in ("pcc_allocator_object_cells_enumerate_slice","pcc_gc_managed_pointer_index_enumerate_slice")]
    if len(calls)!=2 or any(not isinstance(n.args[-1],ast.Constant) for n in calls) or len({n.args[-1].value for n in calls})!=1:
        raise ValueError("changed enumeration budget")
    enumerate_budget=calls[0].args[-1].value
    # The ordinary passes sample units & 31. Keep the measured source
    # interval distinct from the 128 physical positions of a slot slice.
    for name in ("_subtract","_mark","_group","_sweep","_pack"):
        f=function(inc,name)
        masks=[n.right.value for n in ast.walk(f) if isinstance(n,ast.BinOp)
               and isinstance(n.op,ast.BitAnd) and isinstance(n.left,ast.Name)
               and n.left.id=="units" and isinstance(n.right,ast.Constant)]
        if not masks or set(masks)!={31}:
            raise ValueError("changed sampled unit interval: "+name)
    return f'''"""Costs of the actual incremental GC0 source (conditional).

Units are not machine instructions or microseconds. The full work counter
charges found+8 in build; subtract, mark, group, sweep and pack charge
completed batches and remainder of 32 loop units. It does not charge
all physical positions, every hash probe, demote, allocator waits, full
root visitors, kept-block free or terminal callbacks.

The regular/resumable slot loops advance cursor and examined together;
a nonfinal positive slice fills its {c["_SLOT_BATCH"]} position limit.
Zero-slot and unsupported families count one final scan; unhandled C
extension traversal in a stop is a separate unbounded-by-limit cost.
For a fixed visited layout, at most one final scan per object in each
pass; every partial scan pays its full position limit. Build examines
at most {enumerate_budget}+1 physical table/cell positions per slice
(the outer slot increment follows an inner loop), returns at most
{c["_BATCH"]} addresses; rehash restarts are charged again, not ignored.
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
a partial slot slice); demotion checks at {c["_BATCH"]} units or block
boundaries. The piece limit {c["_PIECE_ITEMS"]} is checked only after
a complete group, not within a connected group. The clock starts
after the successful world stop; table/allocator/scheduler delays and
uninterruptible roots, C traversal, startup, cleanup and exact young
verdict cannot be bounded by the configured budget alone.

Young input cost counts recorded hints (not distinct live objects),
handover addresses and optional middle hints. Complete log has at
most {y["_YOUNG_LOG_MAX_CHUNKS"]} chunks of {y["_YOUNG_CHUNK_CAPACITY"]}
entries; blocks for middle and handover are additional. Successful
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
    return {c["_SLOT_BATCH"]}


def build_return_limit() -> Nat:
    return {c["_BATCH"]}


def build_examine_limit() -> Nat:
    return {enumerate_budget}+1


def ordinary_poll_units() -> Nat:
    return 32


def demote_poll_units() -> Nat:
    return {c["_BATCH"]}


def piece_target() -> Nat:
    return {c["_PIECE_ITEMS"]}


def chunk_entries() -> Nat:
    return {y["_YOUNG_CHUNK_CAPACITY"]}


def chunk_count_limit() -> Nat:
    return {y["_YOUNG_LOG_MAX_CHUNKS"]}


def chunk_bytes() -> Nat:
    return {y["_YOUNG_CHUNK_BYTES"]}


def block_nodes() -> Nat:
    return {c["_BLOCK_NODES"]}


def block_bytes() -> Nat:
    return {c["_BLOCK_BYTES"]}


def pack_items() -> Nat:
    return {c["_PACK_ITEMS"]}


def pack_bytes() -> Nat:
    return {c["_PACK_BYTES"]}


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


def young_log_capacity() -> Nat:
    return chunk_entries()*chunk_count_limit()


def young_log_bytes() -> Nat:
    return chunk_bytes()*chunk_count_limit()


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
'''


if __name__=="__main__":
    sys.stdout.write(translate())
