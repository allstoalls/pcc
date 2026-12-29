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
        '_build': '4a0cab3969c1170001404c841c579a618296e9b4ed273a005ad2b0288bc16947',
        '_scan': '20f4e6d85ab9b553d4ff8fb93170d93237ed9255230bbe119c17696292f97461',
        '_subtract': '49f240775cc83f2e9b8909ef7649966a63cf130a0862a4c879ef95433b4d0f3d',
        '_reach': '8f0a2ffaa509ecaff2012fb9b05a58a55324959e2cc2c473b07f5af1cf7604a2',
        '_mark_child': 'dd949f2b54e15927ec21103a8a3ee3ab5666bacf8588b522bc9f109a9a5b1236',
        '_mark': '14a9f4e4b9d1959dd3c797a44e27f6e7a1cfabead232893daafa9edbad3869c5',
        '_group_root': '5b97f09f8ee79ec863940642c6bd52feaab42351ff734855eabca6f814b18a93',
        '_group_start': '481f09f912ae2982298ef069da57e6177fcff84e3994b32117819f3db0fa33fc',
        '_group_join': 'effa0894cc3916177a150acc7b0b89f2b9d6c571cdff6c7efa521149814962cc',
        '_group': '62ddf0560c3bcf1dc27fe3c88aafe824d4ceb325a9eee9bb868ec8a7c1e5cf13',
        '_sweep': '67a18aaa79b741a6d08b58ea75b12b37925a5eef14d27be49177d174e059c282',
        '_pack_one': 'abf52329ce3075573eb511c569c362532e2f8953e30239c40e8623bdde31849e',
        '_pack': '12ff8b5ca50577f16d363e0eeaa59c521eeb4c2cc79f788cccb1d2836eb20b1e',
        '_release_kept': '9d8f83967947336fceb5b18e9be01a627e2aa111c063c4aff78bf08ae7099101',
        '_demote': 'd41ef1ac74b49b0faa290b157d2fd42a5099dd1c46e0efd6de9213bb9b4aef03',
        '_finish': 'eb199cbe68d9fb71e127c197fcc0ef96fd678aef59799d134c01170b2675edf5',
        'pcc_gc_backend0_full_abort': '7498ea9ba5251985fcc75bfecf291cf958948057d45d58504e3633d67cc4fb1d',
        '_start': 'a33d403100715aae6b1c95fcc110b54a493042310caa0ced7affdfe08dfbaccf',
        '_advance': '6eaf577d848c65dbc9f1e7562556280e709e278d2473f017680bfd190f2a06dc',
        '_stop': '8fd8f47d25312e3da92eaa02c2827bf9cb0fc6b42d747242fd4ca456e5b80b36',
        '_concurrent_batch': '36d693235794f81faa8c4507947d36f1f7347306e78b95141f04180861dccfb5',
        'pcc_gc_backend0_full_step': '6b422a58853ea9ff833cd040f99c5ae8a4ba3cbe90d752c71db1d813a00e0618',
    },
    'freestanding_gc_backend0_collector.py': {
        '_collect': 'bb158f5d2558273aad72dd8758e2aa1bbe37dbb3c7d24ce0ca8981b57f899402',
        '_settle_late_finalizers': '8d27f3adb91ef084835e04336e5fb708b15b28d759e2373cdc12ccc853c8befe',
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
        'pcc_allocator_object_cells_enumerate_slice': 'e3fce260712e2bfc91ca107ae0daa39eadf4b744fff858b0c1b1e5ab6512997c',
    },
    'freestanding_gc_index_table.py': {
        'pcc_gc_managed_pointer_index_enumerate_slice': '445b69bc8165fa58998cefb8c3daa93648a5107ecda0557bd3842f635ab6bfc7',
    },
    'freestanding_gc_tracking.py': {
        '_young_log_allocate': '68aaac4c3763dec68030158a433810bb639c6a87c0cddb6c17190233dc1552d1',
        '_young_log_sweep': '75615fd80469b3e20af81ec0d2ced73d1e0da516405272925a4a5dd02047d148',
        '_young_log_note': '77ad8507743208703911f73ec99a62440ff6c32acdefc6fd6be9f37ed0b1933f',
        '_visit_young_log': '37dbec70a3079f470c8f0d08b94334412c54347842f2baae6e4c3e2217c0c836',
        '_collect_logged_items': '7261714e9caca7c4c58c7284b289570c4758ec526f9b61a6205f17979316b95f',
        '_middle_note': 'bf5e1f9b74abb668e7f1c9ea92ff60cd6cfec8a4a6d813f15f6db2f10a873d60',
        'pcc_gc_middle_drop': '649b28735a4d14f48a435c4e598ff8bc98ed6b4861f8f9fdd437c2ff17ce03df',
        '_middle_rejoin': '2dd214c022de6320a969db8055fa44f3d00a1dca219619394a37ccc0018350c5',
        'pcc_gc_tracked_materialize': 'b803028185967f822252df65ef92e77ffe561b4661bc796251f18c4ee6833797',
    },
    'freestanding_gc_young_sieve.py': {
        '_gather': '9599a30285adbfead562f3770559c7bf3d8d76d54a8847a317c80c3be253d5de',
        '_subtract': '0a65da29fe217b437bccbbe930908ea4ae604d60cd22809a47bfc0c2723412d7',
        '_rescue': '236548d8b429c1b86e659a11814b60ca9376e486a5472161a21fa87bcbfe9426',
        '_rescue_slot': 'e66598bd5e170b5756d38605af2a25501a4196554e70fafe4ad9f0958b21de81',
        '_view': 'dd1cc3aa32ce5e020f142d56ef3adc6c867c4e31124de419ac7d3f0545dedffd',
        '_named': 'dd59bdb8ea1ce404cde3628d7a2e3fb049db35242c084211caac286c1177f105',
        'pcc_gc_young_sieve': 'f6d2b232a7b3e7e8694291284e619b77cf12e1cb708fdd1de2afdeb3bfc1c967',
    },
    'py_obj.py': {
        '_gc_full_turn': 'f41f9af6cba460e0c0ff76411012dc94f447b535985f166fb71d8ab5298872b0',
        '_gc_maybe_auto_collect': 'e71939abf31f4459b849af60236d9b19e3ff4c0ff9f7289232083d734eaf2804',
        '_gc_generation_due': '885d0d41a9a767b1cdacc525d4f70f8063eeaab58624122e34f9cd7e89ce84d8',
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
its cost must charge each resumed callback and fresh graph. Deferred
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
