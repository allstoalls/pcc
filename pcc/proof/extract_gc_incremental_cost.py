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
    'freestanding_gc_cycle_incremental.py': {
        '_queue_release': 'b1d6e424023aadd55ca818340d44960431910c7e2b6c2bfdd6bf1c5c8580613e',
        'pcc_gc_cycle_full_drain_releases': '784114914cc1748a11f70d12ba80381d5cfb2e8bf4339cb55ca4a0355b3424d0',
        '_work': '2783ff67e098b631b633de767416cc328d0c02a1e2b71f72a1331d6885c9f95c',
        '_build': '0c9247cbf1e2fd34a55528b36342f81f109d8c24d72b700acb5d946939219d3d',
        '_subtract_value': 'b69491b12869a2e168e96afdb047dbef5e240346038500a3db3c82ba269dd157',
        '_group_value': 'f5d3e0c098f6202ea3602b26c8fcbb656e3910bcea7d0d022c1877f62fe2dfee',
        '_mark_value': '466d0029decca3a56089876c5efb63c282224528a415c82b882a990e34a1e651',
        '_scan': '5cb39f74410fa69270a055aa8611f26d710dcbb0c930318dc62ae3851ac4fcc9',
        '_scan_requires_stop': '4b99c3e4babbfe38f610d5f75577a08a3135be13de1a934384092938dba5857c',
        '_subtract': 'cc280dde1ddb4f6c656cec693972113e184886c7688ec64e2d814c12273537af',
        '_reach': '835561af9f23522db0b7f4a2731ce96d8d9f58947e7b323b66ce28fe138b7146',
        '_mark_child': '027e4da862c00f9ffbd154accccd120bfcff3fff025835ca9d9f42ddc5cca28f',
        '_mark': '0a1320775daf947ccfcea37f1b3f0edc64414f18c5f7b59e584ea82a1caf35a5',
        '_group_root': '568aeddfedfb31e83d99adb2f773b06a8c67618c36dd5404b49897c5748ac760',
        '_group_start': '18a3feb0cf27d09657b128fa8cd2009b161d7bb700a23bafe0df41f688d1441c',
        '_group_join': 'c09b2ddf02113d7d7db92dc115b32e240ea3e92ff3ba07dfd03cddc51df7dec2',
        '_group': 'bb81ec4335dca018509b886c92cf3cb6442ea6cba46c550590b79eba0373dce4',
        '_sweep': 'b593a74b6698fb9793888d509e52fbc24851dbcfd8c0065c3ce9cebef705f1b2',
        '_pack_one': '1eb98ad2ee1f1ec6e9572b66757eaa0bddd79cf37b2a9297a7d899ac422f2a73',
        '_pack': 'cecca18cba37001314c86ff9c4854ba27302eee4a4f00c01620751abf66090b6',
        '_release_kept': '8c020c76b77c702efd0fae3a7461b3ee92468a193e54a27d3ffbc9a6b5bda05a',
        '_demote': '10ec559c5b6d411df06f241d0a2144f8ec537dab2e0fc5ddfcbb228996c5d794',
        '_finish': '35cdef0a70d9e838ef097d270f8ce777c571bb82cc49bd808a341646cf919f18',
        'pcc_gc_cycle_full_abort': 'ba929f2c0e1bc6640549bb6bc6d7e1a86f85eb8588b0f89a070d389eed046ec1',
        '_start': '5d4709590cba679718aa7fec667a3d084596e08e6c23bdd1f33ccd3410b69e1f',
        '_advance': '350d4fc3c6efddf2d9553b2a20ac883fecce40764be27bf98235ec69b025c52f',
        '_stop': 'c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991',
        '_concurrent_batch': 'b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2',
        'pcc_gc_cycle_full_step': '71540ca6709ef4a36b2ef1ab56e67e3ebf639ac567e778e6958e35474171da79',
    },
    'freestanding_gc_cycle_collector.py': {
        '_collect': '8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8',
        "_settle_value_only_clear": "277f448f9c22c9a936891ae7696a349c0075af234418aeaa6ea4c0b95c15da8e",
        "_settle_managed_buffers": "3bf6fda83f997393ac64c65b27df62923626e794a32b23c4cd5aba62017c3f26",
        '_settle_late_finalizers': 'cdac96c5c9c1fd45c5670782e2461dc7e6a6834473570033c1484b079b37cd71',
        'pcc_gc_defer_last_drop': '7ca66c5f74ef8192e7d37bcb76a072bdd99659de5f4bccd825e237f254240b07',
        '_drain_deferred_drops': 'cfdb20fad9b7ba93583720c037c60d3bfa98e8b08434b01d29ca9419cf1be8f2',
        '_recheck_batch': '4e021fd845acea30a02caa8cf9d54a8ebda7f60b4417578f67f7cdd1855cc129',
    },
    'freestanding_gc_object_slots.py': {
        'pcc_gc_visit_object_slots_slice': 'deafba0b66a9e880bb11c7b09f512830d5de8f1bee6f3d5479736b7b0fb221b5',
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
        '_young_log_allocate': 'e88b06ac78eb63203af0687f83fead2cb440a0737277d970a91af61f8640c041',
        '_young_log_sweep': 'ec45c67cd32f49288324fd6e6c34f9f2cf21b6e3eb5ff93c70435f56bd53e4f6',
        '_young_log_note': '77ad8507743208703911f73ec99a62440ff6c32acdefc6fd6be9f37ed0b1933f',
        '_visit_young_log': '37dbec70a3079f470c8f0d08b94334412c54347842f2baae6e4c3e2217c0c836',
        '_collect_logged_items': '7261714e9caca7c4c58c7284b289570c4758ec526f9b61a6205f17979316b95f',
        '_middle_note': 'bf5e1f9b74abb668e7f1c9ea92ff60cd6cfec8a4a6d813f15f6db2f10a873d60',
        'pcc_gc_middle_drop': '649b28735a4d14f48a435c4e598ff8bc98ed6b4861f8f9fdd437c2ff17ce03df',
        '_middle_rejoin': '2dd214c022de6320a969db8055fa44f3d00a1dca219619394a37ccc0018350c5',
        'pcc_gc_tracked_materialize': 'e9db69dc2f7e353e3b450f52dd4f9d9401e1b0755d28ae4e88c5d95b37813d64',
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
        '_gc_full_turn': '90f08693e5eedbb34facfe074c3338b9926ca6c87f9d6c179e6f4c6cd1c160a8',
        '_gc_maybe_auto_collect': '5312f59d9303b360a384314a33f169b10a1668ee7f572d8c342e738bf1b1a031',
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
    inc=trees["freestanding_gc_cycle_incremental.py"]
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


def chunk_count_floor() -> Nat:
    return {y["_YOUNG_LOG_MAX_CHUNKS"]}


def chunk_count_limit(quotient: Nat) -> Nat:
    return chunk_count_floor() if quotient+1<chunk_count_floor() else quotient+1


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
'''


if __name__=="__main__":
    sys.stdout.write(translate())
