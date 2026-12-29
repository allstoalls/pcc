"""Source-bound exact collector ownership and incremental handover synchronization."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_collection_entry import translate as entry_projection

ROOT=Path(extract.RUNTIME)
GLOBALS={
    "py_gc_collecting":"define_global_i32",
    "pcc_gc_tracking_materialized":"define_global_i32",
    "pcc_gc_full_marking":"define_global_i32",
    "pcc_gc_full_handover_active":"define_global_i32",
    "pcc_gc_young_handover_blocks":"define_global_ptr_null",
}
FINGERPRINTS={'freestanding_gc_backend0_collector.py': {'pcc_gc_backend0_is_weak_candidate': '4a2601ecb0f236dd3451f365689a415c0c626be300a49ca2d33bf3626d019fcc',
                                           '_collect': '3962ab3edced17a8a9de5e55c79647c87a4a19a7014b0a955056ddb4747e524e'},
 'freestanding_gc_backend0_incremental.py': {'_mark': '493c57b82e5a46789c88d35d7f143f069f9f7b13757f6f66f746706cc0ef14cd',
                                             '_awaits_verdict': '1d1dbe92b0df7754d30331d8bd40fbde315acdc33affb7aea5b3e43249d07590',
                                             '_demote': '2923cf54aa396d3cfc9f3f9bbd90c6b7c9c00680203d44b146e3d61e22ce4cab',
                                             '_finish': '5bb97a840d88c1ec6ccfe19aa320dd6269cea088321e51d241a576c54b5da63a',
                                             'pcc_gc_backend0_full_abort': 'f6fafbf1e294b6e70e73c4e25be10c5f312552198e75157e95d6be2fe5132145',
                                             '_start': '45acf604fbfd85ea9ffab45b613fd761911c1030b19dd03e5f069eb7c7ec7af6',
                                             '_advance': '32fec243db7498d6f38438d435ab5c462c50c386ad7e53c34b3f209a245cbbc0',
                                             '_stop': '8706f888b12ab68399054a32c662f3c5238760cd5f6c704b356f24f7ed4b720a',
                                             '_concurrent_batch': '977104aa55c4fd4a51cd7d471a40cdcb68b3db9e79b05dd6a1bf008545c6563b'},
 'freestanding_gc_backend0_slots.py': {'pcc_gc_backend0_mark_reachable': '374c4294184fb0a9437b0f2eb2633de94831c8b74e81a1ee64ffba8ab3e891c9'},
 'freestanding_gc_permanent.py': {'_change': '19232b6a1ea5d2d0b54867dac12300f1631954d31ae6a9f0fb8b05f2926134b3'},
 'freestanding_gc_pressure.py': {'_pressure_allowed': '6d60fa65eef2d8aff86ffa85d05e9efa62a53514a1a54d68ed078beeaccecd6d'},
 'freestanding_gc_tracking.py': {'_flag_only_tracking': '6d108f801532840bc793c9228aee02b185e4496a45741795c386cfaa71c1bad5',
                                 '_visit_young_log': '37dbec70a3079f470c8f0d08b94334412c54347842f2baae6e4c3e2217c0c836',
                                 '_collect_logged_items': '7261714e9caca7c4c58c7284b289570c4758ec526f9b61a6205f17979316b95f',
                                 '_young_log_reset': 'b84e5de9033bd23ed3b9d432bb86a25aaf2ac95ebe10012cb009d129eed59ef8',
                                 'pcc_gc_tracked_materialize': 'ed1d38626c0ddccacf224ad4917405fe9466d7faa6986767beb689ad2d1a49b6',
                                 '_materialize_one': 'a9dc8569e830830f381cc4511c56eb59f17579463c70766618c7b55c6609c5e2',
                                 'pcc_gc_tracked_dematerialize': '89ebb9f2abeec605b1f402c9b787e1c39f7110eab41a4bba617fee4b9fbf7d0d',
                                 '_release_tracked_view': '5507b596046203f058eaa4c2a4dccfcc5a9b37ef19bef4622e4013f97da76605',
                                 'pcc_gc_tracking_enter_flag_mode': 'a8ba2868fe71d37cc938aaf268c2677f06a5042c855e48c806fb26d5a300b5fa'},
 'py_obj.py': {'_gc_full_turn': 'f41f9af6cba460e0c0ff76411012dc94f447b535985f166fb71d8ab5298872b0',
               '_gc_maybe_auto_collect': '584dd8329684db425b9ac794ff5662811ddab1be7fa5688adea4b46570a716b2',
               'pcc_gc_collect': 'fb72f1eefbbf94939f94a871eeeebffc68606423b8498e1a25a4375b643b1fb8'},
 'py_obj_gc.py': {'_tracked_snapshot_enter': '6d0d739211f22f15806dbac397b9639622533bb9bc9e871da2436de33187d83f'}}
CENSUS={'freestanding_gc_backend0_collector.py': ['pcc_gc_backend0_is_weak_candidate', '_collect'],
 'freestanding_gc_backend0_incremental.py': ['_mark',
                                             '_awaits_verdict',
                                             '_demote',
                                             '_finish',
                                             '_start',
                                             '_stop',
                                             '_concurrent_batch'],
 'freestanding_gc_backend0_slots.py': ['pcc_gc_backend0_mark_reachable'],
 'freestanding_gc_permanent.py': ['_change'],
 'freestanding_gc_pressure.py': ['_pressure_allowed'],
 'freestanding_gc_tracking.py': ['_flag_only_tracking',
                                 '_visit_young_log',
                                 '_young_log_reset',
                                 'pcc_gc_tracked_materialize',
                                 '_release_tracked_view',
                                 'pcc_gc_tracking_enter_flag_mode'],
 'py_obj.py': ['_gc_full_turn', '_gc_maybe_auto_collect', 'pcc_gc_collect'],
 'py_obj_gc.py': ['_tracked_snapshot_enter']}

CONSTANTS={
    "freestanding_gc_backend0_incremental.py":{
        "_BLOCK_NEXT":0,"_BLOCK_COUNT":8,"_BLOCK_FIRST":16,
        "_STATE_CANDIDATES":112,"_STATE_INDEX":24,"_STATE_PIECE_OPEN":208,
        "_STATE_HANDED":216,"_STATE_DEMOTED":168,"_PACK_MORE":8208,
    },
    "freestanding_gc_tracking.py":{
        "_HANDOVER_NEXT":0,"_HANDOVER_COUNT":8,"_HANDOVER_ITEMS":16,
    },
}

def translate(root=ROOT):
    root=Path(root)
    for file,hashes in FINGERPRINTS.items():
        tree=ast.parse((root/file).read_text())
        primitives={"atomic_load_i32","atomic_store_i32","atomic_load_i64",
                    "atomic_rmw_i32","global_addr","global_load_ptr","global_store_ptr",
                    "load_i32","load_i64","load_ptr","store_i64","store_ptr",
                    "ptr_add","ptr_is_null","free","malloc","null"}
        used={n.id for name in hashes for n in ast.walk(function(tree,name))
              if isinstance(n,ast.Name) and n.id in primitives}
        validate_bindings(tree,{**{name:("function",name) for name in hashes},
                                **{name:("pcc.unsafe",name) for name in used}})
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported handover synchronization source: "+name)
        for name,value in CONSTANTS.get(file,{}).items():
            expected=normalized(ast.parse(f"{name}: i64 = {value}").body[0])
            if sum(normalized(s)==expected for s in tree.body)!=1:
                raise ValueError("changed handover block layout "+name)
    census={}
    for file in root.glob("*.py"):
        tree=ast.parse(file.read_text())
        for fn in tree.body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            if any(isinstance(n,ast.Constant) and n.value in GLOBALS for n in ast.walk(fn)):
                census.setdefault(file.name,set()).add(fn.name)
    if census!={k:set(v) for k,v in CENSUS.items()}:
        raise ValueError("unaccounted handover flag or block consumer")
    state=ast.parse((root/"freestanding_gc_state.py").read_text())
    for name,owner in GLOBALS.items():
        definition=f"{owner}({name!r}, 0)" if owner=="define_global_i32" else f"{owner}({name!r})"
        if sum(normalized(s)==normalized(ast.parse(definition).body[0]) for s in state.body)!=1:
            raise ValueError("changed handover global declaration "+name)
    # Account for the collecting-slot alias, recheck after the actual stop,
    # all exits and the callback windows. The source theorem consumes facts
    # from this exact parser rather than trusting an early collecting hint.
    if entry_projection(str(root)) != (Path(__file__).parent/"collection_entry_source.py").read_text():
        raise ValueError("collection entry projection changed")
    return '''"""Actual handover chain ownership cuts, under stopped-world admission.

The collecting, materialized, full-mark and handover flags use acquire
observations and release publication. The exact collector rechecks under
world stop, sets its ownership before the view, and keeps it across
callback windows; clearing before dematerialization is still stopped.
Any reader outside protection sees a hint, never ownership.

Under stopped-world/table ownership, _demote saves the successor before
relinking the completed block onto the handed chain; the state owns its
remaining chain, not the transferred block. Discard/lost-log cases free
only its consumed block, retaining the exact flag fallback as required.
A partial piece is marked active; _visit_young_log omits its blocks and
_young_log_reset does not detach them. _advance never demotes on the
concurrent graph-only pass. Completed/aborted handover clears activity;
the exact full collector may abort to enumerate flags. A lost-log
partial prefix may be selected by flags: it is only a conservative
candidate selection, not a reclamation proof.

The model uses a list of distinct valid block identities. It projects
completed, exclusive transitions and does not expose the intermediate
relink and cursor writes. Address entries are only hints: the stopped
_collect_logged_items admits current managed object starts or current
managed-pointer index members with the required flags, never a stale
address merely because it is in a previously discovered block.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Data, Nat

class Handover(Data):
    pass

@dataclass(frozen=True)
class H(Handover):
    pending: List[Nat]
    handed: List[Nat]
    active: Bool

def open_piece(h: Handover) -> Handover:
    return H(h.pending,h.handed,True)

def transfer(h: Handover,lost: Bool,discard: Bool) -> Handover:
    match h.pending:
        case Nil():
            return h
        case Cons(block,rest):
            if lost or discard:
                return H(rest,h.handed,h.active)
            return H(rest,Cons(block,h.handed),h.active)

def finish_piece(h: Handover) -> Handover:
    return H(h.pending,h.handed,False)

def visit(h: Handover) -> List[Nat]:
    return Nil() if h.active else h.handed

def reset(h: Handover) -> Handover:
    return H(h.pending,h.handed if h.active else Nil(),h.active)

def admitted(current_cell: Bool,current_large: Bool,required_flags: Bool) -> Bool:
    return (current_cell or current_large) and required_flags
'''

if __name__=="__main__":
    sys.stdout.write(translate())
